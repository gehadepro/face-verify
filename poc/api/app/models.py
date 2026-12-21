import datetime as dt
import uuid

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class VerificationSession(Base):
    __tablename__ = "verification_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    document_type: Mapped[str] = mapped_column(String(32))  # saudi_national_id | passport
    issuing_country: Mapped[str] = mapped_column(String(3))
    # Ground-truth label for research metrics: genuine | impostor | attack_print | attack_screen | unknown
    test_label: Mapped[str] = mapped_column(String(32), default="unknown")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    # draft -> retry | rejected | pending_review -> verified | rejected | retry_requested
    status: Mapped[str] = mapped_column(String(32), default="draft")
    decision: Mapped[str | None] = mapped_column(String(32), nullable=True)  # automated decision
    decision_reasons: Mapped[list] = mapped_column(JSON, default=list)
    current_run: Mapped[int] = mapped_column(Integer, default=0)

    # Extracted fields are encrypted at rest (contain ID number, DOB, name).
    fields_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    fields_source: Mapped[str | None] = mapped_column(String(32), nullable=True)  # copilot_manual | typed
    corrected_fields: Mapped[list] = mapped_column(JSON, default=list)  # names only, no values

    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    evidence: Mapped[list["EvidenceFile"]] = relationship(back_populates="session", cascade="all, delete-orphan")
    checks: Mapped[list["VerificationCheck"]] = relationship(back_populates="session", cascade="all, delete-orphan")
    reviews: Mapped[list["VerificationReview"]] = relationship(back_populates="session", cascade="all, delete-orphan")


class EvidenceFile(Base):
    __tablename__ = "evidence_files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(ForeignKey("verification_sessions.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))  # doc_front | doc_back | passport_page | selfie
    storage_key: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    session: Mapped[VerificationSession] = relationship(back_populates="evidence")


class VerificationCheck(Base):
    __tablename__ = "verification_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("verification_sessions.id"), index=True)
    run: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))  # pass | fail | warn | advisory | not_available
    severity: Mapped[str] = mapped_column(String(16), default="")  # for fails: retry | review | reject
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    model_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    session: Mapped[VerificationSession] = relationship(back_populates="checks")


class VerificationReview(Base):
    __tablename__ = "verification_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("verification_sessions.id"), index=True)
    reviewer: Mapped[str] = mapped_column(String(128))
    decision: Mapped[str] = mapped_column(String(32))  # verified | rejected | retry_requested
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)

    session: Mapped[VerificationSession] = relationship(back_populates="reviews")


class DocumentFingerprint(Base):
    """Keyed hash of (country, document number) so duplicates can be found without storing the number in clear."""

    __tablename__ = "document_fingerprints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("verification_sessions.id"), index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)
    actor: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(64))
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
