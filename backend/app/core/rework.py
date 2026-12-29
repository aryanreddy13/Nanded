"""Deadlines of a reopened grievance.

`Grievance.due_at` is the original deadline, counted from the first submission. Reopening never moves it. What has to be
done again gets a deadline of its own: one ReworkDeadline row per reopening, kept for ever. Its days come from the policy
in force when the case is reopened, and later policies do not change a date that was already given."""
import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import update
from sqlmodel import Session, select

from app.core.dates import aware, day, ist
from app.db.models import (Alert, CheckpointFired, Grievance, GrievanceStatus, OutboxMessage, PolicyChange, ReworkDeadline,
                           StatusEvent)
from app.domain.models import Category, DomainConfig
from app.ledger import chain
from app.ledger.records import AIRecord

log = logging.getLogger("nyaya.rework")


def days_for(domain: DomainConfig, cat: Category | None) -> int:
    """The policy's rework_sla_days for the category; without one the domain's default, but never more than the
    category allows for the whole repair."""
    if cat is None:
        return domain.rework_sla_days
    return cat.rework_sla_days or min(domain.rework_sla_days, cat.sla_days)


def rounds(session: Session, gid: str) -> list[ReworkDeadline]:
    return list(session.exec(select(ReworkDeadline).where(ReworkDeadline.grievance_id == gid).order_by(ReworkDeadline.round)))


def current(session: Session, g: Grievance) -> ReworkDeadline | None:
    """The newest round, of a case that was ever reopened."""
    return rounds(session, g.id)[-1] if g.rework_due_at else None


def latest(session: Session, ids: list[str]) -> dict[str, ReworkDeadline]:
    """The newest round of each of these cases, for lists."""
    return {r.grievance_id: r for r in session.exec(select(ReworkDeadline).where(ReworkDeadline.grievance_id.in_(ids)).order_by(ReworkDeadline.round))}


def open_round(session: Session, domain: DomainConfig, g: Grievance, user: str, now: datetime) -> ReworkDeadline:
    """The next round. Commits nothing. Its key makes the database refuse the same round a second time."""
    days = days_for(domain, domain.rule(g.category_id, g.taluka))
    before = rounds(session, g.id)
    row = ReworkDeadline(grievance_id=g.id, round=before[-1].round + 1 if before else 1, opened_at=now, due_at=now + timedelta(days=days),
                         sla_days=days, policy_version=domain.policy_version, opened_by=user)
    session.add(row)
    g.rework_due_at = row.due_at
    return row


def words(g: Grievance) -> str:
    """For messages to officers: which deadline counts now, and the original one beside it."""
    if g.rework_due_at is None:
        return f"due {ist(g.due_at):%Y-%m-%d}"
    return f"rework due {ist(g.rework_due_at):%Y-%m-%d} (original deadline {ist(g.due_at):%Y-%m-%d})"


def days_text(g: Grievance) -> str:
    """As `words`, in the form used in notes and work orders."""
    return f"Due {day(g.due_at)}." if g.rework_due_at is None else f"Rework due {day(g.rework_due_at)}; original deadline {day(g.due_at)}."


def original_status(g: Grievance, now: datetime) -> str:
    """running | met | missed. Judged by when the case was finally closed; no reopening and no rework changes it."""
    closed = g.status == GrievanceStatus.CLOSED and g.closed_at is not None
    if aware(g.closed_at if closed else now) > aware(g.due_at):
        return "missed"
    return "met" if closed else "running"


def _is(e: StatusEvent, status: GrievanceStatus) -> bool:
    return e.to_status == status.value and e.from_status != e.to_status


def view(g: Grievance, rows: list[ReworkDeadline], events: list[StatusEvent], now: datetime) -> dict:
    """Both kinds of deadline with their state. A round is running, awaiting (done in time, the citizen has to answer),
    met, rejected (done or claimed in time, but reopened again) or missed."""
    # When each round's repair was accepted: the first provisional closure after its reopening, in the order recorded.
    done: list[datetime | None] = []
    for e in sorted(events, key=lambda e: e.id or 0):
        if _is(e, GrievanceStatus.REOPENED):
            done.append(None)
        elif _is(e, GrievanceStatus.PROVISIONALLY_CLOSED) and done and done[-1] is None:
            done[-1] = aware(e.at)
    done = [done[r.round - 1] if r.round <= len(done) else None for r in rows]
    out = []
    for i, r in enumerate(rows):
        last = i == len(rows) - 1
        end = done[i] or (aware(g.closed_at) if last and g.closed_at else now if last else aware(rows[i + 1].opened_at))
        if end > aware(r.due_at):
            state = "missed"
        elif not last:
            state = "rejected"
        elif g.status == GrievanceStatus.CLOSED:
            state = "met"
        else:
            state = "awaiting" if g.status == GrievanceStatus.PROVISIONALLY_CLOSED else "running"
        out.append({"round": r.round, "from": r.opened_at, "due_at": r.due_at, "days": r.sla_days, "status": state})
    return {"original": {"from": g.submitted_at, "due_at": g.due_at, "status": original_status(g, now)}, "rework": out}


def restore(engine) -> int:
    """Cases reopened before rework deadlines existed: reopening wrote a new period over the original deadline. Put the
    original back, and keep the overwritten date as the round's deadline, since that is what was promised. Runs at
    startup; each case once, all of them in one transaction."""
    with Session(engine) as session:
        old = session.exec(select(Grievance.id).where(Grievance.sla_started_at.is_not(None), Grievance.rework_due_at.is_(None))).first()
        if old is None:
            return 0
        done = chain.in_one(session, lambda record: _restore(session, record))
    log.info("original deadlines restored for %d reopened cases", done)
    return done


def _recorded(session: Session, gid: str) -> tuple[list[tuple[datetime, datetime]], list[datetime]]:
    """What is still known about a case's earlier deadlines: which one was in force when, from the policy updates and the
    work orders sent; and the one each reopening gave."""
    known, given = [], []
    for c in session.exec(select(PolicyChange).where(PolicyChange.grievance_id == gid)):
        at = aware(c.at)
        known += [(at - timedelta(microseconds=1), aware(c.old_due_at)), (at, aware(c.new_due_at))]
    for m in session.exec(select(OutboxMessage).where(OutboxMessage.grievance_id == gid, OutboxMessage.channel == "webhook").order_by(OutboxMessage.id)):
        try:
            body = json.loads(m.body_redacted)
            due = aware(datetime.fromisoformat(body["due_at"]))
        except (ValueError, KeyError, TypeError):
            continue
        if body.get("event") == "WORK_ORDER_REOPENED":
            given.append(due)
        else:
            known.append((aware(m.created_at), due))
    return sorted(known), given


def _restore(session: Session, record) -> int:
    # A write first: from here on no other server can be doing the same.
    session.connection().execute(update(Grievance).where(Grievance.id == "").values(id=""))
    todo = session.exec(select(Grievance).where(Grievance.sla_started_at.is_not(None), Grievance.rework_due_at.is_(None)).order_by(Grievance.id)).all()
    for g in todo:
        start, sent = aware(g.sla_started_at), aware(g.submitted_at)
        span = aware(g.due_at) - start
        if span <= timedelta(0) or span % timedelta(days=1):  # a category set later had already counted from the submission
            span = aware(g.due_at) - sent
        days = max(1, span.days)
        events = session.exec(select(StatusEvent).where(StatusEvent.grievance_id == g.id)).all()
        again = [aware(e.at) for e in sorted(events, key=lambda e: e.id) if _is(e, GrievanceStatus.REOPENED)] or [start]
        known, given = _recorded(session, g.id)
        before = [due for at, due in known if at < again[0]]
        periods = [[due for at, due in known if a < at < b] for a, b in zip(again, again[1:] + [datetime.max.replace(tzinfo=start.tzinfo)])]
        if len(given) == len(again):
            periods = [[due, *later] for due, later in zip(given, periods)]
        for n, (a, dues) in enumerate(zip(again[:-1], periods), 1):  # the last round is the one the case still holds
            if dues:
                session.add(ReworkDeadline(grievance_id=g.id, round=n, opened_at=a, due_at=dues[-1], sla_days=max(1, round((dues[-1] - a) / timedelta(days=1))),
                                           policy_version=None, opened_by="before rework deadlines"))
        # Without a record: a reopening gave the days that the category had at that moment, as the submission had.
        original = before[-1] if before else sent + timedelta(days=max(1, round((periods[0][0] - again[0]) / timedelta(days=1))) if periods[0] else days)
        row = ReworkDeadline(grievance_id=g.id, round=len(again), opened_at=start,
                             due_at=start + timedelta(days=days), sla_days=days, policy_version=g.policy_version, opened_by="before rework deadlines")
        now = datetime.now(start.tzinfo)
        # The markers there are belong to the new round; the original's were removed when the case was reopened.
        for kind in ("remind", "workload", "escalate"):
            fired = session.get(CheckpointFired, (g.id, kind))
            if fired is not None:
                session.add(CheckpointFired(grievance_id=g.id, checkpoint=f"rework{row.round}:{kind}", fired_at=fired.fired_at))
            elif kind == "escalate" and (told := session.exec(select(Alert).where(Alert.grievance_id == g.id, Alert.kind == "escalation")).first()):
                session.add(CheckpointFired(grievance_id=g.id, checkpoint=kind, fired_at=told.created_at))
        g.due_at, g.rework_due_at, g.sla_started_at = original, row.due_at, None
        note = f"original deadline {day(g.due_at)} restored{'' if before else ' (worked out from the reopening, no older record)'}; {day(row.due_at)} is the deadline of the rework"
        session.add_all([row, g, StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="AI_SYSTEM", note=note, at=now)])
        record(AIRecord(actor="AI_SYSTEM", model="deterministic-policy", confidence=1.0, timestamp=now, reasoning_summary=note, tool="rework",
                        record_id=g.id, policy_rule=None, decision="ORIGINAL_DEADLINE_RESTORED"))
    return len(todo)
