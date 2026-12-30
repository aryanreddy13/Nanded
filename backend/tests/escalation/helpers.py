"""A water leakage in Nanded whose officer reported it as repaired, and a clock that only the test moves."""
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app.core.closure_flow import provisionally_close
from app.db.models import CaseStanding, EscalationEvent, Grievance, GrievanceStatus, OutboxMessage, PriorityEntry
from app.jobs.clock import FakeClock
from app.jobs.watchdog import run_tick
from app.notify.channels import Notifier
from tests.rules.helpers import PHONE, add_case, rows

GID = "NND-2026-000700"
START = datetime(2026, 9, 1, 4, 30, tzinfo=timezone.utc)
DUTY, BOSS, SENIOR = "D002-O2", "D002-O1", "D002-S1"
AUTHORITY = "role:District Collector Office"


def utc(t):
    return t if t is None or t.tzinfo else t.replace(tzinfo=timezone.utc)


def leak(app, gid=GID, **more):
    app.state.clock = FakeClock(more.pop("clock", START))
    return add_case(app, gid, **{"category_id": "C003", "officer": DUTY, "submitted": START, "priority": "HIGH", **more})


def repaired(app, gid=GID, hours=0):
    app.state.clock.advance(timedelta(hours=hours))
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        g.status = GrievanceStatus.IN_PROGRESS
        s.add(g)
        provisionally_close(s, g, app.state.domain, "HUMAN", "D001-O1", "repair verified", app.state.clock.now())
        s.commit()


def dispute(c, gid=GID, reason="Water is still leaking"):
    return c.post(f"/api/grievances/{gid}/dispute", json={"phone": PHONE, "reason": reason})


def tick(app, hours=0):
    if hours:
        app.state.clock.advance(timedelta(hours=hours))
    with Session(app.state.engine) as s:
        return run_tick(s, app.state.rules.current(), app.state.clock, Notifier.mock(s))


def events(app, gid=GID) -> list[EscalationEvent]:
    return sorted(rows(app, EscalationEvent, grievance_id=gid), key=lambda e: e.id)


def moves(app, gid=GID):
    return [(e.trigger, e.to_level, e.to_officer_id) for e in events(app, gid) if e.outcome == "moved"]


def scores(app, gid=GID) -> list[PriorityEntry]:
    return sorted(rows(app, PriorityEntry, grievance_id=gid), key=lambda e: e.seq)


def standing(app, gid=GID) -> CaseStanding:
    with Session(app.state.engine) as s:
        return s.get(CaseStanding, gid)


def mails(app, to, gid=GID, template=None) -> list[OutboxMessage]:
    with Session(app.state.engine) as s:
        q = select(OutboxMessage).where(OutboxMessage.grievance_id == gid, OutboxMessage.recipient_ref == to)
        return list(s.exec(q.where(OutboxMessage.template == template) if template else q))


def case(app, gid=GID) -> Grievance:
    with Session(app.state.engine) as s:
        return s.get(Grievance, gid)
