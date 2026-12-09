"""Incidents: human-confirmed groups of grievances about one issue (spec 5.7, plan Task 2.3).

Linking only sets `incident_id`; every grievance keeps its own ID, status, history and notifications. Nothing is
merged or deleted (RULE-4), and only a HUMAN may link (the policy engine denies AI_SYSTEM).
"""
from datetime import datetime, timezone

from sqlmodel import Session, select

from app.core.fcaw.profiles import Profile, Tiers
from app.core.models.duplicates import distinct_citizens
from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
from app.core.routing import _ORDER, _TIER_TO_PRIORITY, RouteInput, priority_signals
from app.core.fcaw.scorer import score
from app.db.models import DupLabel, Grievance, Incident, StatusEvent
from app.domain.models import DomainConfig


class LinkRefused(Exception):
    def __init__(self, rule_id: str, reason: str):
        super().__init__(reason)
        self.rule_id, self.reason = rule_id, reason


def next_incident_id(session: Session) -> str:
    ids = session.exec(select(Incident.id).where(Incident.id.like("INC-%"))).all()
    top = max((int(i[4:]) for i in ids if i[4:].isdigit()), default=0)
    return f"INC-{top + 1:05d}"


def members(session: Session, incident_id: str) -> list[Grievance]:
    return list(session.exec(select(Grievance).where(Grievance.incident_id == incident_id).order_by(Grievance.id)))


def incident_citizens(rows: list[Grievance]) -> int:
    """RULE-10 for a human-confirmed incident: distinct citizen HMACs, plus each anonymous report (a human has
    confirmed it is the same issue, but anonymous reporters cannot be told apart, so each counts once)."""
    return len({g.citizen_hmac for g in rows if g.citizen_hmac}) + sum(1 for g in rows if not g.citizen_hmac)


def _note(session: Session, g: Grievance, user: str, text: str) -> None:
    session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=user,
                            note=text))


def link(session: Session, domain: DomainConfig, a: Grievance, b: Grievance, user: str,
         profiles: dict[str, Profile], tiers: Tiers) -> str:
    """Put a and b in one incident: create one, or join the existing one (merging two incidents' memberships)."""
    cat = domain.categories.get(a.category_id) if a.category_id else None
    if cat is None:
        raise LinkRefused("RULE-12", "set a category before linking")
    d = evaluate(ProposedAction(kind=ActionKind.LINK_INCIDENT, actor="HUMAN", grievance_id=a.id, target_id=b.id),
                 PolicyContext(category=cat, status=a.status))
    if not d.allowed:
        raise LinkRefused(d.rule_id, d.reason)
    target = a.incident_id or b.incident_id
    if target is None:
        target = next_incident_id(session)
        session.add(Incident(id=target, created_by=user))
    moving = [g for g in (a, b) if g.incident_id != target]
    for other in {g.incident_id for g in (a, b) if g.incident_id and g.incident_id != target}:
        moving += [m for m in members(session, other) if m.id not in {a.id, b.id}]
    for g in moving:
        g.incident_id = target
        session.add(g)
        _note(session, g, user, f"linked to incident {target} (human-confirmed duplicate; record kept separately)")
    session.flush()
    refresh_priority(session, domain, target, profiles, tiers)
    return target


def refresh_priority(session: Session, domain: DomainConfig, incident_id: str, profiles: dict[str, Profile],
                     tiers: Tiers) -> None:
    """Re-score priority with the incident's distinct citizens (RULE-10); the priority level never goes down."""
    rows = members(session, incident_id)
    n = incident_citizens(rows)
    for g in rows:
        cat = domain.categories.get(g.category_id) if g.category_id else None
        if cat is None:
            continue
        sig = priority_signals(RouteInput(category=cat, taluka=g.taluka, description=g.description_redacted,
                                          urgency=g.urgency, distinct_citizens=max(n, distinct_citizens(session, g, domain)),
                                          now=g.submitted_at), domain)
        res = score("priority", sig, profiles, tiers)
        if g.priority_score is None or res.score > g.priority_score:
            g.priority_score = res.score
        # the level drives queue order, watchdog tier and cadence: same mapping as the router, never down
        levels = [_TIER_TO_PRIORITY[res.tier], cat.default_priority]
        if g.priority in {p.value for p in _ORDER}:
            levels.append(type(cat.default_priority)(g.priority))
        g.priority = max(levels, key=_ORDER.index).value
        session.add(g)


def record_label(session: Session, a: str, b: str, label: bool, reviewer: str, fcaw_score: float | None) -> None:
    lo, hi = sorted((a, b))
    session.add(DupLabel(a=lo, b=hi, label=label, score=fcaw_score, reviewer=reviewer,
                         at=datetime.now(timezone.utc)))


def incidents_view(session: Session) -> list[dict]:
    out = []
    for inc in session.exec(select(Incident).order_by(Incident.id)):
        rows = members(session, inc.id)
        if not rows:  # absorbed by a later link: the record is kept, but there is nothing to show
            continue
        out.append({"incident_id": inc.id, "grievance_ids": [g.id for g in rows],
                    "distinct_citizens": incident_citizens(rows),
                    "departments": sorted({g.department_id for g in rows if g.department_id}),
                    "statuses": {g.id: g.status for g in rows},
                    "created_at": inc.created_at, "created_by": inc.created_by})
    return out
