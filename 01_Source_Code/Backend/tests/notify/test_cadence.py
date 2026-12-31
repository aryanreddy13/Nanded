"""Task 2.6: risk-tiered contact cadence (plan Global Constraints), driven by domain.yaml."""
from datetime import datetime, timedelta, timezone

from app.config import REPO_ROOT
from app.domain.loader import load_domain
from app.notify.cadence import next_contact

DOMAIN = load_domain("district", REPO_ROOT)
IST = timezone(timedelta(minutes=DOMAIN.utc_offset_minutes))
AT_11 = datetime(2026, 12, 2, 11, 0, tzinfo=IST)   # inside working hours
AT_21 = datetime(2026, 12, 2, 21, 0, tzinfo=IST)   # outside working hours


def nc(tier, last, now, acked=False):
    return next_contact(tier, last, acked, now, DOMAIN)


def test_critical_every_30_min_until_ack_with_supervisor_sms():
    first = nc("Critical", None, AT_21)  # Critical ignores working hours
    assert {(c.channel, c.to) for c in first} == {("ivr", "officer"), ("sms", "supervisor")}
    assert nc("Critical", AT_21, AT_21 + timedelta(minutes=29)) is None
    assert nc("Critical", AT_21, AT_21 + timedelta(minutes=30)) is not None
    assert nc("Critical", AT_21, AT_21 + timedelta(hours=5), acked=True) is None


def test_high_only_in_working_hours_every_two_hours():
    assert nc("High", None, AT_21) is None
    sent = nc("High", None, AT_11)
    assert {c.channel for c in sent} == {"ivr", "whatsapp"} and all(c.to == "officer" for c in sent)
    assert nc("High", AT_11, AT_11 + timedelta(minutes=119)) is None
    assert nc("High", AT_11, AT_11 + timedelta(hours=2)) is not None


def test_medium_twice_daily():
    assert [c.channel for c in nc("Medium", None, AT_11)] == ["whatsapp"]
    assert nc("Medium", AT_11, AT_11 + timedelta(hours=11)) is None
    assert nc("Medium", AT_11, AT_11 + timedelta(hours=12)) is not None


def test_low_daily_digest():
    first = nc("Low", None, AT_11)
    assert [(c.channel, c.template) for c in first] == [("email", "daily_digest")]
    assert nc("Low", AT_11, AT_21) is None                          # same local day
    assert nc("Low", AT_11, AT_11 + timedelta(days=1)) is not None  # next day


def test_unknown_tier_falls_back_to_low():
    assert [c.channel for c in nc("Weird", None, AT_11)] == ["email"]
