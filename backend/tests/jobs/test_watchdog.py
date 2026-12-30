"""Task 2.5: SLA watchdog. Checkpoints shift earlier with breach risk; reminders follow the tier cadence; workload
creates a reassignment SUGGESTION (RULE-8, never a reassignment); escalation goes up the chain in the same
department (protected department for sensitive cases)."""
import json
import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.config import REPO_ROOT
from app.db.models import Alert, Grievance, GrievanceStatus, LedgerEntry, OutboxMessage, ReviewItem, StatusEvent
from app.domain.loader import load_domain
from app.jobs.clock import FakeClock
from app.jobs.watchdog import checkpoints, run_tick
from app.ledger.chain import verify
from app.notify.channels import Notifier

DOMAIN = load_domain("district", REPO_ROOT)
START = datetime(2026, 12, 2, 5, 30, tzinfo=timezone.utc)  # 11:00 IST, inside working hours


def _cat(sensitive=False, sla=None):
    for c in DOMAIN.categories.values():
        if c.sensitive == sensitive and (sla is None or c.sla_days == sla):
            return c
    raise LookupError


PLAIN = _cat(False, sla=5)
SENS = _cat(True)


def officer_for(cat, taluka="Loha"):
    return next(o for o in sorted(DOMAIN.officers.values(), key=lambda o: o.officer_id)
                if o.department_id == cat.responsible_department_id and o.level == 1 and taluka in o.jurisdiction_talukas)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def add(s, gid="NS-000001", cat=PLAIN, priority="MEDIUM", p_miss=None, officer=None, at=START,
        status=GrievanceStatus.ASSIGNED, taluka="Loha"):
    officer = officer or officer_for(cat, taluka).officer_id
    g = Grievance(id=gid, domain="district", category_id=cat.category_id, department_id=cat.responsible_department_id,
                  officer_id=officer, description="x", description_redacted="x", language="en", taluka=taluka,
                  priority=priority, status=status, sensitive=cat.sensitive, p_miss=p_miss, submitted_at=at,
                  due_at=at + timedelta(days=cat.sla_days))
    s.add(g)
    s.commit()
    return g


def tick(s, clock):
    return run_tick(s, DOMAIN, clock, Notifier.mock(s), delay_model=None)


def at_fraction(f, sla=5):
    return FakeClock(START + timedelta(days=sla * f))


def test_checkpoint_shift_with_p_miss():
    due = START + timedelta(days=10)
    base = [(c.kind, (c.at - START) / timedelta(days=10)) for c in checkpoints(START, due, 0.0)]
    assert base == [("remind", pytest.approx(0.5)), ("workload", pytest.approx(0.75)), ("escalate", pytest.approx(0.9))]
    risky = [(c.at - START) / timedelta(days=10) for c in checkpoints(START, due, 1.0)]
    assert risky == [pytest.approx(0.3), pytest.approx(0.45), pytest.approx(0.54)]


def test_nothing_fires_before_first_checkpoint(session):
    add(session)
    r = tick(session, at_fraction(0.4))
    assert (r.reminders, r.workload_suggestions, r.escalations) == (0, 0, 0)


def test_reminder_fires_once(session):
    g = add(session)
    clock = at_fraction(0.55)
    assert tick(session, clock).reminders == 1
    assert tick(session, clock).reminders == 0
    out = session.exec(select(OutboxMessage)).all()
    assert len(out) == 1 and out[0].recipient_ref == f"officer:{g.officer_id}" and out[0].channel == "whatsapp"
    ai = [json.loads(e.record_json) for e in session.exec(select(LedgerEntry))]
    assert [(e["actor"], e["tool"], e["decision"]) for e in ai if e["tool"] != "priority"] == [("AI_SYSTEM", "watchdog", "REMIND")]
    assert verify(session).ok


def test_high_risk_moves_reminder_earlier(session):
    add(session, p_miss=1.0)
    assert tick(session, at_fraction(0.35)).reminders == 1


def test_workload_creates_reassign_suggestion_not_reassignment(session):
    o = officer_for(PLAIN)
    for i in range(DOMAIN.officers[o.officer_id].max_load):
        add(session, gid=f"NS-1{i:05d}", officer=o.officer_id, at=START + timedelta(days=3))  # keep them young
    g = add(session)
    r = tick(session, at_fraction(0.8))
    assert r.workload_suggestions == 1
    item = session.exec(select(ReviewItem).where(ReviewItem.kind == "reassign")).one()
    payload = json.loads(item.payload_json)
    assert item.grievance_id == g.id and o.officer_id not in payload["eligible_officers"]
    assert payload["eligible_officers"] and payload["label"] == "recommendation"
    assert session.get(Grievance, g.id).officer_id == o.officer_id  # RULE-8: suggestion only
    led = [json.loads(e.record_json) for e in session.exec(select(LedgerEntry))]
    assert any(e["decision"] == "REASSIGN_SUGGESTED" and e["policy_rule"] == "RULE-8" for e in led)


def test_low_load_low_risk_no_reassign_suggestion(session):
    add(session, p_miss=0.0)
    assert tick(session, at_fraction(0.8)).workload_suggestions == 0
    assert not session.exec(select(ReviewItem)).all()


def test_escalation_targets_next_level_with_history(session):
    g = add(session)
    tick(session, at_fraction(0.55))
    r = tick(session, at_fraction(0.92))
    assert r.escalations == 1
    sup = DOMAIN.officers[g.officer_id].supervisor_id
    alert = session.exec(select(Alert).where(Alert.kind == "escalation")).one()
    st_sent = int(re.search(r"reminders sent: (\d+)", alert.message).group(1))
    assert sup in alert.message and "due" in alert.message and st_sent >= 1  # Medium also repeats twice a day
    assert any(m.recipient_ref == f"officer:{sup}" for m in session.exec(select(OutboxMessage)))
    assert DOMAIN.officers[sup].level == 2


def test_nobody_is_written_to_above_the_highest_level(session):
    """The authority is told once, when a person has to step in (core/escalation.py), not by every reminder before."""
    g = add(session, priority="CRITICAL")
    g.officer_id = next(o.officer_id for o in DOMAIN.officers.values() if o.department_id == g.department_id and o.level == 3)
    session.add(g)
    session.commit()
    tick(session, at_fraction(0.92))
    alert = session.exec(select(Alert).where(Alert.kind == "escalation")).one()
    assert "highest level" in alert.message and "level 4" not in alert.message
    sent = {m.recipient_ref for m in session.exec(select(OutboxMessage))}
    assert f"officer:{g.officer_id}" in sent and not any(r.startswith("role:") for r in sent)


def test_progress_update_pauses_reminders_not_escalation(session):
    g = add(session)
    session.add(StatusEvent(grievance_id=g.id, from_status="ASSIGNED", to_status="IN_PROGRESS", actor="HUMAN",
                            user_id=g.officer_id, note="crew dispatched, patching starts tomorrow",
                            at=START + timedelta(days=2.5)))
    g.status = GrievanceStatus.IN_PROGRESS
    session.add(g)
    session.commit()
    r = tick(session, at_fraction(0.55))
    assert r.reminders == 0 and r.paused == 1
    assert tick(session, at_fraction(0.92)).escalations == 1


def test_short_progress_note_does_not_pause(session):
    g = add(session)
    session.add(StatusEvent(grievance_id=g.id, from_status="ASSIGNED", to_status="IN_PROGRESS", actor="HUMAN",
                            user_id=g.officer_id, note="ok", at=START + timedelta(days=2.5)))
    session.commit()
    assert tick(session, at_fraction(0.55)).reminders == 1


def test_sensitive_escalation_stays_in_protected_department(session):
    g = add(session, cat=SENS, priority="CRITICAL")
    tick(session, FakeClock(START + timedelta(days=SENS.sla_days * 0.95)))
    hook = DOMAIN.departments[SENS.responsible_department_id].mock_webhook_id
    for m in session.exec(select(OutboxMessage)):
        if m.channel == "webhook":
            assert m.recipient_ref == hook
            continue
        officer = DOMAIN.officers[m.recipient_ref.split(":", 1)[1]]
        assert officer.department_id == SENS.responsible_department_id
    alerts = session.exec(select(Alert).where(Alert.kind == "escalation")).all()
    assert len(alerts) == 1 and SENS.responsible_department_id in alerts[0].message


def test_critical_repeats_every_30_min_until_ack(session):
    g = add(session, priority="CRITICAL")
    clock = at_fraction(0.55)
    tick(session, clock)
    n = len(session.exec(select(OutboxMessage)).all())
    clock.advance(timedelta(minutes=30))
    tick(session, clock)
    assert len(session.exec(select(OutboxMessage)).all()) > n
    g.status = GrievanceStatus.IN_PROGRESS  # acknowledged by starting work
    session.add(g)
    session.commit()
    n = len(session.exec(select(OutboxMessage)).all())
    clock.advance(timedelta(minutes=30))
    tick(session, clock)
    assert len(session.exec(select(OutboxMessage)).all()) == n


def test_closed_and_unassigned_cases_ignored(session):
    add(session, gid="NS-000001", status=GrievanceStatus.CLOSED)
    add(session, gid="NS-000002", status=GrievanceStatus.HUMAN_REVIEW)
    r = tick(session, at_fraction(0.95))
    assert (r.reminders, r.workload_suggestions, r.escalations) == (0, 0, 0)


def test_fake_clock_advance_and_speed():
    c = FakeClock(START)
    c.advance(timedelta(hours=2))
    assert c.now() == START + timedelta(hours=2)


def test_workload_uses_current_breach_risk_not_just_intake_estimate(session):
    """A case still open late in its SLA is riskier than at intake: the KM conditional probability is re-read at
    the workload checkpoint, so a low intake estimate does not hide a now-likely breach."""
    from app.core.models.delay import DelayModel

    slow = DelayModel(min_cases=5).fit([{"category_id": PLAIN.category_id, "duration_days": d, "resolved": True}
                                        for d in (2, 3, 9, 10, 11, 12, 13, 14, 15, 16)])
    add(session, p_miss=0.1)
    r = run_tick(session, DOMAIN, at_fraction(0.8), Notifier.mock(session), delay_model=slow)
    assert r.workload_suggestions == 1
    payload = json.loads(session.exec(select(ReviewItem).where(ReviewItem.kind == "reassign")).one().payload_json)
    assert payload["p_miss"] > 0.5


def test_ticks_are_serialised(monkeypatch):
    """The background thread and the tick endpoint must never run run_tick at the same time."""
    import threading
    import time
    from types import SimpleNamespace

    from app.jobs import scheduler

    active, peak = [0], [0]

    def slow(*a, **k):
        active[0] += 1
        peak[0] = max(peak[0], active[0])
        time.sleep(0.1)
        active[0] -= 1

    monkeypatch.setattr(scheduler, "run_tick", slow)
    engine = create_engine("sqlite://")
    app = SimpleNamespace(state=SimpleNamespace(engine=engine, domain=DOMAIN, clock=FakeClock(START), delay_model=None))
    ts = [threading.Thread(target=scheduler.tick_once, args=(app,)) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert peak[0] == 1


def test_reset_on_officer_change_rearms_reminder(session):
    from app.db.models import CheckpointFired
    from app.jobs.watchdog import reset_for_new_officer

    g = add(session)
    tick(session, FakeClock(START + timedelta(days=5 * 0.8)))  # remind + workload fired
    fired = {c.checkpoint for c in session.exec(select(CheckpointFired))}
    assert {"remind", "workload"} <= fired
    reset_for_new_officer(session, g)
    session.commit()
    left = {c.checkpoint for c in session.exec(select(CheckpointFired))}
    assert "remind" not in left and "workload" not in left
    r = tick(session, FakeClock(START + timedelta(days=5 * 0.81)))
    assert r.reminders == 1
