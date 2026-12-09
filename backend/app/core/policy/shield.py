"""Shield Mode for sensitive / identity-hiding categories (spec 5.2).

Redact before any LLM sees the text, pin routing to the responsible protected department, issue a
random case token (only its SHA-256 is stored), and lock sensitive cases to human review.
"""
from pydantic import BaseModel

from app.domain.models import Category, DomainConfig
from app.privacy.identity import new_case_token
from app.privacy.redact import redact


class ShieldResult(BaseModel):
    active: bool
    redacted_text: str
    token: str | None = None  # shown to the citizen once; never persisted
    token_hash: str | None = None
    department_id: str
    contact_tier: str
    lock_human: bool
    hide_identity: bool


def apply_shield(text: str, category: Category, domain: DomainConfig) -> ShieldResult:
    active = category.sensitive or category.identity_hiding
    redacted = redact(text).text
    token = token_hash = None
    if active:
        token, token_hash = new_case_token()
    return ShieldResult(
        active=active,
        redacted_text=redacted,
        token=token,
        token_hash=token_hash,
        department_id=category.responsible_department_id,  # never overridable by the router
        contact_tier="Critical" if category.sensitive else "Standard",
        lock_human=category.sensitive,  # RULE-1
        hide_identity=category.identity_hiding,
    )
