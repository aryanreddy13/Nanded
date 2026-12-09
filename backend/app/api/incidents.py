from fastapi import APIRouter, Depends
from sqlmodel import Session

from app.api.deps import get_session
from app.core.incidents import incidents_view

router = APIRouter(prefix="/api/incidents", tags=["incidents"])


@router.get("")
def list_incidents(session: Session = Depends(get_session)) -> list[dict]:
    """Human-confirmed incidents; each grievance keeps its own ID, status and history (RULE-4)."""
    return incidents_view(session)
