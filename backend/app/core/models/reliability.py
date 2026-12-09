"""Officer Reliability Score (spec 5.8, plan Task 3.5). INTERNAL recommendation used only to set the scrutiny
level of a closure (it feeds FCAW closure_risk). Never returned by any API, never shown to officers or the public,
never used to transfer or penalise anyone (RULE-7, RULE-8).

Per closure report, five equally weighted bad events: reopened afterwards, citizen dissatisfied, evidence mismatch
(missing / reused / wrong place / bad timestamps), closed much faster than the category norm, and a repeat
complaint about the same category and place within 30 days of closure.
- Case mix: the observed rate is scaled by (global expected / officer's expected), where the expected rate per
  category is the history's "Not satisfied" share; hard categories therefore cost less.
- Workload: officers above `workload_ratio` of their capacity get proportional allowance.
- Bayesian (Beta) smoothing toward the department mean (all its officers' closures) with `prior_strength`
  pseudo-closures: a new officer starts
  exactly at the department mean (or NEUTRAL_RATE in a department with no closures yet).
score = 1 - smoothed adjusted rate."""
import json
from collections import Counter
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel
from sqlmodel import Session, func, select

from app.db.models import ClosureReport, Grievance, GrievanceStatus, HistoricalCase, ReviewItem, StatusEvent
from app.domain.models import DomainConfig

COMPONENTS = ("reopen", "dissatisfaction", "evidence_mismatch", "too_fast", "repeat_complaint")
EVIDENCE_FLAGS = {"no_evidence", "reused_evidence", "geo_mismatch", "bad_timestamps"}
UNHAPPY = ("Not satisfied", "Partially satisfied")
NEUTRAL_RATE = 0.10  # prior bad-event rate per check when a department has no closures yet
REPEAT_DAYS = 30
OPEN = (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED)


class ReliabilityScore(BaseModel):
    officer_id: str
    score: float
    n_closures: int
    components: dict[str, int]
    adjusted_rate: float | None
    department_mean: float
    label: str = "recommendation"
    use: str = "scrutiny_level_only"


def _aware(t: datetime | None) -> datetime | None:
    return None if t is None else t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def category_base_rates(session: Session) -> dict[str, float]:
    rows = session.exec(select(HistoricalCase.category_id, HistoricalCase.citizen_feedback).where(
        HistoricalCase.citizen_feedback.in_(("Satisfied", "Partially satisfied", "Not satisfied")))).all()
    n, bad = Counter(), Counter()
    for cat, fb in rows:
        n[cat] += 1
        bad[cat] += fb == "Not satisfied"
    return {c: bad[c] / n[c] for c in n if n[c]}


def _closure_events(session: Session, officer_id: str, domain: DomainConfig,
                    medians: dict[str, float]) -> list[tuple[str | None, dict[str, bool]]]:
    reports = session.exec(select(ClosureReport).where(ClosureReport.officer_id == officer_id)
                           .order_by(ClosureReport.grievance_id, ClosureReport.created_at)).all()
    out = []
    for i, rep in enumerate(reports):
        g = session.get(Grievance, rep.grievance_id)
        if g is None:
            continue
        start = _aware(rep.created_at)
        nxt = reports[i + 1] if i + 1 < len(reports) and reports[i + 1].grievance_id == rep.grievance_id else None
        end = _aware(nxt.created_at) if nxt else None
        events = [e for e in session.exec(select(StatusEvent).where(StatusEvent.grievance_id == g.id))
                  if _aware(e.at) >= start and (end is None or _aware(e.at) < end)]
        items = [r for r in session.exec(select(ReviewItem).where(ReviewItem.grievance_id == g.id,
                                                                  ReviewItem.kind == "closure"))
                 if _aware(r.created_at) >= start - timedelta(seconds=5) and (end is None or _aware(r.created_at) < end)]
        flags = set()
        for r in items:
            flags |= set(((json.loads(r.payload_json or "{}").get("checks") or {}).get("red_flags")) or [])
        median = medians.get(g.category_id or "")
        days = (start - _aware(g.submitted_at)).total_seconds() / 86400
        closed = _aware(g.closed_at)
        repeat = False
        if closed is not None:
            repeat = session.exec(select(func.count()).select_from(Grievance).where(
                Grievance.id != g.id, Grievance.category_id == g.category_id, Grievance.taluka == g.taluka,
                Grievance.locality == g.locality, Grievance.submitted_at > closed,
                Grievance.submitted_at <= closed + timedelta(days=REPEAT_DAYS))).one() > 0
        out.append((g.category_id, {
            "reopen": any(e.to_status == GrievanceStatus.REOPENED for e in events),
            "dissatisfaction": any(e.to_status == GrievanceStatus.CLOSED and any(u in (e.note or "") for u in UNHAPPY)
                                   for e in events),
            "evidence_mismatch": bool(flags & EVIDENCE_FLAGS),
            "too_fast": bool(median) and days <= domain.closure.fast_closure_fraction * median,
            "repeat_complaint": repeat,
        }))
    return out


def _adjusted_rate(events, base: dict[str, float], load_ratio: float, domain: DomainConfig) -> float | None:
    if not events:
        return None
    observed = sum(sum(b.values()) for _, b in events) / (len(COMPONENTS) * len(events))
    global_expected = sum(base.values()) / len(base) if base else None
    mine = [base[c] for c, _ in events if c in base]
    if global_expected and mine:
        observed *= global_expected / max(1e-6, sum(mine) / len(mine))
    allowance = 1 + max(0.0, load_ratio - domain.watchdog.workload_ratio)
    return min(1.0, observed / allowance)


def _load_ratio(session: Session, domain: DomainConfig, officer_id: str) -> float:
    o = domain.officers.get(officer_id)
    if o is None or not o.max_load:
        return 0.0
    n = session.exec(select(func.count()).select_from(Grievance).where(Grievance.officer_id == officer_id,
                                                                      Grievance.status.in_(OPEN))).one()
    return n / o.max_load


def _department(session: Session, domain: DomainConfig, officer_id: str) -> str | None:
    o = domain.officers.get(officer_id)
    if o is not None:
        return o.department_id
    return session.exec(select(Grievance.department_id).join(ClosureReport, ClosureReport.grievance_id == Grievance.id)
                        .where(ClosureReport.officer_id == officer_id)).first()


def reliability(officer_id: str, session: Session, domain: DomainConfig, *, medians: dict[str, float] | None = None,
                prior_strength: float = 10, department_id: str | None = None,
                load_ratio: float | None = None) -> ReliabilityScore:
    medians = medians or {}
    base = category_base_rates(session)
    dept = department_id or _department(session, domain, officer_id)
    weighted, total = 0.0, 0
    for p in set(session.exec(select(ClosureReport.officer_id).distinct()).all()):  # whole department (empirical Bayes)
        if _department(session, domain, p) != dept:
            continue
        ev = _closure_events(session, p, domain, medians)
        rate = _adjusted_rate(ev, base, _load_ratio(session, domain, p), domain)
        if rate is not None:
            weighted, total = weighted + rate * len(ev), total + len(ev)
    dept_mean = weighted / total if total else NEUTRAL_RATE
    mine = _closure_events(session, officer_id, domain, medians)
    lr = _load_ratio(session, domain, officer_id) if load_ratio is None else load_ratio
    rate = _adjusted_rate(mine, base, lr, domain)
    n = len(mine)
    smoothed = dept_mean if rate is None else (rate * n + dept_mean * prior_strength) / (n + prior_strength)
    counts = {k: sum(1 for _, b in mine if b[k]) for k in COMPONENTS}
    return ReliabilityScore(officer_id=officer_id, score=round(1 - smoothed, 4), n_closures=n, components=counts,
                            adjusted_rate=None if rate is None else round(rate, 4), department_mean=round(dept_mean, 4))


def reliability_for_closure(session: Session, domain: DomainConfig, officer_id: str,
                            medians: dict[str, float] | None = None) -> float:
    """The only consumer: closure_risk's officer_reliability signal (scrutiny level)."""
    return reliability(officer_id, session, domain, medians=medians).score
