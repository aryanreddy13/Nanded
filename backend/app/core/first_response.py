"""Has a person answered the complaint in time (24 hours by default)? The automatic message never counts, nor does opening
the case or pressing "seen". What counts is a decision or a report about the case by an officer or a supervisor."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from sqlmodel import Session

from app.core.dates import aware
from app.db.models import FirstResponse, Grievance
from app.domain.models import DomainConfig

NOTE = 20  # characters of a note that says something
COUNTS = {"assign", "category", "closure_report", "work_order", "review:low_confidence", "review:supervisor", "review:sensitive", "review:reassign",
          "review:closure"}
WITH_NOTE = {"status", "department_task"}  # a click alone says nothing to anybody


def expected(session: Session, domain: DomainConfig, g: Grievance) -> None:
    """Part of the transaction that saves the complaint."""
    session.add(FirstResponse(grievance_id=g.id, due_at=aware(g.submitted_at) + timedelta(hours=domain.escalation.first_response_hours)))


def by_a_person(session: Session, gid: str, user: str, tool: str, note: str | None, now: datetime | None = None) -> None:
    """Called with every human action. Only the first one that counts is kept, whoever is faster."""
    if tool in COUNTS or (tool in WITH_NOTE and len((note or "").strip()) >= NOTE):
        session.execute(update(FirstResponse).where(FirstResponse.grievance_id == gid, FirstResponse.responded_at.is_(None))
                        .values(responded_at=now or datetime.now(timezone.utc), responded_by=user, how=tool))


def view(session: Session, gid: str) -> dict | None:
    """For everybody who may open the case; says nothing about who answered. None: from before this rule."""
    r = session.get(FirstResponse, gid)
    if r is None:
        return None
    late = r.missed_at is not None or (r.responded_at is not None and aware(r.responded_at) > aware(r.due_at))
    return {"due_at": r.due_at, "responded_at": r.responded_at,
            "status": ("answered_late" if late else "answered") if r.responded_at else "missed" if late else "waiting"}
