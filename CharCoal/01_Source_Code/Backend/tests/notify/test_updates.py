"""Every status change tells the citizen (in their language) and the department's mock webhook."""
import json

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Alert, Grievance, GrievanceStatus, LedgerEntry, OutboxMessage
from app.jobs.clock import FakeClock
from app.jobs.watchdog import run_tick
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, ClosureConsistencyLLM, IntakeDraftLLM
from app.main import create_app
from app.notify.channels import Notifier
from tests.api.test_closure_flow import GOOD, PHONE, PNG, add
from tests.auth import ANON, auth, staff_client


def fake():
    return FakeLLM({
        IntakeDraftLLM: [IntakeDraftLLM(category_id="C001", description="potholes", taluka="Loha", language="hi", confidence=0.95,
                                        urgency="medium", summary_en="potholes", english_text="Big potholes on the road", sentiment="calm")],
        AuditLLM: [AuditLLM(category_id="C001", department_id="D001", priority="HIGH", sensitive=False, confidence=0.97,
                            reasoning_summary="road")],
        ClosureConsistencyLLM: [GOOD]})


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'u.db'}", hmac_secret="t", llm_provider="fake",
                              evidence_dir=tmp_path / "ev"), seed=True, llm=fake())
    with staff_client(app) as c:
        yield c, app


def out(app, gid=None, channel=None):
    with Session(app.state.engine) as s:
        rows = s.exec(select(OutboxMessage).order_by(OutboxMessage.id)).all()
    return [m for m in rows if (gid is None or m.grievance_id == gid) and (channel is None or m.channel == channel)]


def submit(c, phone=PHONE):
    d = c.post("/api/intake/draft", json={"session_id": "s", "text": "लोहा में सड़क पर गड्ढे हैं", "language": "hi"}).json()
    return c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": phone}).json()


def ledger(app, gid):
    with Session(app.state.engine) as s:
        return [r for r in (json.loads(e.record_json) for e in s.exec(select(LedgerEntry).order_by(LedgerEntry.seq)))
                if r["record_id"] == gid]


def approve_if_held(c, body):
    if body["status"] == "HUMAN_REVIEW":
        item = next(i for i in c.get("/api/review-queue").json() if i["grievance_id"] == body["grievance_id"])
        c.post(f"/api/review/{item['id']}/decision", json={"decision": "approve", "officer_id": "D001"}).raise_for_status()


def test_registration_and_assignment_reach_citizen_and_department(ctx):
    c, app = ctx
    body = submit(c)
    approve_if_held(c, body)
    gid = body["grievance_id"]
    told = [m for m in out(app, gid, "whatsapp") if m.recipient_ref.startswith("citizen:")]
    assert [m.template for m in told] == ["citizen_registered", "citizen_assigned"]
    assert all(gid in m.body_redacted and "शिकायत" in m.body_redacted for m in told)
    hook = out(app, gid, "webhook")
    assert [m.recipient_ref for m in hook] == ["MOCK-WEBHOOK-D001"]
    order = json.loads(hook[0].body_redacted)
    assert order["event"] == "WORK_ORDER" and order["grievance_id"] == gid and order["officer_id"] and order["due_at"]
    assert any(r["actor"] == "AI_SYSTEM" and r["tool"] == "notify" and "WORK_ORDER" in r["decision"] for r in ledger(app, gid))


def test_resolve_confirm_and_dispute_are_announced(ctx):
    c, app = ctx
    officer, loc = add(app)
    c.post("/api/grievances/NS-000001/closure-report", headers=auth(officer), files=[("files", ("a.png", PNG, "image/png"))],
           data={"officer_id": officer, "action_text": "Filled potholes with asphalt", "lat": loc.lat, "lon": loc.lon}).raise_for_status()
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.status, g.language = GrievanceStatus.PROVISIONALLY_CLOSED, "mr"
        s.add(g)
        s.commit()
    n = len(out(app))
    c.post("/api/grievances/NS-000001/dispute", json={"phone": PHONE, "reason": "still broken"}, headers=ANON).raise_for_status()
    new = out(app)[n:]
    assert any(m.template == "citizen_reopened_higher" and "तक्रार" in m.body_redacted for m in new)
    assert [json.loads(m.body_redacted)["event"] for m in new if m.channel == "webhook"] == ["WORK_ORDER_REOPENED"]
    events = [json.loads(m.body_redacted)["event"] for m in out(app, channel="webhook")]
    assert "RESOLVED" in events


def test_closing_message_is_in_the_citizens_language(ctx):
    from app.core.closure_flow import provisionally_close

    c, app = ctx
    add(app)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.language = "mr"
        provisionally_close(s, g, app.state.domain, "HUMAN", "SUPERVISOR", "verified")
        s.commit()
    m = next(m for m in out(app) if m.template == "closure_confirm")
    assert "तक्रार" in m.body_redacted and "NS-000001" in m.body_redacted


def test_escalation_tells_the_department_and_the_citizen(ctx):
    from datetime import datetime, timedelta, timezone

    c, app = ctx
    add(app, status=GrievanceStatus.ASSIGNED)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")  # 95% of its time is over: near the deadline, not past it
        g.submitted_at = datetime.now(timezone.utc) - timedelta(hours=95)
        g.due_at = g.submitted_at + timedelta(hours=100)
        s.add(g)
        s.commit()
        run_tick(s, app.state.domain, FakeClock(datetime.now(timezone.utc)), Notifier.mock(s))
    assert [json.loads(m.body_redacted)["event"] for m in out(app, channel="webhook")] == ["ESCALATION"]
    assert any(m.template == "citizen_escalated" for m in out(app))


def test_a_sensitive_case_leaks_nothing_to_webhook_or_citizen_message(ctx):
    from app.notify.updates import announce

    c, app = ctx
    add(app, sensitive=True, token_hash="h")
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        announce(s, app.state.domain, g, "assigned")
        s.commit()
        cat = app.state.domain.categories[g.category_id]
    hook = out(app, channel="webhook")[0].body_redacted
    assert cat.category not in hook and g.category_id not in hook and "Loha" not in hook and "potholes" not in hook
    assert json.loads(hook)["confidential"] is True
    assert not [m for m in out(app) if m.channel == "whatsapp"]  # no phone is stored for a protected citizen


def test_webhook_only_ever_goes_to_the_mock_address(ctx):
    from app.notify.updates import announce

    c, app = ctx
    add(app)
    d = app.state.domain
    dep = d.departments["D001"]
    real = d.model_copy(update={"departments": {**d.departments, **{
        k: v.model_copy(update={"mock_webhook_id": "https://real.example.org/hook"}) for k, v in d.departments.items()}}})
    assert dep.mock_webhook_id.startswith("MOCK-WEBHOOK-")
    with Session(app.state.engine) as s:
        announce(s, real, s.get(Grievance, "NS-000001"), "assigned")
        s.commit()
    assert out(app, channel="webhook") == []


def test_officer_sees_what_was_sent_but_the_public_does_not(ctx):
    c, app = ctx
    body = submit(c)
    gid = body["grievance_id"]
    app.state.notify_dispatcher.dispatch_once(gid)
    assert c.get(f"/api/grievances/{gid}/messages", headers=ANON).status_code == 401
    rows = c.get(f"/api/grievances/{gid}/messages").json()
    first = next(r for r in rows if r["template"] == "citizen_registered")
    assert first["to"] == "Citizen" and first["channel"] == "whatsapp"
    assert first["delivered"] is True and first["failed"] is False
    assert "citizen:" not in json.dumps(rows)


def test_a_callers_pseudonym_is_not_shown():
    from app.api.grievances import _recipient

    assert _recipient("hmac:15583768fb2a") == _recipient("citizen:abc") == "Citizen"
    assert _recipient("officer:SUPERVISOR") == "Officer SUPERVISOR"
