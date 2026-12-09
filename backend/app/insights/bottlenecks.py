"""Bottlenecks (spec 5.9): where work arrives faster than it is resolved. load = arrivals / capacity, with
capacity = max(resolved per day, 0.1) so a place that resolves nothing still gets a finite, large load.
Counts live grievances and the seeded history in the window. A recommendation for supervisors (RULE-7)."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app.db.models import Grievance, HistoricalCase

CAPACITY_FLOOR = 0.1


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def bottlenecks(session: Session, window_days: int = 30, now: datetime | None = None) -> list[dict]:
    now = _aware(now or datetime.now(timezone.utc))
    since = now - timedelta(days=window_days)
    arrivals: dict[tuple[str, str], int] = defaultdict(int)
    resolved: dict[tuple[str, str], int] = defaultdict(int)
    for g in session.exec(select(Grievance).where(Grievance.department_id.is_not(None))):
        key = (g.department_id, g.taluka)
        if since <= _aware(g.submitted_at) <= now:
            arrivals[key] += 1
        if g.closed_at and since <= _aware(g.closed_at) <= now:
            resolved[key] += 1
    hist_rows = session.exec(select(HistoricalCase)).all()
    hist_end = now.date()
    if hist_rows:
        latest_hist = max(h.submission_date for h in hist_rows)
        if hist_end > latest_hist + timedelta(days=window_days):
            hist_end = latest_hist
    hist_since = hist_end - timedelta(days=window_days)
    for h in hist_rows:
        key = (h.department_id, h.broad_location_taluka)
        if hist_since <= h.submission_date <= hist_end:
            arrivals[key] += 1
        if h.resolution_date and hist_since <= h.resolution_date <= hist_end:
            resolved[key] += 1
    out = []
    for key in set(arrivals) | set(resolved):
        a, r = arrivals[key] / window_days, resolved[key] / window_days
        out.append({"department_id": key[0], "taluka": key[1], "arrivals_per_day": a,
                    "resolved_per_day": r, "load": a / max(r, CAPACITY_FLOOR),
                    "label": "recommendation"})
    return sorted(out, key=lambda x: (-x["load"], x["department_id"], x["taluka"]))
