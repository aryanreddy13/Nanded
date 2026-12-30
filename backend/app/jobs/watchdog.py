"""SLA watchdog (spec 5.8, plan Task 2.5).

Checkpoints at 50% / 75% / 90% of the SLA, moved earlier by breach risk (f = 1 - 0.4 * p_miss):
- remind:   notify the department on the tier's cadence (then keep following the cadence; Critical repeats
            every 30 min until acknowledged). A substantive progress update by the department pauses reminders.
- workload: if the department is overloaded or the breach risk is high, the supervisor is told. A recommendation:
            the watchdog never moves a case (RULE-8).
- unassigned: a case that no department has yet is brought to the supervisor at the 50% mark, and again at 90%.
- accept:   a department that neither accepted nor transferred a case is reminded once, then the supervisor is told.
- escalate: alert + notify the supervisor, with deadline status and reminder history. Never paused.
- after the deadline: app/core/escalation.py hands the case one level up and works out its priority again.
Every action is an AI_SYSTEM ledger entry (RULE-5). Deterministic code only; no LLM.
"""
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.db.models import (
    DepartmentTask, TaskStatus, Alert, CheckpointFired, Grievance, GrievanceStatus, StatusEvent, WatchdogState, WorkOrder,
)
from app.core import assessments, rework, same_problem, tasks
from app.domain.models import DomainConfig
from app.notify.cadence import next_contact
from app.notify.channels import OutgoingMessage
from app.notify.updates import announce

log = logging.getLogger(__name__)
OPEN = (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED)
BASE_FRACTIONS = (("remind", 0.50), ("workload", 0.75), ("escalate", 0.90))
MIN_PROGRESS_NOTE = 20
NO_OWNER = (GrievanceStatus.SUBMITTED, GrievanceStatus.HUMAN_REVIEW, *OPEN)


class Checkpoint(BaseModel):
    kind: str
    at: datetime


@dataclass
class TickReport:
    reminders: int = 0
    workload_warnings: int = 0
    escalations: int = 0
    paused: int = 0
    checked: int = 0
    unassigned: int = 0
    not_accepted: int = 0
    handed_up: int = 0  # Extension 07: one level up after a missed deadline
    interventions: int = 0
    priorities: int = 0


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def checkpoints(sla_start: datetime, due_at: datetime, p_miss: float | None) -> list[Checkpoint]:
    f = 1 - 0.4 * min(1.0, max(0.0, p_miss or 0.0))
    start, span = _aware(sla_start), _aware(due_at) - _aware(sla_start)
    return [Checkpoint(kind=k, at=start + span * (frac * f)) for k, frac in BASE_FRACTIONS]


def tier_of(g: Grievance) -> str:
    return (g.priority or "LOW").title()


def open_load(session: Session) -> dict[str, int]:
    """Open cases per department: those it has, and those it has a work order or a department task for."""
    own = session.exec(select(Grievance.officer_id, Grievance.id).where(
        Grievance.officer_id.is_not(None), Grievance.status.in_(OPEN))).all()
    orders = session.exec(select(WorkOrder.officer_id, WorkOrder.grievance_id).join(
        Grievance, Grievance.id == WorkOrder.grievance_id).where(Grievance.status.in_(OPEN), WorkOrder.ended_at.is_(None))).all()
    parts = session.exec(select(DepartmentTask.officer_id, DepartmentTask.grievance_id).join(Grievance, Grievance.id == DepartmentTask.grievance_id).where(
        Grievance.status.in_(OPEN), DepartmentTask.officer_id.is_not(None), DepartmentTask.status != TaskStatus.COMPLETED)).all()
    return dict(Counter(officer for officer, _ in {tuple(r) for r in (*own, *orders, *parts)}))


def escalation_target(domain: DomainConfig, g: Grievance) -> tuple[int, str, str]:
    """(level, role, recipient_ref) one level above who answers for the case now: the supervisor, then the authority."""
    if (g.escalation_level or 1) < 2:
        boss = domain.officers[domain.accounts.supervisor_id]
        return boss.level, next((e.role for e in domain.escalation_chain if e.level == boss.level), boss.name), f"officer:{boss.officer_id}"
    who = domain.escalation.authority
    return g.escalation_level + 1, who, f"role:{who}"


def _top(domain: DomainConfig, level: int) -> bool:
    """`level` lies above the chain. The authority there hears once that a person has to step in (core/escalation.py)."""
    return level > max((e.level for e in domain.escalation_chain), default=level)


def _paused(session: Session, g: Grievance, now: datetime, hours: int) -> bool:
    since = now - timedelta(hours=hours)
    for e in session.exec(select(StatusEvent).where(StatusEvent.grievance_id == g.id,
                                                    StatusEvent.to_status == GrievanceStatus.IN_PROGRESS)):
        if e.user_id == g.officer_id and len((e.note or "").strip()) >= MIN_PROGRESS_NOTE and _aware(e.at) >= since \
                and _aware(e.at) <= now:
            return True
    return False


def _acked(session: Session, g: Grievance) -> bool:
    if g.status == GrievanceStatus.IN_PROGRESS:
        return True
    return session.exec(select(Alert).where(Alert.grievance_id == g.id, Alert.kind == "reminder",
                                            Alert.acknowledged_by.is_not(None))).first() is not None


def _state(session: Session, g: Grievance) -> WatchdogState:
    st = session.get(WatchdogState, g.id)
    if st is None:
        st = WatchdogState(grievance_id=g.id)
        session.add(st)
    return st


def _fired(session: Session, g: Grievance, kind: str) -> bool:
    return session.get(CheckpointFired, (g.id, kind)) is not None


def _mark(session: Session, g: Grievance, kind: str, now: datetime) -> None:
    session.add(CheckpointFired(grievance_id=g.id, checkpoint=kind, fired_at=now))


@dataclass
class Track:
    """The deadline the department works towards now, and the prefix of its markers. Every rework has its own, so that
    nothing sent for the original deadline or for an earlier round is forgotten."""
    start: datetime
    due: datetime
    prefix: str = ""

    @property
    def text(self) -> str:
        return "rework " if self.prefix else ""


def track_of(session: Session, g: Grievance) -> Track:
    r = rework.current(session, g)
    return Track(r.opened_at, r.due_at, f"rework{r.round}:") if r else Track(g.submitted_at, g.due_at)


def _when(label: str, due: datetime, now: datetime) -> str:
    hours = (_aware(due) - now).total_seconds() / 3600
    return f"{label} {_aware(due):%Y-%m-%d %H:%M} UTC (" + (f"{hours:.0f} h left)" if hours >= 0 else f"breached {-hours:.0f} h ago)")


def _remind(session, domain, notifier, g, now, st, first: bool) -> bool:
    """Send one reminder round per the tier cadence; False when the cadence says nothing is due yet."""
    tier = tier_of(g)
    specs = next_contact(tier, None if first else st.last_reminder_at and _aware(st.last_reminder_at),
                         _acked(session, g), now, domain)
    if not specs:
        return False
    above, _, sup = escalation_target(domain, g)
    for spec in specs:
        if spec.to != "officer" and _top(domain, above):
            continue
        recipient = f"officer:{g.officer_id}" if spec.to == "officer" else sup
        notifier.send(OutgoingMessage(channel=spec.channel, recipient_ref=recipient, template=spec.template,
                                      body=f"Reminder: grievance {g.id} ({g.priority}) is due {_aware(g.due_at):%Y-%m-%d %H:%M} UTC."
                                      if g.rework_due_at is None else
                                      f"Reminder: the rework of grievance {g.id} ({g.priority}) is due {_aware(g.rework_due_at):%Y-%m-%d %H:%M} UTC. "
                                      f"Its original deadline is {_aware(g.due_at):%Y-%m-%d %H:%M} UTC.",
                                      grievance_id=g.id, tier=tier))
    st.last_reminder_at, st.reminders_sent = now, st.reminders_sent + 1
    session.add(st)
    if first:
        session.add(Alert(kind="reminder", grievance_id=g.id, checkpoint="remind", tier=tier,
                          message=f"reminder sent to {g.officer_id} for {g.id}", created_at=now))
    return True


def reset_for_new_department(session: Session, g: Grievance) -> None:
    """A new department gets its own first reminder and workload check. The escalation marker stays: the supervisor
    already knows. Watchdog bookkeeping only; the grievance record and its history are untouched."""
    for order in session.exec(select(WorkOrder).where(WorkOrder.grievance_id == g.id, WorkOrder.ended_at.is_(None))):
        order.ended_at = datetime.now(timezone.utc)
        session.add(order)
    prefix = track_of(session, g).prefix
    for kind in ("remind", "workload"):
        row = session.get(CheckpointFired, (g.id, prefix + kind))
        if row is not None:
            session.delete(row)
    st = session.get(WatchdogState, g.id)
    if st is not None:
        st.last_reminder_at = None
        session.add(st)


def reset_for_reopen(session: Session, g: Grievance) -> None:
    """The rework has checkpoints of its own (Track), so the markers of what was sent before stay. Only the cadence
    starts again."""
    st = session.get(WatchdogState, g.id)
    if st is not None:
        st.last_reminder_at = None
        session.add(st)


def _current_breach(domain: DomainConfig, g: Grievance, now: datetime, delay_model) -> float:
    """KM P(unresolved at SLA | still unresolved now); 0 without a model or category."""
    cat = domain.rule(g.category_id, g.taluka)
    if delay_model is None or cat is None:
        return 0.0
    days_open = max(0.0, (now - _aware(g.submitted_at)).total_seconds() / 86400)
    return float(delay_model.breach_probability(cat.category_id, days_open, cat.sla_days))


def chase_unassigned(session: Session, domain: DomainConfig, notifier, now: datetime, deps) -> int:
    """Its deadline runs while no department has a case, and nobody is there to be reminded: tell the supervisor.
    Its own two markers, so that the department that gets the case later still has the full round of reminders."""
    told = 0

    def chase(g: Grievance) -> None:
        nonlocal told
        on = track_of(session, g)
        due = {c.kind: c.at for c in checkpoints(on.start, on.due, g.p_miss)}
        late = now >= due["escalate"]
        kind = "unassigned_late" if late else "unassigned"
        if now < due["remind"] or _fired(session, g, on.prefix + kind):
            return
        for k in ("unassigned", "unassigned_late") if late else (kind,):
            if not _fired(session, g, on.prefix + k):
                _mark(session, g, on.prefix + k, now)
        to = f"officer:{domain.accounts.supervisor_id}"
        left = (_aware(on.due) - now).total_seconds() / 3600
        when = f"{on.text}due in {left:.0f} h" if left >= 0 else f"{on.text}overdue by {-left:.0f} h"
        msg = f"{g.id} has no department and is {when}. Choose one under Unidentified complaints"
        session.add(Alert(kind="unassigned", grievance_id=g.id, checkpoint=kind, tier="Critical" if late else tier_of(g), message=msg, created_at=now))
        notifier.send(OutgoingMessage(channel="sms" if late else "email", recipient_ref=to, template="unassigned", body=msg, grievance_id=g.id, tier=tier_of(g)))
        log_ai(deps, tool="watchdog", record_id=g.id, decision="UNASSIGNED_ALERT", confidence=1.0, summary=msg, policy_rule="RULE-8")
        told += 1

    for g in session.exec(select(Grievance).where(Grievance.officer_id.is_(None), Grievance.status.in_(NO_OWNER)).order_by(Grievance.id)).all():
        _alone(session, chase, g)
    return told


def chase_unaccepted(session: Session, domain: DomainConfig, notifier, now: datetime, deps) -> int:
    """A department that neither accepted nor transferred a case: reminded once after accept_hours, and after the same
    time again the supervisor is told. The case itself stays where it is. A case the supervisor has to decide about waits."""
    from app.core import handover

    told, hours = 0, domain.assignment.accept_hours

    def chase(g: Grievance) -> None:
        nonlocal told
        since = _aware(g.assigned_at)
        late = now >= since + timedelta(hours=2 * hours)
        key = f"accept:{int(since.timestamp())}"
        kind = f"{key}:supervisor" if late else key
        if now < since + timedelta(hours=hours) or _fired(session, g, kind) or handover.pending(session, g.id):
            return
        for k in (key, kind) if late else (kind,):
            if not _fired(session, g, k):
                _mark(session, g, k, now)
        name = domain.departments[g.department_id].department_name
        waited = f"{(now - since).total_seconds() / 3600:.0f} h"
        msg = f"{name} has not accepted or transferred {g.id} for {waited}" if late else f"{g.id} waits for you since {waited}: accept it, or transfer it to the department it belongs to"
        to = domain.accounts.supervisor_id if late else g.officer_id
        session.add(Alert(kind="not_accepted", grievance_id=g.id, checkpoint="supervisor" if late else "department", tier=tier_of(g), message=msg, created_at=now))
        notifier.send(OutgoingMessage(channel="email", recipient_ref=f"officer:{to}", template="not_accepted", body=msg + ".", grievance_id=g.id, tier=tier_of(g)))
        log_ai(deps, tool="watchdog", record_id=g.id, decision="ACCEPT_OVERDUE" if late else "ACCEPT_REMINDER", confidence=1.0, summary=f"{waited} without an answer; {to} told", policy_rule=None)
        told += 1

    for g in session.exec(select(Grievance).where(Grievance.officer_id.is_not(None), Grievance.status == GrievanceStatus.ASSIGNED, Grievance.accepted_at.is_(None),
                                                  Grievance.assigned_at.is_not(None)).order_by(Grievance.id)).all():
        _alone(session, chase, g)
    return told


def _alone(session: Session, work, g: Grievance) -> None:
    """Another server may be watching the same case at this moment. The database lets only one of them record a
    checkpoint; the other drops what it was about to do for this case and goes on with the next."""
    gid = g.id
    try:
        work(g)
    except IntegrityError:
        session.rollback()
        log.info("%s is being watched by another server at this moment", gid)


def run_tick(session: Session, domain: DomainConfig, clock, notifier, delay_model=None) -> TickReport:
    from app.core import escalation

    now = _aware(clock.now())
    deps = SimpleNamespace(session=session, now=lambda: now)
    report = TickReport()
    load = open_load(session)
    cfg = domain.watchdog
    rows = session.exec(select(Grievance).where(Grievance.status.in_(OPEN), Grievance.officer_id.is_not(None))
                        .order_by(Grievance.id)).all()
    def watch(g: Grievance) -> None:
        report.checked += 1
        st = _state(session, g)
        p = g.p_miss
        if p is None and delay_model is not None and g.category_id in domain.categories:
            cat = domain.rule(g.category_id, g.taluka)
            days_open = max(0.0, (now - _aware(g.submitted_at)).total_seconds() / 86400)
            p = delay_model.breach_probability(cat.category_id, days_open, cat.sla_days)
        on = track_of(session, g)
        due = {c.kind: c.at for c in checkpoints(on.start, on.due, p)}
        remind, workload = on.prefix + "remind", on.prefix + "workload"
        paused = _paused(session, g, now, cfg.progress_pause_hours)

        if now >= due["remind"]:
            if not _fired(session, g, remind):
                if paused:
                    report.paused += 1
                elif _remind(session, domain, notifier, g, now, st, first=True):
                    _mark(session, g, remind, now)
                    report.reminders += 1
                    log_ai(deps, tool="watchdog", record_id=g.id, decision="REMIND", confidence=1.0,
                           summary=f"{int(BASE_FRACTIONS[0][1] * 100)}% SLA checkpoint (risk-shifted, p_miss "
                                   f"{(p or 0):.2f}): {tier_of(g)} reminder to {g.officer_id}", policy_rule=None)
            elif not paused and _remind(session, domain, notifier, g, now, st, first=False):
                report.reminders += 1
                log_ai(deps, tool="watchdog", record_id=g.id, decision="REMIND", confidence=1.0,
                       summary=f"{tier_of(g)} cadence reminder #{st.reminders_sent} to {g.officer_id}",
                       policy_rule=None)

        if now >= due["workload"] and not _fired(session, g, workload):
            _mark(session, g, workload, now)
            p = max(p or 0.0, _current_breach(domain, g, now, delay_model))  # risk grows while the case stays open
            dep = domain.officers.get(g.officer_id)
            ratio = load.get(g.officer_id, 0) / dep.max_load if dep and dep.max_load else 0.0
            if ratio >= cfg.workload_ratio or (p or 0) >= cfg.p_miss_reassign:
                name = domain.departments[g.department_id].department_name if g.department_id in domain.departments else g.officer_id
                text = f"{name} is at {ratio:.0%} of its capacity, breach risk {(p or 0):.2f}: look at {g.id} (recommendation)"
                session.add(Alert(kind="workload", grievance_id=g.id, checkpoint="workload", tier=tier_of(g), message=text, created_at=now))
                report.workload_warnings += 1
                log_ai(deps, tool="watchdog", record_id=g.id, decision="WORKLOAD_WARNING", confidence=1.0,
                       summary=f"75% checkpoint: load {ratio:.0%}, p_miss {(p or 0):.2f}; the supervisor was told, the case was not moved", policy_rule="RULE-8")

        # The original deadline still counts for a reopened case. When both are due at once, one message says so.
        first = next(c.at for c in checkpoints(g.submitted_at, g.due_at, p) if c.kind == "escalate")
        reached = [k for k in dict.fromkeys(("escalate", on.prefix + "escalate")) if now >= (first if k == "escalate" else due["escalate"])
                   and not _fired(session, g, k)]
        if reached:
            for k in reached:
                _mark(session, g, k, now)
            level, role, recipient = escalation_target(domain, g)
            status = _when("due", g.due_at, now) if not on.prefix else \
                f"{_when('rework due', on.due, now)}, {_when('original deadline', g.due_at, now)}"
            top = _top(domain, level)
            msg = (f"{g.id} of {g.department_id} is with the supervisor already, the highest level" if top else
                   f"escalated {g.id} to level {level} {role} ({recipient.split(':', 1)[1]}); {g.department_id} keeps the work")
            msg += f"; {status}; reminders sent: {st.reminders_sent}"
            session.add(Alert(kind="escalation", grievance_id=g.id, checkpoint="escalate", tier=tier_of(g),
                              message=msg, created_at=now))
            if not top:
                notifier.send(OutgoingMessage(channel="sms" if tier_of(g) == "Critical" else "email",
                                              recipient_ref=recipient, template="escalation", body=msg,
                                              grievance_id=g.id, tier=tier_of(g)))
            report.escalations += 1
            log_ai(deps, tool="watchdog", record_id=g.id, decision="ESCALATE", confidence=1.0, summary=msg,
                   policy_rule="RULE-1" if g.sensitive else None)
            if not top and not escalation.missed(session, g, now):  # else it is handed up in this same pass, and that is what they are told
                announce(session, domain, g, "escalated", now=now)

    for g in rows:
        _alone(session, watch, g)
    for t in tasks.overdue(session, domain, now):
        _alone(session, lambda _, t=t: tasks.announce_overdue(session, domain, t, now), session.get(Grievance, t.grievance_id))
    report.unassigned = chase_unassigned(session, domain, notifier, now, deps)
    report.not_accepted = chase_unaccepted(session, domain, notifier, now, deps)
    from app.core import verification as ver

    ver.tick_verifications(session, domain, now, deps)
    session.commit()
    assessments.tick(session, domain, _aware(now))
    same_problem.tick(session, domain, _aware(now))
    done = escalation.tick(session, domain, now)
    report.handed_up, report.interventions, report.priorities = done["handed_up"], done["interventions"], done["priorities"]
    return report
