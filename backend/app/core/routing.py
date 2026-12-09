"""Router (spec 5.6): department from the Category Master, officer by jurisdiction + qualification +
load, priority from the FCAW priority profile, due date = submission + sla_days."""
import math
import re
from datetime import datetime, timedelta

from pydantic import BaseModel

from app.core.fcaw.profiles import Profile, Tiers
from app.core.fcaw.scorer import FCAWResult, score
from app.domain.models import Category, DomainConfig, Priority

_LEVEL = {"low": 0.25, "medium": 0.5, "high": 0.75, "critical": 1.0}
_TIER_TO_PRIORITY = {"Low": Priority.LOW, "Medium": Priority.MEDIUM, "High": Priority.HIGH, "Critical": Priority.CRITICAL}
_ORDER = list(Priority)
AFFECTED_SATURATION = 50  # distinct citizens at which the signal saturates


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


class RouteInput(BaseModel):
    category: Category
    taluka: str
    description: str
    urgency: str = "medium"
    distinct_citizens: int = 1
    days_open: float = 0.0
    open_load: dict[str, int] = {}
    now: datetime


class RouteResult(BaseModel):
    department_id: str
    officer_id: str | None
    priority: Priority
    priority_fcaw: FCAWResult
    due_at: datetime
    reason: str
    needs_supervisor: bool


def priority_signals(inp: RouteInput, domain: DomainConfig) -> dict[str, float]:
    severity = max(_LEVEL[inp.category.default_priority.value.lower()], _LEVEL.get(inp.urgency, 0.5))
    citizens = max(0, inp.distinct_citizens)  # RULE-10: distinct citizens, never raw submission count
    affected = min(1.0, math.log1p(citizens) / math.log1p(AFFECTED_SATURATION))
    text = inp.description.lower()
    vulnerable = 1.0 if any(k.lower() in text for k in domain.vulnerable_site_keywords) else 0.0
    days_open = min(1.0, inp.days_open / max(1, inp.category.sla_days))
    return {"severity": severity, "affected_citizens": affected, "vulnerable_site": vulnerable, "days_open": days_open}


def route(inp: RouteInput, domain: DomainConfig, profiles: dict[str, Profile], tiers: Tiers) -> RouteResult:
    cat = inp.category
    fcaw = score("priority", priority_signals(inp, domain), profiles, tiers)
    by_tier = _TIER_TO_PRIORITY[fcaw.tier]
    priority = max(by_tier, cat.default_priority, key=_ORDER.index)  # never below the category default

    qual = slug(cat.subcategory or cat.category)
    eligible = [
        o for o in domain.officers.values()
        if o.department_id == cat.responsible_department_id and o.level == 1
        and inp.taluka in o.jurisdiction_talukas
        and (not o.qualifications or qual in o.qualifications or "general" in o.qualifications)
        and inp.open_load.get(o.officer_id, 0) < o.max_load
    ]
    eligible.sort(key=lambda o: (inp.open_load.get(o.officer_id, 0) / o.max_load, o.officer_id))
    officer = eligible[0] if eligible else None
    if officer:
        reason = f"{cat.category} -> {cat.responsible_department}; {officer.officer_id} covers {inp.taluka} with lowest load"
    else:
        reason = f"{cat.category} -> {cat.responsible_department}; no eligible officer for {inp.taluka}, supervisor to assign"
    return RouteResult(department_id=cat.responsible_department_id, officer_id=officer.officer_id if officer else None,
                       priority=priority, priority_fcaw=fcaw, due_at=inp.now + timedelta(days=cat.sla_days),
                       reason=reason, needs_supervisor=officer is None)
