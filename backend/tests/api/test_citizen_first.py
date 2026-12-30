"""The officer files the report, the citizen approves it, the supervisor gets the final report by email. No inspection
in between; a supervisor steps in only when no citizen can answer."""
import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from app.db.models import CitizenAnswer, Evidence, OutboxMessage, ReviewItem, VerificationCycle
from app.jobs.clock import FakeClock
from app.jobs.watchdog import escalation_target, run_tick
from app.notify.channels import Notifier
from sqlmodel import Session
from tests.api.test_closure_flow import PHONE, add, ctx, g_of, get, ledger, report  # noqa: F401
from tests.auth import ANON, auth

G = "NS-000001"


def confirm(c, **proof):
    return c.post(f"/api/grievances/{G}/confirm", json=proof or {"phone": PHONE}, headers=ANON)


@pytest.mark.parametrize("what", [{}, {"data": None}, {"text": "Letter sent to the contractor."}, {"dlat": 3.0}])
def test_every_report_goes_straight_to_the_citizen(ctx, what):  # noqa: F811
    c, app = ctx
    officer, loc = add(app)
    r = report(c, G, officer, loc, **what)
    assert r.status_code == 200, r.text
    assert r.json()["outcome"] == "provisionally_closed" and r.json()["status"] == "PROVISIONALLY_CLOSED"
    assert get(app, ReviewItem) == [] and get(app, VerificationCycle)[0].state == "AWAITING_CITIZEN_CONFIRMATION"
    if what:
        assert r.json()["red_flags"]  # still found and shown, as a recommendation
    assert "closure_confirm" in [m.template for m in get(app, OutboxMessage)]
    assert any(e["actor"] == "AI_SYSTEM" and e["tool"] == "closure_verifier" for e in ledger(app))
    assert any(e["actor"] == "HUMAN" and e["decision"] == "SENT_TO_CITIZEN" and e["user_id"] == officer for e in ledger(app))


def test_the_citizen_approves_and_the_supervisor_gets_the_final_report(ctx):  # noqa: F811
    c, app = ctx
    officer, loc = add(app)
    report(c, G, officer, loc)
    assert [m for m in get(app, OutboxMessage) if m.template == "final_report"] == []  # not before the citizen agreed
    assert confirm(c).json()["status"] == "CLOSED"
    told = [m for m in get(app, OutboxMessage) if m.template == "final_report"]
    boss = escalation_target(app.state.domain, g_of(app))[2]
    assert boss.startswith("officer:") and [m.recipient_ref for m in told] == [boss] and "approved" in told[0].body_redacted
    assert confirm(c).json()["idempotent"] and len([m for m in get(app, OutboxMessage) if m.template == "final_report"]) == 1


def test_a_refused_repair_goes_back_to_work_and_can_be_reported_again(ctx):  # noqa: F811
    c, app = ctx
    officer, loc = add(app)
    report(c, G, officer, loc)
    assert c.post(f"/api/grievances/{G}/dispute", json={"phone": PHONE, "reason": "still a hole"}, headers=ANON).json()["status"] == "REOPENED"
    owner = g_of(app).officer_id
    r = report(c, G, owner, loc, text="Filled the hole again with new asphalt.", data=b"\x89PNG\r\n\x1a\nother-photo")
    assert r.json()["status"] == "PROVISIONALLY_CLOSED" and confirm(c).json()["status"] == "CLOSED"
    assert [a.answer for a in get(app, CitizenAnswer)] == ["REJECTED", "ACCEPTED"] and len(get(app, Evidence)) == 2


def test_a_confidential_case_closes_only_with_the_citizens_own_code(ctx):  # noqa: F811
    c, app = ctx
    officer, loc = add(app, sensitive=True, token_hash=hashlib.sha256(b"private-1").hexdigest())
    assert report(c, G, officer, loc).json()["status"] == "PROVISIONALLY_CLOSED"  # RULE-1: a person reported it, a person must agree
    assert confirm(c, phone=PHONE).status_code == 403 and g_of(app).status == "PROVISIONALLY_CLOSED"
    assert confirm(c, case_token="private-1").json()["status"] == "CLOSED"


def test_nobody_to_ask_means_a_supervisor_decides(ctx):  # noqa: F811
    c, app = ctx
    officer, loc = add(app, sensitive=True)  # left neither a number nor a code
    assert report(c, G, officer, loc).json()["outcome"] == "human_verification"
    assert [i.kind for i in get(app, ReviewItem)] == ["closure"]


def test_silence_closes_nothing_and_urgent_cases_wait_for_the_citizen_too(ctx):  # noqa: F811
    c, app = ctx
    officer, loc = add(app)
    with Session(app.state.engine) as s:
        g = s.get(type(g_of(app)), G)
        g.priority = "CRITICAL"
        s.add(g)
        s.commit()
    report(c, G, officer, loc)
    assert get(app, VerificationCycle)[0].state == "AWAITING_CITIZEN_CONFIRMATION"

    def tick(hours):
        with Session(app.state.engine) as s:
            run_tick(s, app.state.domain, FakeClock(datetime.now(timezone.utc) + timedelta(hours=hours)), Notifier.mock(s))
            s.commit()
    tick(1)
    assert get(app, VerificationCycle)[0].state == "AWAITING_CITIZEN_CONFIRMATION"
    tick(app.state.domain.dispute_window_hours + 1)
    assert get(app, VerificationCycle)[0].state == "CITIZEN_UNRESPONSIVE" and g_of(app).status == "PROVISIONALLY_CLOSED"


def test_a_policy_that_wants_a_review_still_gets_one(ctx, monkeypatch):  # noqa: F811
    c, app = ctx
    officer, loc = add(app)
    rule = type(app.state.domain).rule
    monkeypatch.setattr(type(app.state.domain), "rule", lambda self, *a: (r := rule(self, *a)) and r.model_copy(update={"require_review": True}))
    assert report(c, G, officer, loc).json()["rule_id"] == "RULE-LOCAL-REVIEW"
