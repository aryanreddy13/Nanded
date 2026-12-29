"""Times are stored in UTC and shown in India. A date alone is always the Indian one: between midnight and 05:30 the UTC
date is still the day before."""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def ist(t: datetime) -> datetime:
    return aware(t).astimezone(IST)


def day(t: datetime) -> str:
    t = ist(t)
    return f"{t.day} {t:%b %Y}"
