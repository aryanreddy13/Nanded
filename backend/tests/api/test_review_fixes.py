"""Regression tests for the Phase 1 code-review findings."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.core.lifecycle import assignment_problem
from app.db.models import Grievance, GrievanceStatus, ReviewItem
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, IntakeDraftLLM
from app.main import create_app
from tests.auth import ANON, auth, staff_client

U = auth()
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def intake(category_id="C001", taluka="Loha"):
    def respond(system, user):
        return IntakeDraftLLM(category_id=category_id, description=user, taluka=taluka, language="en", confidence=0.9,
                              summary_en="issue", sentiment="calm")
    return respond


@pytest.fixture
def make(tmp_path):
    clients = []

    def _make(llm=None, **kw):
        s = Settings(database_url=f"sqlite:///{tmp_path / 'f.db'}", hmac_secret="t", llm_provider="fake", **kw)
        app = create_app(s, seed=True, llm=llm or FakeLLM({IntakeDraftLLM: intake()}))
        c = staff_client(app)
        c.__enter__()
        clients.append(c)
        return c, app

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


def draft(c, text="Potholes near Loha bus stand"):
    return c.post("/api/intake/draft", json={"session_id": "s", "text": text}).json()


class Boom:
    model = "boom"

    def __init__(self):
        self.inner = FakeLLM({IntakeDraftLLM: intake()})

    def structured(self, system, user, schema, **kw):
        if schema is AuditLLM:
            raise TypeError("sdk bug")
        return self.inner.structured(system, user, schema)


def test_pipeline_crash_falls_back_to_human(make):
    c, app = make(llm=Boom())
    r = c.post("/api/grievances", json={"draft_id": draft(c)["draft_id"], "confirm": True})
    assert r.status_code == 201 and r.json()["status"] == "HUMAN_REVIEW"
    with Session(app.state.engine) as s:
        assert any(i.kind == "low_confidence" for i in s.exec(select(ReviewItem)))
    last = [e["record"] for e in c.get("/api/audit-logs").json() if e["record"]["decision"] == "FALLBACK_HUMAN"][-1]
    assert last["record_id"] == r.json()["grievance_id"] and last["policy_rule"] == "RULE-12"


def _add(app, officer=None, status=GrievanceStatus.HUMAN_REVIEW):
    with Session(app.state.engine) as s:
        s.add(Grievance(id="NS-000001", domain="district", category_id="C001", department_id="D001", officer_id=officer,
                        description="x", description_redacted="x", language="en", taluka="Loha", priority="HIGH",
                        status=status, submitted_at=NOW, due_at=NOW + timedelta(days=5)))
        item = ReviewItem(kind="supervisor", grievance_id="NS-000001", reason="r", payload_json="{}")
        s.add(item)
        s.commit()
        return item.id


def test_review_approve_cannot_bypass_reassign_rule(make):
    c, app = make()
    cat = app.state.domain.categories["C001"]
    first, second = [o for o in app.state.domain.officers.values() if assignment_problem(o, cat, "Loha") is None][:2]
    iid = _add(app, officer=first.officer_id, status=GrievanceStatus.ASSIGNED)
    r = c.post(f"/api/review/{iid}/decision", json={"decision": "approve", "officer_id": second.officer_id},
               headers=auth("D001-O2"))
    assert r.status_code == 403 and r.json()["detail"]["rule_id"] == "RULE-8"


def test_review_approve_respects_transitions(make):
    c, app = make()
    iid = _add(app, status=GrievanceStatus.CLOSED)
    cat = app.state.domain.categories["C001"]
    o = next(o for o in app.state.domain.officers.values() if assignment_problem(o, cat, "Loha") is None)
    r = c.post(f"/api/review/{iid}/decision", json={"decision": "approve", "officer_id": o.officer_id}, headers=U)
    assert r.status_code == 409


def test_domain_switch_reloads_decision_core(make):
    c, app = make()
    before = app.state.case_memory
    c.post("/api/admin/config/switch", params={"domain": "district"}, headers=auth())
    assert app.state.case_memory is not before


def test_uncategorised_case_is_shielded(make):
    c, app = make(llm=FakeLLM({}, raise_error=LLMError("429")))
    d = draft(c, "a man follows my daughter near Loha bus stand every day")
    r = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": "9876543210"})
    gid = r.json()["grievance_id"]
    for who in (ANON, auth("D001-O2")):
        assert c.get(f"/api/grievances/{gid}", headers=who).json()["description"] == "[SENSITIVE_CASE_TEXT_HIDDEN]"
    assert "follows my daughter" in c.get(f"/api/grievances/{gid}").json()["description"]  # supervisor
    assert c.get("/api/grievances", headers=auth("D001-O2")).json() == []  # nobody's department yet: supervisors only
    with Session(app.state.engine) as s:
        assert s.get(Grievance, gid).citizen_hmac is None


def test_intake_suggestion_logged_as_ai(make):
    c, _ = make()
    r = c.post("/api/grievances", json={"draft_id": draft(c)["draft_id"], "confirm": True})
    gid = r.json()["grievance_id"]
    ai = [e["record"] for e in c.get("/api/audit-logs").json()
          if e["record"]["actor"] == "AI_SYSTEM" and e["record"]["record_id"] == gid]
    assert ai[0]["tool"] == "intake" and ai[0]["decision"] == "CATEGORY_SUGGESTED" and ai[0]["confidence"] == 0.9


def test_ai_suggest_needs_user_and_demo_mode(make):
    c, app = make()
    gid = c.post("/api/grievances", json={"draft_id": draft(c)["draft_id"], "confirm": True}).json()["grievance_id"]
    body = {"action": "none", "reasoning_summary": "x", "confidence": 0.9}
    assert c.post(f"/api/review/{gid}/ai-suggest", json=body, headers=U).status_code == 404  # demo_mode off
    app.state.settings.demo_mode = True
    assert c.post(f"/api/review/{gid}/ai-suggest", json=body, headers=ANON).status_code == 401
    assert c.post(f"/api/review/{gid}/ai-suggest", json=body, headers=U).status_code == 200


def test_grievance_id_skips_existing(make):
    c, app = make()
    with Session(app.state.engine) as s:
        s.add(Grievance(id="NS-000002", domain="district", category_id="C001", department_id="D001", description="x",
                        description_redacted="x", language="en", taluka="Loha", priority="HIGH",
                        status=GrievanceStatus.ASSIGNED, submitted_at=NOW, due_at=NOW))
        s.commit()
    r = c.post("/api/grievances", json={"draft_id": draft(c)["draft_id"], "confirm": True})
    assert r.status_code == 201 and r.json()["grievance_id"] == "NS-000003"


@pytest.mark.parametrize("phone", ["none", "12345", "98765432101234"])
def test_invalid_phone_rejected(make, phone):
    c, _ = make()
    r = c.post("/api/grievances", json={"draft_id": draft(c)["draft_id"], "confirm": True, "phone": phone})
    assert r.status_code == 422
