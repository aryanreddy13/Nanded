"""Risk-tiered contact cadence (plan Global Constraints), read from domain.yaml `cadence`:

Critical: IVR every 30 min + SMS to the supervisor, until acknowledged (ignores working hours).
High:     call + WhatsApp every 2 h, working hours only.
Medium:   WhatsApp twice a day.
Low:      daily email digest.
Pure function: the watchdog supplies the last send time and the acknowledgement state.
"""
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel

from app.domain.models import DomainConfig


class ContactSpec(BaseModel):
    channel: Literal["email", "whatsapp", "sms", "ivr"]
    to: Literal["officer", "supervisor"]
    template: str


def local(t: datetime, domain: DomainConfig) -> datetime:
    t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone(timedelta(minutes=domain.utc_offset_minutes)))


def in_working_hours(t: datetime, domain: DomainConfig) -> bool:
    start, end = domain.working_hours
    return start <= local(t, domain).hour < end


def next_contact(tier: str, last_sent: datetime | None, acked: bool, now: datetime,
                 domain: DomainConfig) -> list[ContactSpec] | None:
    """What to send now, or None when nothing is due."""
    cfg = domain.cadence.get(tier) or domain.cadence.get("Low") or {"channels": ["email"], "digest": "daily"}
    if tier not in domain.cadence:
        tier = "Low"
    if cfg.get("until_ack") and acked:
        return None
    if cfg.get("working_hours_only") and not in_working_hours(now, domain):
        return None
    if last_sent is not None:
        if cfg.get("digest") == "daily":
            if local(last_sent, domain).date() >= local(now, domain).date():
                return None
        else:
            if cfg.get("every_minutes"):
                gap = timedelta(minutes=int(cfg["every_minutes"]))
            else:
                gap = timedelta(hours=24 / max(1, int(cfg.get("times_per_day", 1))))
            if now - last_sent < gap:
                return None
    template = "daily_digest" if cfg.get("digest") == "daily" else f"reminder_{tier.lower()}"
    out = [ContactSpec(channel=ch, to="officer", template=template) for ch in cfg.get("channels", ["email"])]
    if cfg.get("supervisor_sms"):
        out.append(ContactSpec(channel="sms", to="supervisor", template=f"supervisor_{tier.lower()}"))
    return out
