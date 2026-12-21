from sqlalchemy.orm import Session

from .models import AuditLog


def audit(db: Session, actor: str, action: str, session_id: str | None = None, **details) -> None:
    """Add an audit entry. The caller commits. Never put ID numbers, names or images in details."""
    db.add(AuditLog(actor=actor, action=action, session_id=session_id, details=details))
