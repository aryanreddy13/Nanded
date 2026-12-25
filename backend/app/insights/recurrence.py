"""Will this problem come back? Counts separate cases of one category in one taluka, past and live, and turns the rate
into the chance of another within the horizon (Poisson: 1 - e^(-rate x horizon)). A recommendation (RULE-7).

Many reports of one pothole are one case: reports with the same issue fingerprint or incident count once (RULE-10)."""
import math
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from pydantic import BaseModel
from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.db.models import Alert, Grievance, HistoricalCase
from app.domain.models import DomainConfig


class Risk(BaseModel):
    cases: int
    chance: float


def risk(session: Session, domain: DomainConfig, g: Grievance, now: datetime) -> Risk:
    cfg = domain.recurrence
    since = now - timedelta(days=cfg.window_days)
    live = session.exec(select(Grievance).where(Grievance.category_id == g.category_id, Grievance.taluka == g.taluka))
    separate = {x.incident_id or x.same_issue_fp or x.id for x in live
                if (x.submitted_at if x.submitted_at.tzinfo else x.submitted_at.replace(tzinfo=timezone.utc)) >= since}
    past = session.exec(select(HistoricalCase.grievance_id).where(
        HistoricalCase.category_id == g.category_id, HistoricalCase.broad_location_taluka == g.taluka,
        HistoricalCase.submission_date >= since.date(), HistoricalCase.submission_date <= now.date())).all()
    n = len(separate) + len(past)
    return Risk(cases=n, chance=round(1 - math.exp(-n / cfg.window_days * cfg.horizon_days), 4))


def check(session: Session, domain: DomainConfig, g: Grievance, now: datetime) -> Alert | None:
    """Raise one open alert per problem and place. Sensitive cases are never profiled; pattern alerts cover them."""
    cat = domain.categories.get(g.category_id) if g.category_id else None
    if cat is None or cat.sensitive or g.sensitive:
        return None
    r, cfg = risk(session, domain, g, now), domain.recurrence
    key = f"{g.category_id}|{g.taluka}"
    if r.cases < cfg.min_cases or session.exec(select(Alert).where(
            Alert.kind == "recurrence", Alert.checkpoint == key, Alert.acknowledged_by.is_(None))).first():
        return None
    msg = (f"{cat.category} / {cat.subcategory} keeps coming back in {g.taluka}: {r.cases} separate cases in "
           f"{cfg.window_days} days, about {r.chance:.0%} chance of another within {cfg.horizon_days} days. "
           f"Look for the cause before closing (recommendation)")
    alert = Alert(kind="recurrence", grievance_id=g.id, checkpoint=key, tier="High", message=msg, created_at=now)
    session.add(alert)
    log_ai(SimpleNamespace(session=session, now=lambda: now), tool="recurrence", record_id=g.id, decision="RECURRENCE_ALERT",
           confidence=r.chance, summary=msg, policy_rule="RULE-7")
    return alert
