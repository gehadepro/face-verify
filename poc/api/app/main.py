"""Identity verification POC API."""

import datetime as dt
import hashlib
import hmac
import json
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .audit import audit
from .checks.face import FaceEngine
from .checks.id_reader import IdReader
from . import full_check
from .checks.liveness import LivenessEngine
from .checks.quality import encode_jpeg, load_upload
from .config import Settings, get_settings
from .db import Base, make_engine
from .models import AuditLog, EvidenceFile, VerificationReview, VerificationSession
from .pipeline import ALLOWED_EVIDENCE, load_fields, run_pipeline
from .schemas import FieldsSubmit, ReviewSubmit, SessionCreate
from .security import Actor, authenticate, require_reviewer
from .sharepoint_save import SharePointSaver
from .storage import FieldCipher, LocalEncryptedStorage

router = APIRouter()
TESTER_PAGE = Path(__file__).with_name("tester_page.html")
STATIC = Path(__file__).with_name("static")
STATIC_FILES = ("live_check.js", "my_checks.js")
# Google MediaPipe, used by the page's live check in the visitor's browser (fetched by scripts/download_models.py)
LIVE_VERSION = "1.5.0"
LIVE_FILES = {
    "vision_bundle.mjs": "text/javascript", "vision_wasm_internal.js": "text/javascript",
    "vision_wasm_internal.wasm": "application/wasm", "face_landmarker.task": "application/octet-stream",
}


def get_db(request: Request):
    db = request.app.state.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _get_session(db: Session, sid: str) -> VerificationSession:
    s = db.get(VerificationSession, sid)
    if s is None:
        raise HTTPException(404, "Session not found")
    return s


def _iso(value: dt.datetime | None) -> str | None:
    return value.isoformat() if value else None


def _summary(s: VerificationSession) -> dict:
    return {
        "id": s.id, "document_type": s.document_type, "issuing_country": s.issuing_country,
        "test_label": s.test_label, "note": s.note, "status": s.status, "decision": s.decision,
        "fields_source": s.fields_source, "corrected_fields": s.corrected_fields,
        "created_at": _iso(s.created_at), "updated_at": _iso(s.updated_at),
    }


def _latest_checks(s: VerificationSession) -> list:
    return [c for c in s.checks if c.run == s.current_run]


# ---------------------------------------------------------------- health


@router.get("/health")
def health(request: Request):
    st = request.app.state
    return {"status": "ok", "face_models": st.face.available, "face": st.face.status(),
            "liveness_model": st.liveness.available, "id_reader": st.id_reader.status(),
            "saves_photos": st.saver.enabled}


# ---------------------------------------------------------------- simple face match


VERIFY_KEYS = ("decision", "reason", "score", "match_from", "review_from", "sface_cosine", "auraface_cosine",
               "models_used", "selfie_large_faces", "model_version")


def _verify_uploads(request: Request, db: Session, actor_name: str, id_photo: UploadFile, selfie: UploadFile) -> dict:
    """Shared by the API endpoint and the tester page. Nothing is stored: the images stay in memory, and only
    an audit line (decision and time taken, no images) is written."""
    st = request.app.state
    if not st.face.available:
        raise HTTPException(503, "Face models are not loaded (run scripts/download_models.py)")
    images = {}
    for name, f in (("id_photo", id_photo), ("selfie", selfie)):
        data = f.file.read(st.settings.max_upload_bytes + 1)
        if len(data) > st.settings.max_upload_bytes:
            raise HTTPException(413, f"{name}: file too large")
        try:
            images[name] = load_upload(data)
        except ValueError as exc:
            raise HTTPException(400, f"{name}: invalid image: {exc}") from exc
    t0 = time.perf_counter()
    v = st.face.verify(images["id_photo"], images["selfie"])
    ms = int((time.perf_counter() - t0) * 1000)
    audit(db, actor_name, "face_verify", decision=v["decision"], ms=ms)
    db.commit()
    return {**{k: v.get(k) for k in VERIFY_KEYS}, "ms": ms}


@router.post("/v1/face/verify")
def face_verify(
    request: Request, id_photo: UploadFile = File(...), selfie: UploadFile = File(...),
    db: Session = Depends(get_db), actor: Actor = Depends(authenticate),
):
    """Two photos in, a decision out: match | review | no_match | retry. Nothing is stored."""
    return _verify_uploads(request, db, actor.name, id_photo, selfie)


# ---------------------------------------------------------------- tester page (no API key in the browser)


# What the page tells visitors about their photos, by whether SharePoint saving is on
SAVE_NOTICE = {
    False: "Our server checks the photos and then discards them: nothing is saved there. Your own copy stays in this browser tab, "
           "encrypted, until you close it (see My checks).",
    True: "<strong>Photos you check here are saved</strong>, so the project team can look at them and recheck the results. "
          "Your own copy stays in this browser tab until you close it (see My checks).",
}
SAVE_NOTE = {False: "Our server saved nothing.", True: "The photo is saved for testing."}


@router.get("/", include_in_schema=False)
def tester_page(request: Request):
    saves = request.app.state.saver.enabled
    html = TESTER_PAGE.read_text(encoding="utf-8").replace("{{SAVE_NOTICE}}", SAVE_NOTICE[saves]) \
        .replace("{{SAVE_NOTE}}", SAVE_NOTE[saves]) \
        .replace("{{LIVE_FILES}}", f"app/live/{LIVE_VERSION}/" if _live_ready(request) else "")
    # The page may only connect to this server: this also blocks the usage statistics MediaPipe sends to Google
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "Content-Security-Policy": "connect-src 'self'"})


def _live_dir(request: Request) -> Path:
    return Path(request.app.state.settings.models_dir) / "mediapipe" / LIVE_VERSION


def _live_ready(request: Request) -> bool:
    return all((_live_dir(request) / f).is_file() for f in LIVE_FILES)


@router.get("/app/static/{name}", include_in_schema=False)
def static_file(name: str):
    if name not in STATIC_FILES:
        raise HTTPException(404, "Not found")
    return FileResponse(STATIC / name, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/app/live/{version}/{name}", include_in_schema=False)
def live_file(version: str, name: str, request: Request, accept_encoding: str = Header(default="")):
    path = _live_dir(request) / name if version == LIVE_VERSION and name in LIVE_FILES else None
    if path is None or not path.is_file():
        raise HTTPException(404, "Not found")
    headers = {"Cache-Control": "public, max-age=31536000, immutable", "Vary": "Accept-Encoding"}
    packed = path.with_name(name + ".gz")      # 14 MB -> 4 MB for the largest file
    if "gzip" in accept_encoding and packed.is_file():
        path, headers["Content-Encoding"] = packed, "gzip"
    return FileResponse(path, media_type=LIVE_FILES[name], headers=headers)


def _save_photos(app: FastAPI, photos: dict[str, bytes], valid: bool, country: str | None) -> None:
    """Background task: runs after the visitor has the answer. The audit line holds counts only."""
    saved, failed = app.state.saver.save(photos, valid, country)
    with app.state.SessionLocal() as db:
        audit(db, "tester-page", "sharepoint_save", saved=saved, failed=failed)
        db.commit()


def _save_later(request: Request, tasks: BackgroundTasks, uploads: dict[str, UploadFile | None], valid: bool,
                country: str | None = None) -> None:
    """Testing only, and only if SharePoint saving is set up. Reads the photos now: the uploads are closed once the
    answer is sent."""
    if not request.app.state.saver.enabled:
        return
    photos = {}
    for kind, f in uploads.items():
        if f is not None and f.filename:
            f.file.seek(0)
            photos[kind] = f.file.read()
    tasks.add_task(_save_photos, request.app, photos, valid, country)


@router.post("/app/verify", include_in_schema=False)
def tester_verify(
    request: Request, tasks: BackgroundTasks, id_photo: UploadFile = File(...), selfie: UploadFile = File(...),
    x_tester_code: str = Header(default=""), db: Session = Depends(get_db),
):
    """Used by the tester page: the server does the check itself, so the API key never reaches the browser.
    If TESTER_CODE is set, the page asks for it once and the browser remembers it."""
    code = request.app.state.settings.tester_code
    if code and not hmac.compare_digest(x_tester_code.encode(), code.encode()):
        raise HTTPException(401, "Access code required")
    r = _verify_uploads(request, db, "tester-page", id_photo, selfie)
    _save_later(request, tasks, {"selfie": selfie, "id_front": id_photo}, r["decision"] == "match")
    return r


# ---------------------------------------------------------------- ID card reading (advisory, nothing stored)


def _need_reader(reader: IdReader) -> None:
    if not reader.available:
        why = reader.error or ("turned off (ID_READER=false)" if not reader.enabled
                               else "PaddleOCR is not installed (pip install -r requirements-id.txt)")
        raise HTTPException(503, f"ID reader not available: {why}")


def _image(settings: Settings, name: str, f: UploadFile):
    data = f.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"{name}: file too large")
    try:
        return load_upload(data)
    except ValueError as exc:
        raise HTTPException(400, f"{name}: invalid image: {exc}") from exc


def _tester_code_ok(request: Request, x_tester_code: str) -> None:
    code = request.app.state.settings.tester_code
    if code and not hmac.compare_digest(x_tester_code.encode(), code.encode()):
        raise HTTPException(401, "Access code required")


def _read_id_upload(request: Request, db: Session, actor_name: str, id_photo: UploadFile) -> dict:
    """Shared by the API endpoint and the tester page. The image stays in memory; the audit line holds only the
    country, the number's status, whether a ٦/٩ was corrected, and the time taken (no number, no text)."""
    st = request.app.state
    reader: IdReader = st.id_reader
    _need_reader(reader)
    img = _image(st.settings, "id_photo", id_photo)
    try:
        r = reader.read(img)
    except RuntimeError as exc:
        raise HTTPException(503, f"ID reader not available: {exc}") from exc
    audit(db, actor_name, "id_read", country=r["country"], status=r["status"],
          corrected=bool(r.get("corrected_from")), ms=r["ms"])
    db.commit()
    return r


@router.post("/v1/id/read")
def id_read(request: Request, id_photo: UploadFile = File(...), db: Session = Depends(get_db),
            actor: Actor = Depends(authenticate)):
    """One ID card photo in: country, ID number and its check, data in the number vs data printed on the card,
    and the text read. Advisory only (no decision). Nothing is stored."""
    return _read_id_upload(request, db, actor.name, id_photo)


@router.post("/app/read-id", include_in_schema=False)
def tester_read_id(request: Request, tasks: BackgroundTasks, id_photo: UploadFile = File(...),
                   x_tester_code: str = Header(default=""), db: Session = Depends(get_db)):
    """Used by the tester page, with the same access code as the face check."""
    _tester_code_ok(request, x_tester_code)
    r = _read_id_upload(request, db, "tester-page", id_photo)
    valid = bool(r["country"]) and r["status"] in ("valid", "format_only")
    _save_later(request, tasks, {"id_card": id_photo}, valid, r["country"])
    return r


# ---------------------------------------------------------------- full check: selfie + ID front (+ back)


def _full_check_upload(request: Request, db: Session, actor_name: str, selfie: UploadFile, id_front: UploadFile,
                       id_back: UploadFile | None) -> dict:
    """Face match + ID reading in one run (app/full_check.py). Advisory only, nothing stored; the audit line holds
    the outcomes only (no number, no text, no images)."""
    st = request.app.state
    if not st.face.available:
        raise HTTPException(503, "Face models are not loaded (run scripts/download_models.py)")
    _need_reader(st.id_reader)
    imgs = {"selfie": _image(st.settings, "selfie", selfie), "id_front": _image(st.settings, "id_front", id_front)}
    if id_back is not None and id_back.filename:
        imgs["id_back"] = _image(st.settings, "id_back", id_back)
    t0 = time.perf_counter()
    try:
        r = full_check.run(st.face, st.id_reader, imgs["selfie"], imgs["id_front"], imgs.get("id_back"),
                           min_age=st.settings.min_age)
    except RuntimeError as exc:
        raise HTTPException(503, f"ID reader not available: {exc}") from exc
    r["ms"]["total"] = int((time.perf_counter() - t0) * 1000)
    audit(db, actor_name, "full_check", summary=r["summary"], face=r["face"]["decision"], country=r["id"]["country"],
          number_status=r["id"].get("number_status"), corrected=bool(r["id"].get("corrected_from")),
          back="id_back" in imgs, checks={c["name"]: c["status"] for c in r["checks"]}, ms=r["ms"]["total"])
    db.commit()
    return r


@router.post("/v1/full-check")
def full_check_api(request: Request, selfie: UploadFile = File(...), id_front: UploadFile = File(...),
                   id_back: UploadFile | None = File(None), db: Session = Depends(get_db),
                   actor: Actor = Depends(authenticate)):
    """Selfie + ID front (+ optional ID back) in: one summary (ok | review | retake) and every check (face, country,
    ID number, front vs back, age, card details vs number). Advisory only: nobody is approved or rejected.
    Nothing is stored."""
    return _full_check_upload(request, db, actor.name, selfie, id_front, id_back)


@router.post("/app/full-check", include_in_schema=False)
def tester_full_check(request: Request, tasks: BackgroundTasks, selfie: UploadFile = File(...),
                      id_front: UploadFile = File(...), id_back: UploadFile | None = File(None),
                      x_tester_code: str = Header(default=""), db: Session = Depends(get_db)):
    """Used by the tester page's Full check tab, with the same access code."""
    _tester_code_ok(request, x_tester_code)
    r = _full_check_upload(request, db, "tester-page", selfie, id_front, id_back)
    _save_later(request, tasks, {"selfie": selfie, "id_front": id_front, "id_back": id_back}, r["summary"] == "ok",
                r["id"]["country"])
    return r


# ---------------------------------------------------------------- sessions


@router.post("/sessions", status_code=201)
def create_session(body: SessionCreate, db: Session = Depends(get_db), actor: Actor = Depends(authenticate)):
    country = "SAU" if body.document_type == "saudi_national_id" else (body.issuing_country or "UNK").upper()
    s = VerificationSession(document_type=body.document_type, issuing_country=country,
                            test_label=body.test_label, note=body.note)
    db.add(s)
    db.flush()
    audit(db, actor.name, "session_created", s.id, document_type=s.document_type, test_label=s.test_label)
    db.commit()
    return _summary(s)


@router.get("/sessions")
def list_sessions(status: str | None = None, db: Session = Depends(get_db), actor: Actor = Depends(authenticate)):
    q = select(VerificationSession).order_by(VerificationSession.created_at.desc())
    if status:
        q = q.where(VerificationSession.status == status)
    return [_summary(s) for s in db.scalars(q).all()]


@router.get("/sessions/{sid}")
def get_session(sid: str, request: Request, db: Session = Depends(get_db), actor: Actor = Depends(authenticate)):
    s = _get_session(db, sid)
    out = _summary(s)
    out["decision_reasons"] = s.decision_reasons
    out["current_run"] = s.current_run
    out["evidence"] = [
        {"id": e.id, "kind": e.kind, "width": e.width, "height": e.height, "size_bytes": e.size_bytes,
         "sha256": e.sha256, "created_at": _iso(e.created_at), "deleted_at": _iso(e.deleted_at)}
        for e in s.evidence
    ]
    out["checks"] = [
        {"name": c.name, "status": c.status, "severity": c.severity, "score": c.score, "reason": c.reason,
         "details": c.details, "model_version": c.model_version}
        for c in _latest_checks(s)
    ]
    out["reviews"] = [
        {"reviewer": r.reviewer, "decision": r.decision, "reason": r.reason, "created_at": _iso(r.created_at)}
        for r in s.reviews
    ]
    # Personal data only for reviewers
    if actor.role == "reviewer":
        stored = load_fields(s, request.app.state.cipher)
        out["fields"] = stored.get("fields") if stored else None
        out["extracted"] = stored.get("extracted") if stored else None
    else:
        out["checks"] = [{k: v for k, v in c.items() if k != "details"} for c in out["checks"]]
    return out


# ---------------------------------------------------------------- evidence


@router.post("/sessions/{sid}/evidence", status_code=201)
def upload_evidence(
    sid: str, request: Request, kind: str = Form(...), file: UploadFile = File(...),
    db: Session = Depends(get_db), actor: Actor = Depends(authenticate),
):
    st = request.app.state
    s = _get_session(db, sid)
    if kind not in ALLOWED_EVIDENCE[s.document_type]:
        raise HTTPException(400, f"kind must be one of {sorted(ALLOWED_EVIDENCE[s.document_type])}")
    data = file.file.read(st.settings.max_upload_bytes + 1)
    if len(data) > st.settings.max_upload_bytes:
        raise HTTPException(413, "File too large")
    try:
        bgr = load_upload(data)
    except ValueError as exc:
        raise HTTPException(400, f"Invalid image: {exc}") from exc
    jpeg = encode_jpeg(bgr)  # strips EXIF/GPS metadata

    # Replace any earlier image of the same kind
    for old in s.evidence:
        if old.kind == kind and old.deleted_at is None:
            st.storage.delete(old.storage_key)
            old.deleted_at = dt.datetime.now(dt.timezone.utc)

    eid = str(uuid.uuid4())
    key = f"{s.id}/{eid}.jpg"
    st.storage.put(key, jpeg)
    h, w = bgr.shape[:2]
    ev = EvidenceFile(id=eid, session_id=s.id, kind=kind, storage_key=key,
                      sha256=hashlib.sha256(jpeg).hexdigest(), width=w, height=h, size_bytes=len(jpeg))
    db.add(ev)
    audit(db, actor.name, "evidence_uploaded", s.id, kind=kind, evidence_id=eid)
    db.commit()
    return {"id": eid, "kind": kind, "width": w, "height": h}


@router.get("/sessions/{sid}/evidence/{eid}")
def view_evidence(sid: str, eid: str, request: Request, db: Session = Depends(get_db),
                  actor: Actor = Depends(require_reviewer)):
    ev = db.get(EvidenceFile, eid)
    if ev is None or ev.session_id != sid or ev.deleted_at is not None:
        raise HTTPException(404, "Evidence not found")
    data = request.app.state.storage.get(ev.storage_key)
    audit(db, actor.name, "evidence_viewed", sid, evidence_id=eid, kind=ev.kind)
    db.commit()
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.delete("/sessions/{sid}/evidence")
def delete_evidence(sid: str, request: Request, include_fields: bool = True,
                    db: Session = Depends(get_db), actor: Actor = Depends(require_reviewer)):
    s = _get_session(db, sid)
    now = dt.datetime.now(dt.timezone.utc)
    deleted = []
    for ev in s.evidence:
        if ev.deleted_at is None:
            request.app.state.storage.delete(ev.storage_key)
            ev.deleted_at = now
            deleted.append(ev.kind)
    if include_fields:
        s.fields_encrypted = None
    audit(db, actor.name, "evidence_deleted", s.id, kinds=deleted, fields_deleted=include_fields)
    db.commit()
    return {"deleted": deleted, "fields_deleted": include_fields}


# ---------------------------------------------------------------- fields, run, review


def _norm(v) -> str:
    return " ".join(str(v or "").upper().split())


@router.put("/sessions/{sid}/fields")
def submit_fields(sid: str, body: FieldsSubmit, request: Request, db: Session = Depends(get_db),
                  actor: Actor = Depends(authenticate)):
    s = _get_session(db, sid)
    fields = body.fields.model_dump()
    extracted = body.extracted or {}
    corrected = sorted(k for k, v in extracted.items() if k in fields and _norm(v) != _norm(fields[k]))
    payload = {"fields": fields, "extracted": extracted or None, "copilot_raw": body.copilot_raw}
    s.fields_encrypted = request.app.state.cipher.encrypt(json.dumps(payload, ensure_ascii=False))
    s.fields_source = body.source
    s.corrected_fields = corrected
    audit(db, actor.name, "fields_submitted", s.id, source=body.source, corrected_fields=corrected)
    db.commit()
    return {"corrected_fields": corrected}


@router.post("/sessions/{sid}/run")
def run_checks(sid: str, request: Request, db: Session = Depends(get_db), actor: Actor = Depends(authenticate)):
    s = _get_session(db, sid)
    if s.status in ("verified", "rejected") and s.reviews:
        raise HTTPException(409, "Session already has a final review decision")
    run_pipeline(db, s, request.app.state, actor.name)
    db.expire_all()  # reload relationships (new checks were added by foreign key)
    return get_session(sid, request, db, actor)


@router.post("/sessions/{sid}/review")
def review(sid: str, body: ReviewSubmit, db: Session = Depends(get_db), actor: Actor = Depends(require_reviewer)):
    s = _get_session(db, sid)
    if s.decision is None:
        raise HTTPException(409, "Run the checks before reviewing")
    db.add(VerificationReview(session_id=s.id, reviewer=actor.name, decision=body.decision, reason=body.reason))
    s.status = body.decision
    audit(db, actor.name, "review_decision", s.id, decision=body.decision, automated_decision=s.decision)
    db.commit()
    return _summary(s)


# ---------------------------------------------------------------- audit and report


@router.get("/audit")
def audit_log(session_id: str | None = None, limit: int = 200, db: Session = Depends(get_db),
              actor: Actor = Depends(require_reviewer)):
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000))
    if session_id:
        q = q.where(AuditLog.session_id == session_id)
    return [{"at": _iso(a.at), "actor": a.actor, "action": a.action, "session_id": a.session_id,
             "details": a.details} for a in db.scalars(q).all()]


@router.get("/report")
def report(db: Session = Depends(get_db), actor: Actor = Depends(require_reviewer)):
    """One row per session with scores and outcomes, for threshold calibration and accuracy tracking."""
    rows = []
    for s in db.scalars(select(VerificationSession).order_by(VerificationSession.created_at)).all():
        checks = {c.name: c for c in _latest_checks(s)}
        last_review = s.reviews[-1] if s.reviews else None
        face, live = checks.get("face_similarity"), checks.get("liveness_pad")
        dup = checks.get("duplicate_document")
        rows.append({
            "session_id": s.id, "created_at": _iso(s.created_at), "document_type": s.document_type,
            "issuing_country": s.issuing_country, "test_label": s.test_label, "fields_source": s.fields_source,
            "corrected_field_count": len(s.corrected_fields or []),
            "corrected_fields": ",".join(s.corrected_fields or []),
            "automated_decision": s.decision, "status": s.status,
            "face_similarity": face.score if face else None,
            "liveness_score": live.score if live else None,
            "quality_failures": sum(1 for c in checks.values() if c.name.startswith("quality_") and c.status == "fail"),
            "rule_failures": sum(1 for c in checks.values()
                                 if c.status == "fail" and not c.name.startswith(("quality_", "face_", "evidence_"))),
            "duplicate": bool(dup and dup.status == "fail"),
            "review_decision": last_review.decision if last_review else None,
            "reviewer": last_review.reviewer if last_review else None,
        })
    return rows


# ---------------------------------------------------------------- app factory


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not settings.fingerprint_secret:
            raise RuntimeError("FINGERPRINT_SECRET is not set (see .env.example)")
        engine = make_engine(settings.database_url)
        Base.metadata.create_all(engine)
        app.state.settings = settings
        app.state.SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
        app.state.storage = LocalEncryptedStorage(settings.storage_dir, settings.evidence_key)
        app.state.cipher = FieldCipher(settings.evidence_key)
        app.state.saver = SharePointSaver(settings)
        app.state.face = FaceEngine(settings.models_dir, settings.yunet_model, settings.sface_model,
                                    settings.scrfd_model, settings.auraface_model, settings.face_calibration)
        app.state.liveness = LivenessEngine(settings.models_dir, settings.liveness_model)
        app.state.id_reader = IdReader(settings.id_reader)
        app.state.id_reader.warm_up()
        yield
        app.state.saver.close()
        engine.dispose()

    app = FastAPI(title="Identity Verification POC", version="0.1.0", lifespan=lifespan)
    app.include_router(router)
    return app


app = create_app()
