from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlmodel import Session, func, select

from app.api.deps import get_domain, get_session, require_officer
from app.db.models import OutboxMessage
from app.domain.models import DomainConfig, Officer
from app.jobs.watchdog import open_load

router = APIRouter(prefix="/api/officers", tags=["officers"], dependencies=[Depends(require_officer)])
TASKS = ("assigned", "work_order")  # messages that bring an officer new work


@router.get("/workload")
def workload(session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    counts = open_load(session)
    return [{"officer_id": o.officer_id, "name": o.name, "department_id": o.department_id, "level": o.level,
             "open": counts.get(o.officer_id, 0), "max_load": o.max_load}
            for o in sorted(domain.officers.values(), key=lambda o: o.officer_id)]


@router.get("/me/tasks")
def my_tasks(after: int = 0, me: Officer = Depends(require_officer), session: Session = Depends(get_session)) -> dict:
    """Work given to the logged-in officer since message `after`, the last day only. Asked every few seconds."""
    mine = (OutboxMessage.recipient_ref == f"officer:{me.officer_id}", OutboxMessage.template.in_(TASKS))
    rows = session.exec(select(OutboxMessage).where(*mine, OutboxMessage.id > after, OutboxMessage.created_at >=
                                                    datetime.now(timezone.utc) - timedelta(days=1)).order_by(OutboxMessage.id)).all()
    return {"latest": max(after, session.exec(select(func.max(OutboxMessage.id)).where(*mine)).one() or 0),
            "tasks": [{"id": m.id, "kind": m.template, "grievance_id": m.grievance_id, "at": m.created_at} for m in rows]}
