"""Runs every check for a verification session and stores the results."""

import datetime as dt
import json

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .audit import audit
from .checks import CheckResult, failed, passed
from .checks.duplicates import document_fingerprint
from .checks.mrz import normalize_line
from .checks.quality import assess_quality, decode_jpeg
from .checks.saudi_id import check_saudi_id, normalize_number
from .checks.mrz import check_passport
from .decision import STATUS_FOR_DECISION, decide
from .models import DocumentFingerprint, VerificationCheck, VerificationSession

REQUIRED_EVIDENCE = {
    "saudi_national_id": ["doc_front", "selfie"],
    "passport": ["passport_page", "selfie"],
}
ALLOWED_EVIDENCE = {
    "saudi_national_id": {"doc_front", "doc_back", "selfie"},
    "passport": {"passport_page", "selfie"},
}
PORTRAIT_KIND = {"saudi_national_id": "doc_front", "passport": "passport_page"}


def load_fields(session: VerificationSession, cipher) -> dict | None:
    if not session.fields_encrypted:
        return None
    return json.loads(cipher.decrypt(session.fields_encrypted))


def run_pipeline(db: Session, session: VerificationSession, state, actor: str, today: dt.date | None = None) -> None:
    settings = state.settings
    today = today or dt.date.today()
    results: list[CheckResult] = []
    doc_type = session.document_type

    # 1. Evidence present and readable, then capture quality
    evidence = {e.kind: e for e in session.evidence if e.deleted_at is None}
    for kind in REQUIRED_EVIDENCE[doc_type]:
        if kind not in evidence:
            results.append(failed(f"evidence_{kind}", "retry", f"Missing required image: {kind}"))
    images = {}
    for kind, ev in evidence.items():
        try:
            images[kind] = decode_jpeg(state.storage.get(ev.storage_key))
        except Exception:
            results.append(failed(f"evidence_{kind}", "retry", "Stored image could not be read; upload again"))
    for kind, img in images.items():
        results += assess_quality(img, kind, settings)

    # 2. Document fields and country rules
    stored = load_fields(session, state.cipher)
    fields = (stored or {}).get("fields")
    if not fields:
        results.append(failed("fields_submitted", "retry", "No document fields submitted"))
    else:
        if doc_type == "saudi_national_id":
            results += check_saudi_id(fields, today, settings.min_age)
            number = normalize_number(fields.get("document_number"))
        else:
            results += check_passport(fields, today, settings.min_age)
            line2 = normalize_line(fields.get("mrz_line2"))
            number = line2[0:9].replace("<", "") if len(line2) == 44 else "".join((fields.get("document_number") or "").split())
        # 3. Duplicate documents across sessions
        if number:
            results.append(_duplicate_check(db, session, settings.fingerprint_secret, number))

    # 4. Face comparison and passive liveness
    portrait = images.get(PORTRAIT_KIND[doc_type])
    selfie = images.get("selfie")
    if portrait is not None and selfie is not None:
        face_results, selfie_img, selfie_box = state.face.compare(portrait, selfie)
        results += face_results
        results.append(state.liveness.score(selfie_img, selfie_box))

    # 5. Decision
    decision, reasons = decide(results)
    session.current_run += 1
    for r in results:
        db.add(VerificationCheck(
            session_id=session.id, run=session.current_run, name=r.name, status=r.status,
            severity=r.severity, score=r.score, reason=r.reason, details=r.details,
            model_version=r.model_version,
        ))
    session.decision = decision
    session.decision_reasons = reasons
    session.status = STATUS_FOR_DECISION[decision]
    audit(db, actor, "checks_run", session.id, run=session.current_run, decision=decision,
          failed=[r.name for r in results if r.status == "fail"])
    db.commit()


def _duplicate_check(db: Session, session: VerificationSession, secret: str, number: str) -> CheckResult:
    fp = document_fingerprint(secret, session.issuing_country, number)
    db.execute(delete(DocumentFingerprint).where(DocumentFingerprint.session_id == session.id))
    db.add(DocumentFingerprint(fingerprint=fp, session_id=session.id))
    others = db.scalars(
        select(DocumentFingerprint.session_id).where(
            DocumentFingerprint.fingerprint == fp, DocumentFingerprint.session_id != session.id
        )
    ).all()
    if others:
        return failed("duplicate_document", "review",
                      f"Same document number used in {len(others)} other session(s)", other_sessions=list(others))
    return passed("duplicate_document")
