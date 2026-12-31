"""Extension 02 API: security event audit log and suspicious-content inspection."""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.api.deps import get_session, require_officer, require_supervisor
from app.db.models import SecurityEvent
from app.security.detector import detect_suspicious

router = APIRouter(prefix="/api/security", tags=["security"])


class CheckInputIn(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    source: str = Field(default="complaint", max_length=40)


@router.get("/events")
def list_security_events(
    grievance_id: str | None = Query(default=None),
    category: str | None = Query(default=None),
    source: str | None = Query(default=None),
    blocked: bool | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    supervisor: str = Depends(require_supervisor),
    session: Session = Depends(get_session),
) -> list[dict]:
    """Supervisor/admin view of suspicious-content warnings and blocked unauthorized actions."""
    q = select(SecurityEvent).order_by(SecurityEvent.id.desc()).limit(limit)
    if grievance_id:
        q = q.where(SecurityEvent.grievance_id == grievance_id)
    if category:
        q = q.where(SecurityEvent.category == category)
    if source:
        q = q.where(SecurityEvent.source == source)
    if blocked is not None:
        q = q.where(SecurityEvent.blocked == blocked)
    rows = session.exec(q).all()
    return [
        {
            "id": r.id,
            "event_kind": r.event_kind,
            "category": r.category,
            "grievance_id": r.grievance_id,
            "task_id": r.task_id,
            "source": r.source,
            "attempted_action": r.attempted_action,
            "blocked": r.blocked,
            "reason": r.reason,
            "actor_id": r.actor_id,
            "actor_role": r.actor_role,
            "processing_continued": r.processing_continued,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/check-input", dependencies=[Depends(require_officer)])
def check_input(body: CheckInputIn) -> dict:
    """Staff helper to inspect untrusted text for suspicious instructions (warning only, never authoritative)."""
    return detect_suspicious(body.text, source=body.source).to_dict()
