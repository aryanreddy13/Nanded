"""Time-lapse replay buckets over historical and live grievances."""
from collections import Counter, defaultdict
from datetime import date

from sqlmodel import Session, select

from app.db.models import Grievance, HistoricalCase
from app.domain.models import DomainConfig


def _bucket(d: date, step: str) -> str:
    if step == "day":
        return d.isoformat()
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def timeline(session: Session, domain: DomainConfig, date_from: date | None = None,
             date_to: date | None = None, step: str = "week") -> list[dict]:
    buckets: dict[str, dict] = defaultdict(lambda: {"total": 0, "open": 0, "resolved": 0,
                                                    "by_taluka": Counter(), "by_status": Counter()})

    for h in session.exec(select(HistoricalCase)):
        d = h.submission_date
        if (date_from and d < date_from) or (date_to and d > date_to):
            continue
        b = buckets[_bucket(d, step)]
        b["total"] += 1
        if h.status.lower() == "resolved":
            b["resolved"] += 1
        else:
            b["open"] += 1
        b["by_taluka"][h.broad_location_taluka] += 1
        b["by_status"][h.status] += 1

    for g in session.exec(select(Grievance).where(Grievance.domain == domain.name)):
        d = g.submitted_at.date()
        if (date_from and d < date_from) or (date_to and d > date_to):
            continue
        b = buckets[_bucket(d, step)]
        b["total"] += 1
        if g.status.value in ("CLOSED", "PROVISIONALLY_CLOSED"):
            b["resolved"] += 1
        else:
            b["open"] += 1
        b["by_taluka"][g.taluka] += 1
        b["by_status"][g.status.value] += 1

    return [
        {
            "period": k,
            "total": v["total"],
            "open": v["open"],
            "resolved": v["resolved"],
            "by_taluka": dict(v["by_taluka"]),
            "by_status": dict(v["by_status"]),
        }
        for k, v in sorted(buckets.items())
    ]
