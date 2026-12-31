"""Silent Zone Radar: talukas with far fewer complaints than expected from history & neighbours."""
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta

from sqlmodel import Session, select

from app.db.models import Grievance, HistoricalCase
from app.domain.models import DomainConfig


def _taluka_centroids(domain: DomainConfig) -> tuple[dict[str, tuple[float, float]], dict[str, int]]:
    pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for loc in domain.localities:
        pts[loc.taluka].append((loc.lat, loc.lon))
    centroids = {
        t: (sum(p[0] for p in v) / len(v), sum(p[1] for p in v) / len(v))
        for t, v in pts.items()
    }
    counts = {t: len(v) for t, v in pts.items()}
    return centroids, counts


def _nearest_neighbours(taluka: str, centroids: dict[str, tuple[float, float]], k: int = 3) -> list[str]:
    if taluka not in centroids:
        return []
    lat0, lon0 = centroids[taluka]
    others = [(t, (lat - lat0) ** 2 + (lon - lon0) ** 2) for t, (lat, lon) in centroids.items() if t != taluka]
    others.sort(key=lambda x: x[1])
    return [t for t, _ in others[:k]]


def silent_zones(session: Session, domain: DomainConfig, as_of: date | None = None,
                 silent_ratio: float = 0.5, window_days: int = 30) -> list[dict]:
    hist = session.exec(select(HistoricalCase)).all()
    live = session.exec(select(Grievance).where(Grievance.domain == domain.name)).all()

    if as_of is None:
        dates = [h.submission_date for h in hist] + [g.submitted_at.date() for g in live]
        as_of = max(dates) if dates else date.today()

    win_start = as_of - timedelta(days=window_days)
    year_start = as_of - timedelta(days=365)

    centroids, loc_counts = _taluka_centroids(domain)
    talukas = sorted(set(centroids) | {d for dep in domain.departments.values() for d in dep.jurisdiction_talukas})

    obs_30: Counter[str] = Counter()
    hist_12m: Counter[str] = Counter()
    res_days: dict[str, list[int]] = defaultdict(list)
    by_lang: dict[str, Counter[str]] = defaultdict(Counter)

    for h in hist:
        if win_start <= h.submission_date <= as_of:
            obs_30[h.broad_location_taluka] += 1
        if year_start <= h.submission_date <= as_of:
            hist_12m[h.broad_location_taluka] += 1
        if h.resolution_date:
            res_days[h.broad_location_taluka].append(max(0, (h.resolution_date - h.submission_date).days))

    for g in live:
        d = g.submitted_at.date()
        if win_start <= d <= as_of:
            obs_30[g.taluka] += 1
        if year_start <= d <= as_of:
            hist_12m[g.taluka] += 1
        by_lang[g.taluka][g.language] += 1
        if g.closed_at:
            res_days[g.taluka].append(max(0, (g.closed_at.date() - d).days))

    monthly_rate = {t: hist_12m[t] / 12.0 for t in talukas}
    overall_median_days = statistics.median([d for v in res_days.values() for d in v]) if any(res_days.values()) else 0.0

    out = []
    for t in talukas:
        own = monthly_rate.get(t, 0.0)
        nbrs = _nearest_neighbours(t, centroids, k=3)
        if nbrs:
            t_locs = max(1, loc_counts.get(t, 1))
            nbr_rates = [monthly_rate.get(n, 0.0) * (t_locs / max(1, loc_counts.get(n, 1))) for n in nbrs]
            nbr_mean = sum(nbr_rates) / len(nbr_rates)
        else:
            nbr_mean = own
        expected = 0.5 * own + 0.5 * nbr_mean
        observed = obs_30.get(t, 0)
        ratio = (observed / expected) if expected > 0 else 1.0
        flagged = expected >= 3.0 and ratio < silent_ratio
        gap = (statistics.median(res_days[t]) - overall_median_days) if res_days[t] else 0.0
        out.append({
            "taluka": t,
            "observed": observed,
            "expected": round(expected, 2),
            "ratio": round(ratio, 3),
            "flagged": flagged,
            "response_gap_days": round(gap, 2),
            "by_language": dict(by_lang[t]),
        })
    out.sort(key=lambda r: (not r["flagged"], r["ratio"], r["taluka"]))
    return out
