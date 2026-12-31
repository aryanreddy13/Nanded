"""The adaptive priority of an open case (Extension 07).

score = sum of weight x part, every part from 0 to 100, weights and scales from the domain's configuration. The figures at
intake (app/core/routing.py) are used again here, not worked out a second way. Every calculation is one PriorityEntry with
its parts, weights and reason. The score never falls by itself: not when work is finished, not when there is a new
deadline. Only a supervisor takes points off, with the evidence for it. The case's level is the highest of the category's
own, the one it already had and the one of the score. A recommendation for the order of work (RULE-7)."""
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlmodel import Session, func, select

from app.agents.logging import log_ai
from app.core import rework
from app.core.dates import aware
from app.core.models.duplicates import distinct_citizens
from app.core.routing import _ORDER, RouteInput, priority_signals
from app.db.models import (CaseStanding, CitizenAnswer, CitizenUpdate, ClosureReport, DepartmentTask, EscalationEvent, Grievance, GrievanceStatus, PriorityEntry, TaskStatus)
from app.domain.models import AdaptivePriorityConfig, DomainConfig
from app.ledger.records import HumanRecord

NAMES = [p.value for p in _ORDER]  # LOW .. CRITICAL
DONE = (GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED)  # no deadline of ours runs here
HOTSPOT = {"recurring": 100.0, "emerging": 50.0}


@dataclass
class Assessment:
    score: float
    components: dict[str, float]


def level_of(cfg: AdaptivePriorityConfig, score: float) -> str:
    return NAMES[sum(score >= limit for limit in cfg.levels)]


def highest(*levels: str | None) -> str:
    return max((x for x in levels if x in NAMES), key=NAMES.index, default=NAMES[0])


def _step(points: tuple[float, ...], n: int) -> float:
    return 0.0 if n < 1 else float(points[min(n, len(points)) - 1])


def sla_points(cfg: AdaptivePriorityConfig, violations: int, overdue_hours: float, window_hours: float) -> float:
    """Every further missed deadline counts more than the one before; time overdue comes on top."""
    late = min(1.0, max(0.0, overdue_hours) / max(1.0, window_hours))
    return min(100.0, _step(cfg.violation_points, violations) + cfg.overdue_points * late)


def is_violation(e: EscalationEvent) -> bool:
    return e.trigger.endswith("_sla")


def _place(g: Grievance) -> tuple:
    return g.category_id, g.taluka, g.locality or g.taluka


@dataclass
class Facts:
    """What the scores of some cases rest on, read once for all of them."""
    session: Session
    domain: DomainConfig
    events: dict[str, list[EscalationEvent]] = field(default_factory=lambda: defaultdict(list))
    disputes: dict[str, int] = field(default_factory=dict)
    tasks: dict[str, list[DepartmentTask]] = field(default_factory=lambda: defaultdict(list))
    standing: dict[str, CaseStanding] = field(default_factory=dict)
    rework: dict = field(default_factory=dict)
    near: dict[tuple, list[Grievance]] = field(default_factory=lambda: defaultdict(list))
    repairs: dict[str, list[datetime]] = field(default_factory=lambda: defaultdict(list))
    places: dict[tuple, tuple] = field(default_factory=dict)


def facts(session: Session, domain: DomainConfig, cases: list[Grievance], now: datetime) -> Facts:
    ids, f = [g.id for g in cases], Facts(session, domain)
    with session.no_autoflush:
        for e in session.exec(select(EscalationEvent).where(EscalationEvent.grievance_id.in_(ids)).order_by(EscalationEvent.id)):
            f.events[e.grievance_id].append(e)
        f.disputes = dict(session.exec(select(CitizenAnswer.grievance_id, func.count()).where(
            CitizenAnswer.grievance_id.in_(ids), CitizenAnswer.answer == "REJECTED").group_by(CitizenAnswer.grievance_id)).all())
        for t in session.exec(select(DepartmentTask).where(DepartmentTask.grievance_id.in_(ids), DepartmentTask.mandatory.is_(True), DepartmentTask.kind.is_(None))):
            f.tasks[t.grievance_id].append(t)
        f.standing = {s.grievance_id: s for s in session.exec(select(CaseStanding).where(CaseStanding.grievance_id.in_(ids)))}
        f.rework = rework.latest(session, [g.id for g in cases if g.rework_due_at])
        open_to_all = [g for g in cases if g.category_id and not g.sensitive and not g.identity_hiding]
        if open_to_all:
            since = now - timedelta(days=domain.hotspots.recurrence_window_days)
            for g in session.exec(select(Grievance).where(
                    Grievance.domain == domain.name, Grievance.sensitive.is_(False), Grievance.identity_hiding.is_(False), Grievance.submitted_at >= since,
                    Grievance.category_id.in_({g.category_id for g in open_to_all}), Grievance.taluka.in_({g.taluka for g in open_to_all}))):
                f.near[_place(g)].append(g)
            wanted = [g.id for k in {_place(g) for g in open_to_all} for g in f.near.get(k, ())]
            for gid, at in session.exec(select(ClosureReport.grievance_id, ClosureReport.created_at).where(ClosureReport.grievance_id.in_(wanted))):
                f.repairs[gid].append(aware(at))
    return f


def _recurring(f: Facts, g: Grievance) -> tuple[int, str]:
    """(separate earlier incidents of this problem in this place, what the hotspot analysis calls the place). Several
    reports of one incident count once. Nothing about confidential cases."""
    from app.core.hotspots_ext06 import classify, cluster_incidents

    key = _place(g)
    if g.sensitive or g.identity_hiding or not f.near.get(key):
        return 0, "new"
    if key not in f.places:
        clusters = cluster_incidents(f.near[key], f.domain.hotspots)
        f.places[key] = clusters, classify(clusters, [r for x in f.near[key] for r in f.repairs[x.id]], f.domain.hotspots)
    clusters, name = f.places[key]
    start = [min(aware(x.submitted_at) for x in cl) for cl in clusters]
    mine = next((s for s, cl in zip(start, clusters) if any(x.id == g.id for x in cl)), aware(g.submitted_at))
    return sum(s < mine for s in start), name


def new_facts(session: Session, g: Grievance) -> tuple[str, float]:
    """(urgency, near a school or hospital) with what the citizens added later. What they say counts, not how often."""
    with session.no_autoflush:
        said = set(session.exec(select(CitizenUpdate.reason).where(CitizenUpdate.grievance_id == g.id, CitizenUpdate.urgent.is_(True), CitizenUpdate.moved_to.is_(None))))
    return "high" if said & {"worse", "danger"} and g.urgency != "critical" else g.urgency, float("near_site" in said)


def assess(session: Session, domain: DomainConfig, g: Grievance, now: datetime, f: Facts | None = None) -> Assessment:
    """The score as the records stand now. Changes nothing."""
    cfg, now, f = domain.adaptive_priority, aware(now), f or facts(session, domain, [g], now)
    cat, events, st = domain.rule(g.category_id, g.taluka), f.events[g.id], f.standing.get(g.id)
    parts = dict.fromkeys(type(cfg.weights).model_fields, 0.0)
    if cat:
        with session.no_autoflush:
            citizens = distinct_citizens(session, g, domain)
        urgency, near_site = new_facts(session, g)
        s = priority_signals(RouteInput.model_construct(category=cat, taluka=g.taluka, urgency=urgency, description=g.description_redacted or "",
                                                        distinct_citizens=citizens, days_open=0, now=now), domain)
        s["vulnerable_site"] = max(s["vulnerable_site"], near_site)
        parts["severity"] = 100 * s["severity"]
        parts["public_impact"] = 100.0 if g.emergency else 100 * (cfg.citizens_share * s["affected_citizens"] + (1 - cfg.citizens_share) * s["vulnerable_site"])

    late, window = 0.0, 1.0
    if g.status not in DONE:
        runs = [(aware(g.submitted_at), aware(g.due_at))]
        if r := f.rework.get(g.id):
            runs.append((aware(r.opened_at), aware(r.due_at)))
        if st and st.due_at and (e := next((e for e in events if e.id == st.event_id), None)):
            runs.append((aware(e.at), aware(st.due_at)))
        hours = lambda a, b: (b - a).total_seconds() / 3600  # noqa: E731
        late, window = max(((hours(due, now), max(1.0, hours(start, due))) for start, due in runs), key=lambda x: x[0] / x[1])
    parts["sla_violation"] = sla_points(cfg, sum(map(is_violation, events)), late, window)
    parts["disputes"] = _step(cfg.dispute_points, max(f.disputes.get(g.id, 0), sum(e.trigger == "dispute" for e in events)))
    earlier, place = _recurring(f, g)
    parts["recurrence"] = 100 * min(1.0, earlier / cfg.recurrence_full)
    parts["hotspot"] = HOTSPOT.get(place, 0.0)
    if tasks := f.tasks[g.id]:
        waiting = [t for t in tasks if t.status != TaskStatus.COMPLETED and (t.status in (TaskStatus.BLOCKED, TaskStatus.ESCALATED) or aware(t.due_at) < now)]
        parts["dependency_delay"] = 100 * len(waiting) / len(tasks)
    steps = max(1, max((e.level for e in domain.escalation_chain), default=1) - 1)
    parts["escalations"] = 100.0 if st and st.human_at else 100 * min(1.0, sum(e.outcome == "moved" for e in events) / steps)
    parts = {k: round(min(100.0, max(0.0, v)), 2) for k, v in parts.items()}
    weights = cfg.weights.model_dump()
    return Assessment(round(min(100.0, sum(weights[k] * v for k, v in parts.items())), 2), parts)


def last_entry(session: Session, gid: str) -> PriorityEntry | None:
    return session.exec(select(PriorityEntry).where(PriorityEntry.grievance_id == gid).order_by(PriorityEntry.seq.desc())).first()


def taken_off(session: Session, gid: str) -> float:
    return float(session.exec(select(func.coalesce(func.sum(PriorityEntry.points), 0)).where(PriorityEntry.grievance_id == gid)).one())


def recalculate(session: Session, domain: DomainConfig, g: Grievance, now: datetime, trigger: str, reason: str, record, *,
                off: float = 0.0, user: str | None = None) -> PriorityEntry:
    """Calculate, store and log. Part of the caller's transaction (chain.in_one). `off`: points a supervisor takes away."""
    session.flush()
    a, last, cfg = assess(session, domain, g, now), last_entry(session, g.id), domain.adaptive_priority
    score = max(0.0, a.score - taken_off(session, g.id))
    if last:
        score = max(score, last.score)
    if off:
        score = max(0.0, score - off)
    score = round(score, 2)
    cat, st = domain.rule(g.category_id, g.taluka), session.get(CaseStanding, g.id)
    by_score = level_of(cfg, score)
    must = [cat.default_priority.value if cat else None, "CRITICAL" if g.emergency or (st and st.human_at) else None]
    g.priority = highest(by_score, *must, None if off else g.priority)
    g.adaptive_score = score
    e = PriorityEntry(grievance_id=g.id, seq=last.seq + 1 if last else 1, score=score, previous_score=last.score if last else None, level=by_score,
                      priority=g.priority, components_json=json.dumps(a.components), weights_json=json.dumps(cfg.weights.model_dump()), points=off,
                      trigger=trigger, reason=reason, actor="HUMAN" if user else "AI_SYSTEM", user_id=user, policy_version=domain.policy_version, at=now)
    session.add_all([g, e])
    said = f"priority score {f'{last.score:g} to ' if last else ''}{score:g} of 100, {g.priority} ({trigger})"
    if user:
        record(HumanRecord(actor="HUMAN", user_id=user, timestamp=now, tool="priority", record_id=g.id, decision="PRIORITY_LOWERED", note=f"{said}: {reason}"))
    else:
        log_ai(SimpleNamespace(session=session, now=lambda: now, record=record), tool="priority", record_id=g.id, decision="PRIORITY_RECALCULATED",
               confidence=1.0, summary=said, policy_rule=None)
    return e


def stale(session: Session, domain: DomainConfig, cases: list[Grievance], now: datetime) -> list[str]:
    """Which of these open cases would get another score now. Reads only."""
    if not cases:
        return []
    f, ids, out = facts(session, domain, cases, now), [g.id for g in cases], []
    off = dict(session.exec(select(PriorityEntry.grievance_id, func.sum(PriorityEntry.points)).where(
        PriorityEntry.grievance_id.in_(ids)).group_by(PriorityEntry.grievance_id)).all())
    cfg = domain.adaptive_priority
    for g in cases:
        if g.adaptive_score is None:
            out.append(g.id)
            continue
        score = assess(session, domain, g, now, f).score - (off.get(g.id) or 0)
        if score - g.adaptive_score >= cfg.min_change or (score > g.adaptive_score and level_of(cfg, score) != level_of(cfg, g.adaptive_score)):
            out.append(g.id)
    return out
