"""Handing a case up (Extension 07): Duty Officer -> Department Supervisor -> Senior Officer -> a person has to step in.

Triggers are a citizen's dispute, the original deadline, the deadline of a rework, and the deadline each level gets when a
case reaches it. Every trigger has a key and is processed once (EscalationEvent; the database refuses the key a second
time). It moves the case exactly one level up, or is only written down when the case is already higher up.

This is a rule of the policy, carried out by deterministic code; no model takes part, and it only goes to an officer of the
same department who covers the place and the kind of work (RULE-8, RULE-ESCALATE in app/core/policy/engine.py). The
original deadline and the submission date never move."""
import json
import logging
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, func, or_, select

from app.agents.logging import log_ai
from app.core import priority, rework, tasks
from app.core.dates import aware, ist
from app.core.lifecycle import assignment_problem, covered
from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
from app.db.models import Alert, CaseStanding, EscalationEvent, FirstResponse, Grievance, GrievanceStatus, PriorityEntry, StatusEvent, WorkOrder
from app.domain.models import DomainConfig, Officer
from app.ledger import chain
from app.notify.channels import Notifier, OutgoingMessage
from app.notify.updates import announce

log = logging.getLogger("nyaya.escalation")
SYSTEM = "escalation-policy"
OPEN = (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED)
WATCHED = (*OPEN, GrievanceStatus.HUMAN_REVIEW)
WHY = {
    "original_sla": "the original deadline was missed",
    "rework_sla": "the deadline of the rework was missed",
    "supervisor_sla": "the supervisor's deadline was missed",
    "senior_sla": "the senior officer's deadline was missed",
    "first_response": "no person had answered in time",
}


def role_of(domain: DomainConfig, level: int) -> str:
    return next((e.role for e in domain.escalation_chain if e.level == level), f"level {level}")


def hours_for(domain: DomainConfig, g: Grievance, level: int) -> int:
    """The policy's escalation_hours for the category, else the domain's."""
    cat, cfg = domain.rule(g.category_id, g.taluka), domain.escalation
    named = cat.escalation_hours if cat else None
    return (named or (cfg.supervisor_hours, cfg.senior_hours))[0 if level <= 2 else 1]


def officer_at(domain: DomainConfig, g: Grievance, level: int, load: dict[str, int], department_id: str | None = None) -> Officer | None:
    """The officer of exactly this level in the case's department who covers the place and the kind of work."""
    cat = domain.rule(g.category_id, g.taluka)
    if cat is None:
        return None
    cat = cat.model_copy(update={"responsible_department_id": department_id or g.department_id})
    where = g.taluka if covered(domain, cat, g.taluka) else None  # a place nobody covers must not leave the case with nobody
    fit = [o for o in domain.officers.values() if o.level == level and assignment_problem(o, cat, where) is None]
    return min(fit, key=lambda o: (load.get(o.officer_id, 0) / max(1, o.max_load), o.officer_id), default=None)


def standing_level(session: Session, domain: DomainConfig, g: Grievance) -> int:
    st = session.get(CaseStanding, g.id)
    if st:
        return st.level
    o = domain.officers.get(g.officer_id or "")
    return o.level if o else 1


def _known(session: Session, gid: str, key: str) -> bool:
    return session.exec(select(EscalationEvent.id).where(EscalationEvent.grievance_id == gid, EscalationEvent.key == key)).first() is not None


def _when(t: datetime) -> str:
    return f"{ist(t):%d %b %Y %H:%M}"


def handle(session: Session, domain: DomainConfig, g: Grievance, key: str, trigger: str, reason: str, now: datetime, record, *,
           missed: datetime | None = None) -> EscalationEvent | None:
    """Process one trigger, in the caller's transaction (chain.in_one). None when it was processed before."""
    if _known(session, g.id, key):
        return None
    from app.jobs.watchdog import open_load

    cat, st, level = domain.rule(g.category_id, g.taluka), session.get(CaseStanding, g.id), standing_level(session, domain, g)
    e = EscalationEvent(grievance_id=g.id, key=key, trigger=trigger, outcome="recorded", from_level=level, to_level=level, from_officer_id=g.officer_id,
                        to_officer_id=g.officer_id, department_id=g.department_id, reason=reason, missed_due_at=missed, old_due_at=st.due_at if st else None,
                        new_due_at=st.due_at if st else None, policy_version=domain.policy_version, at=now)
    noted = (st is not None and trigger in ("original_sla", "rework_sla", "first_response")) or (st is not None and st.human_at is not None) or cat is None
    target = None if noted else officer_at(domain, g, level + 1, open_load(session))
    if target is not None:
        action = ProposedAction(kind=ActionKind.ESCALATE, actor="AI_SYSTEM", grievance_id=g.id, confidence=1.0, target_id=target.officer_id)
        verdict = evaluate(action, PolicyContext(category=cat, status=g.status, escalation_step=target.level - level, escalation_same_department=target.department_id == g.department_id))
        if not verdict.allowed:
            target = None
    if noted:
        session.add(e)
        session.flush()
        session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="AI_SYSTEM", note=f"{_cap(reason)}; the case was already handed up", at=now))
        _ledger(session, g, now, record, "DEADLINE_MISSED_NOTED" if priority.is_violation(e) else "TRIGGER_NOTED", reason)
    elif target is not None:
        _move(session, domain, g, st, e, target, now, record)
    else:
        _ask_a_person(session, domain, g, st, e, now, record)
    priority.recalculate(session, domain, g, now, trigger, reason, record)
    return e


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _ledger(session, g, now, record, decision: str, summary: str) -> None:
    log_ai(SimpleNamespace(session=session, now=lambda: now, record=record), tool="escalation", record_id=g.id, decision=decision, confidence=1.0,
           summary=summary, policy_rule="RULE-ESCALATE")


def _move(session: Session, domain: DomainConfig, g: Grievance, st: CaseStanding | None, e: EscalationEvent, target: Officer, now: datetime, record) -> None:
    from app.jobs.watchdog import reset_for_new_officer

    hours = hours_for(domain, g, target.level)
    due = now + timedelta(hours=hours)
    e.outcome, e.to_level, e.to_officer_id, e.new_due_at, e.hours = "moved", target.level, target.officer_id, due, hours
    session.add(e)
    session.flush()  # the key first: a second server stops here
    if g.officer_id != target.officer_id:
        reset_for_new_officer(session, g)
        g.officer_id = target.officer_id
        tasks.case_moved(session, g, SYSTEM, now, actor="AI_SYSTEM")
    g.escalation_level = target.level
    st = st or CaseStanding(grievance_id=g.id, level=target.level)
    st.level, st.owner_id, st.due_at, st.event_id = target.level, target.officer_id, due, e.id
    role = role_of(domain, target.level)
    note = f"{_cap(e.reason)}: handed up from {e.from_officer_id or 'nobody'} to {target.officer_id}, level {target.level} ({role}), to act by {_when(due)}"
    session.add_all([g, st, StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="AI_SYSTEM", note=note, at=now),
                     WorkOrder(grievance_id=g.id, officer_id=target.officer_id, created_by=SYSTEM, created_at=now, dedup_key=f"escalation:{g.id}:{e.key}",
                               instructions=f"Handed up to you: {e.reason}. Act by {_when(due)}. {rework.days_text(g)}"),
                     Alert(kind="handed_up", grievance_id=g.id, checkpoint=e.trigger, tier="Critical" if target.level > 2 else "High", created_at=now,
                           message=f"{g.id} was handed up to {target.officer_id} ({role}): {e.reason}")])
    Notifier.mock(session).send(OutgoingMessage(
        channel="email", recipient_ref=f"officer:{target.officer_id}", template="escalation_assigned", grievance_id=g.id, tier=(g.priority or "LOW").title(),
        body=f"Grievance {g.id} was handed up to you as {role}: {e.reason}. Act by {_when(due)}. {rework.days_text(g)}"))
    announce(session, domain, g, "reopened_higher" if e.trigger == "dispute" else "handed_up", now=now, record=record)
    _ledger(session, g, now, record, "OWNER_ESCALATED", f"{e.reason}: level {e.from_level} to {target.level}, {e.from_officer_id or 'nobody'} to {target.officer_id}, {hours} h")


def _ask_a_person(session: Session, domain: DomainConfig, g: Grievance, st: CaseStanding | None, e: EscalationEvent, now: datetime, record) -> None:
    """Nobody suitable is above: the case stays where it is, and the authority is told that a person has to decide."""
    e.outcome, e.new_due_at = "human_intervention", None
    session.add(e)
    session.flush()
    st = st or CaseStanding(grievance_id=g.id, level=e.from_level, owner_id=g.officer_id)
    st.due_at, st.human_at, st.event_id = None, now, e.id
    g.escalation_level = st.level
    who = domain.escalation.authority
    text = f"Human intervention required for {g.id}: {e.reason}, and nobody is above {g.officer_id or 'the department'} ({role_of(domain, st.level)})"
    session.add_all([g, st, StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="AI_SYSTEM", at=now,
                                        note=f"{_cap(e.reason)} at the highest level: human intervention required, {who} was told"),
                     Alert(kind="human_intervention", grievance_id=g.id, checkpoint=e.trigger, tier="Critical", message=text, created_at=now)])
    Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"role:{who}", template="human_intervention", body=text + ".", grievance_id=g.id, tier="Critical"))
    announce(session, domain, g, "human_intervention", now=now, record=record)
    _ledger(session, g, now, record, "HUMAN_INTERVENTION_REQUIRED", f"{e.reason}; no level above {st.level}; {who} told")


def reopened(session: Session, domain: DomainConfig, g: Grievance, round_no: int, disputed: bool, reason: str, now: datetime, record) -> bool:
    """The case was reopened, in the same transaction. A citizen's dispute hands it one level up. When a senior officer
    sent the repair back it stays with its officer, and a level that waited for the answer gets its hours again.
    True when the case has a new owner."""
    was = g.officer_id
    if disputed:
        said = "" if g.sensitive or g.identity_hiding else f": {reason[:200]}"
        handle(session, domain, g, f"dispute:{round_no}", "dispute", f"the citizen rejected the repair{said}", now, record)
        return g.officer_id != was
    st = session.get(CaseStanding, g.id)
    if st and not st.human_at:
        hours = hours_for(domain, g, st.level)
        due = max(aware(st.due_at), now + timedelta(hours=hours)) if st.due_at else now + timedelta(hours=hours)
        e = EscalationEvent(grievance_id=g.id, key=f"rejected:{round_no}", trigger="rejected", outcome="recorded", from_level=st.level, to_level=st.level,
                            from_officer_id=g.officer_id, to_officer_id=g.officer_id, department_id=g.department_id, reason="the repair was sent back by a senior officer",
                            old_due_at=st.due_at, new_due_at=due, hours=hours, policy_version=domain.policy_version, at=now)
        session.add(e)
        session.flush()
        st.due_at, st.event_id = due, e.id
        session.add(st)
    priority.recalculate(session, domain, g, now, "reopened", "the repair was not accepted", record)
    return False


def moved_by_policy(session: Session, g: Grievance) -> None:
    """A policy update gave the case to another department: the same level there answers for it now."""
    st = session.get(CaseStanding, g.id)
    if st:
        st.owner_id = g.officer_id
        session.add(st)


def missed(session: Session, g: Grievance, now: datetime) -> list[tuple[str, str, datetime]]:
    """Deadlines that are over and were not dealt with: (key, trigger, deadline). The level's own first."""
    out, st = [], session.get(CaseStanding, g.id)
    if st and st.due_at and now > aware(st.due_at):
        out.append((f"level{st.level}:{st.event_id}", "supervisor_sla" if st.level <= 2 else "senior_sla", aware(st.due_at)))
    if g.status in OPEN:
        r = rework.current(session, g)
        if r and now > aware(r.due_at):
            out.append((f"rework:{r.round}", "rework_sla", aware(r.due_at)))
        if now > aware(g.due_at):
            out.append(("original", "original_sla", aware(g.due_at)))
    return [x for x in out if not _known(session, g.id, x[0])]


def tick(session: Session, domain: DomainConfig, now: datetime) -> dict[str, int]:
    """One pass: missed deadlines first, each case in a transaction of its own, then the scores that have changed. Any
    number of servers may do this at once, and a server that stops in between loses nothing."""
    now, stats = aware(now), {"handed_up": 0, "interventions": 0, "priorities": 0}
    late = or_(Grievance.due_at < now, Grievance.rework_due_at < now, CaseStanding.due_at < now)
    rows = session.exec(select(Grievance).join(CaseStanding, CaseStanding.grievance_id == Grievance.id, isouter=True).where(
        Grievance.domain == domain.name, Grievance.status.in_(WATCHED), Grievance.category_id.is_not(None), late).order_by(Grievance.id)).all()
    ids = [g.id for g in rows if missed(session, g, now)]
    session.commit()

    def one(gid: str, record) -> list[str]:
        g = session.get(Grievance, gid, with_for_update=True)
        if g is None or g.status not in WATCHED:
            return []
        done = [handle(session, domain, g, key, trigger, WHY[trigger], now, record, missed=missed) for key, trigger, missed in missed(session, g, now)]
        return [e.outcome for e in done if e]

    for gid in ids:
        for outcome in _quietly(session, gid, lambda record, gid=gid: one(gid, record)) or ():
            stats["handed_up"] += outcome == "moved"
            stats["interventions"] += outcome == "human_intervention"

    unanswered = session.exec(select(FirstResponse.grievance_id).join(Grievance, Grievance.id == FirstResponse.grievance_id).where(
        Grievance.domain == domain.name, Grievance.status.not_in(priority.DONE), FirstResponse.responded_at.is_(None), FirstResponse.missed_at.is_(None),
        FirstResponse.due_at < now).order_by(FirstResponse.grievance_id)).all()
    session.commit()
    for gid in unanswered:
        stats["handed_up"] += _quietly(session, gid, lambda record, gid=gid: _no_answer(session, domain, gid, now, record)) == "moved"

    open_now = session.exec(select(Grievance).where(Grievance.domain == domain.name, Grievance.category_id.is_not(None),
                                                    Grievance.status.not_in(priority.DONE)).order_by(Grievance.id)).all()
    changed = priority.stale(session, domain, list(open_now), now)
    session.commit()

    def score(gid: str, record) -> bool:
        g = session.get(Grievance, gid)
        if g.status in priority.DONE or not priority.stale(session, domain, [g], now):
            return False
        first = g.adaptive_score is None
        priority.recalculate(session, domain, g, now, "first" if first else "review", "first calculation" if first else "the records behind the score changed", record)
        return True

    for gid in changed:
        stats["priorities"] += bool(_quietly(session, gid, lambda record, gid=gid: score(gid, record)))
    return stats


def _no_answer(session: Session, domain: DomainConfig, gid: str, now: datetime, record) -> str | None:
    """Nobody answered in time (app/core/first_response.py). A case with an owner goes one level up like after any missed
    deadline; one that still waits for an owner is brought to the supervisor who has to give it one. Once for each case."""
    row, g = session.get(FirstResponse, gid, populate_existing=True), session.get(Grievance, gid, with_for_update=True)
    if row is None or g is None or row.responded_at or row.missed_at or g.status in priority.DONE:
        return None
    row.missed_at = now
    session.add(row)
    why = f"{WHY['first_response']} ({domain.escalation.first_response_hours} hours)"
    if g.officer_id and g.category_id and g.status in OPEN:
        e = handle(session, domain, g, "first_response", "first_response", why, now, record, missed=aware(row.due_at))
        return e and e.outcome
    if _known(session, gid, "first_response"):
        return None
    dep, level = g.department_id or domain.coordination_department_id, standing_level(session, domain, g)
    boss = next((o for o in sorted(domain.officers.values(), key=lambda o: (o.level, o.officer_id)) if o.department_id == dep and o.level >= 2), None)
    to = f"officer:{boss.officer_id}" if boss else f"department:{dep}:supervisor"
    text = f"{gid} still waits for an officer: {why}. {boss.officer_id if boss else 'The department supervisor'}: decide it in Review"
    session.add(EscalationEvent(grievance_id=gid, key="first_response", trigger="first_response", outcome="recorded", from_level=level, to_level=level, department_id=dep,
                                reason=why, missed_due_at=aware(row.due_at), policy_version=domain.policy_version, at=now))
    session.flush()  # the key first: a second server stops here
    session.add_all([StatusEvent(grievance_id=gid, from_status=g.status, to_status=g.status, actor="AI_SYSTEM", note=f"{_cap(why)}: the supervisor was told", at=now),
                     Alert(kind="first_response", grievance_id=gid, checkpoint="first_response", tier="High", message=text, created_at=now)])
    Notifier.mock(session).send(OutgoingMessage(channel="sms", recipient_ref=to, template="first_response", body=text, grievance_id=gid, tier="High"))
    _ledger(session, g, now, record, "FIRST_RESPONSE_MISSED", f"{why}; {to.split(':', 1)[1]} told")
    return "recorded"


def _quietly(session: Session, gid: str, work):
    try:
        return chain.in_one(session, work)
    except IntegrityError:  # another server was first: its result stands
        log.info("%s was handled by another server at this moment", gid)
        return None


# ---------------------------------------------------------------- what people see

def events_of(session: Session, gid: str) -> list[EscalationEvent]:
    return list(session.exec(select(EscalationEvent).where(EscalationEvent.grievance_id == gid).order_by(EscalationEvent.id)))


STAGES = {1: "officer", 2: "supervisor", 3: "senior"}


def stage(session: Session, g: Grievance) -> dict:
    """For the citizen: how far up the case is, in words of the page; no scores, officers' figures or reasons."""
    st, events, rounds = session.get(CaseStanding, g.id), events_of(session, g.id), rework.rounds(session, g.id)
    times = [{"at": r.opened_at, "what": "reopened"} for r in rounds]
    times += [{"at": e.at, "what": "authority" if e.outcome == "human_intervention" else STAGES.get(e.to_level, "senior")} for e in events
              if e.outcome in ("moved", "human_intervention")]
    done = g.status in priority.DONE
    return {"level": "authority" if st and st.human_at else STAGES.get(st.level, "senior") if st else "officer",
            "reopened": len(rounds), "escalated": sum(e.outcome == "moved" for e in events),
            "expected_by": None if done or (st and st.human_at) else st.due_at if st and st.due_at else g.rework_due_at or g.due_at,
            "times": sorted(times, key=lambda t: aware(t["at"]))}


def _name(domain: DomainConfig, oid: str | None) -> str | None:
    o = domain.officers.get(oid or "")
    return o.name if o else oid


def response_hours(session: Session, officer_id: str) -> float | None:
    """From a work order to the officer's first entry in that case, on average. None without a finished example."""
    rows = session.exec(select(WorkOrder.created_at, func.min(StatusEvent.at)).join(
        StatusEvent, (StatusEvent.grievance_id == WorkOrder.grievance_id) & (StatusEvent.user_id == WorkOrder.officer_id) & (StatusEvent.at >= WorkOrder.created_at)
    ).where(WorkOrder.officer_id == officer_id).group_by(WorkOrder.id, WorkOrder.created_at)).all()
    took = [(aware(b) - aware(a)).total_seconds() / 3600 for a, b in rows]
    return round(sum(took) / len(took), 1) if took else None


def score_view(e: PriorityEntry | None) -> dict | None:
    return e and {"score": e.score, "previous_score": e.previous_score, "level": e.level, "priority": e.priority, "components": json.loads(e.components_json),
                  "weights": json.loads(e.weights_json), "points": e.points, "trigger": e.trigger, "reason": e.reason, "actor": e.actor, "user_id": e.user_id,
                  "policy_version": e.policy_version, "at": e.at, "label": "recommendation"}


def detail(session: Session, domain: DomainConfig, g: Grievance, now: datetime) -> dict:
    """Everything about one case for its officers. Says nothing about how far an officer is trusted: that is another matter."""
    st, events = session.get(CaseStanding, g.id), events_of(session, g.id)
    owners, level = [], standing_level(session, domain, g)
    for e in (e for e in events if e.outcome == "moved"):
        if not owners:
            owners.append({"officer_id": e.from_officer_id, "level": e.from_level, "since": None})
        owners[-1]["until"] = e.at
        owners.append({"officer_id": e.to_officer_id, "level": e.to_level, "since": e.at, "until": None})
    if not owners or owners[-1]["officer_id"] != g.officer_id:  # assigned by a person since
        o = domain.officers.get(g.officer_id or "")
        owners.append({"officer_id": g.officer_id, "level": o.level if o else level, "since": None, "until": None})
    deadlines = [{"kind": "original", "level": 1, "from": g.submitted_at, "due_at": g.due_at, "reason": "submitted"}]
    deadlines += [{"kind": "rework", "level": None, "from": r.opened_at, "due_at": r.due_at, "reason": f"reopened ({r.round})"} for r in rework.rounds(session, g.id)]
    deadlines += [{"kind": "escalation", "level": e.to_level, "from": e.at, "due_at": e.new_due_at, "reason": e.reason} for e in events
                  if e.new_due_at and (e.outcome == "moved" or e.trigger == "rejected")]
    scores = session.exec(select(PriorityEntry).where(PriorityEntry.grievance_id == g.id).order_by(PriorityEntry.seq)).all()
    theirs = session.exec(select(Grievance).where(Grievance.officer_id == g.officer_id, Grievance.status.in_(OPEN))).all() if g.officer_id else []
    return {
        "grievance_id": g.id, "level": level, "level_name": role_of(domain, level), "officer_id": g.officer_id, "officer_name": _name(domain, g.officer_id),
        "accountable_id": st.owner_id if st else g.officer_id, "due_at": st.due_at if st else None, "authority": domain.escalation.authority,
        "human_intervention": {"since": st.human_at} if st and st.human_at else None,
        "owners": [{**o, "name": _name(domain, o["officer_id"]), "level_name": role_of(domain, o["level"])} for o in owners],
        "violations": sum(map(priority.is_violation, events)), "escalations": sum(e.outcome == "moved" for e in events),
        "disputes": sum(e.trigger == "dispute" for e in events), "deadlines": sorted(deadlines, key=lambda d: aware(d["from"])),
        "owner_figures": {"average_response_hours": response_hours(session, g.officer_id) if g.officer_id else None,
                          "overdue_cases": sum(aware(x.rework_due_at or x.due_at) < now for x in theirs), "open_cases": len(theirs)},
        "events": [{"trigger": e.trigger, "outcome": e.outcome, "from_level": e.from_level, "to_level": e.to_level, "from_officer_id": e.from_officer_id,
                    "to_officer_id": e.to_officer_id, "reason": e.reason, "missed_due_at": e.missed_due_at, "old_due_at": e.old_due_at, "new_due_at": e.new_due_at,
                    "hours": e.hours, "policy_version": e.policy_version, "at": e.at} for e in events],
        "priority": score_view(scores[-1]) if scores else None, "priority_history": [score_view(e) for e in scores],
    }
