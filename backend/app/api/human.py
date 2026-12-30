"""Shared helpers for human actions: ledger entries (RULE-5) and status events."""
from datetime import datetime, timezone

from sqlmodel import Session

from app.core.first_response import by_a_person
from app.db.models import Grievance, GrievanceStatus, StatusEvent
from app.ledger.chain import append
from app.ledger.records import HumanRecord


def log_human(session: Session, user: str, tool: str, record_id: str, decision: str, note: str | None = None) -> None:
    by_a_person(session, record_id, user, tool, note)
    append(session, HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc), tool=tool,
                                record_id=record_id, decision=decision, note=note))


def set_status(session: Session, g: Grievance, to: GrievanceStatus, user: str, note: str = "") -> None:
    if g.status != to:
        session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=to, actor="HUMAN", user_id=user, note=note))
        g.status = to
    session.add(g)
