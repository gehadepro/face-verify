"""POC-level access control: shared API keys in headers.

Replace with real user accounts / SSO before any non-test use.
"""

import hmac
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request


@dataclass
class Actor:
    role: str  # submitter | reviewer
    name: str


def _eq(a: str, b: str) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())


def authenticate(
    request: Request,
    x_api_key: str = Header(default=""),
    x_reviewer: str = Header(default="reviewer"),
) -> Actor:
    s = request.app.state.settings
    if _eq(x_api_key, s.reviewer_key):
        return Actor(role="reviewer", name=f"reviewer:{x_reviewer[:100]}")
    if _eq(x_api_key, s.api_key):
        return Actor(role="submitter", name="submitter")
    raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


def require_reviewer(actor: Actor = Depends(authenticate)) -> Actor:
    if actor.role != "reviewer":
        raise HTTPException(status_code=403, detail="Reviewer key required")
    return actor
