import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus, OutboxMessage, ReviewItem, WorkOrder
from app.llm.fake import FakeLLM
from app.main import create_app
from tests.auth import ANON, auth, staff_client

NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
U = auth()


@pytest.fixture
def ctx(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'life.db'}", hmac_secret="t", llm_provider="fake")
    app = create_app(settings, seed=True, llm=FakeLLM({}))
    with staff_client(app) as c:
        yield c, app


def add(app, category_id="C001", taluka="Loha", status=GrievanceStatus.HUMAN_REVIEW, officer=None, gid="NS-000001"):
    cat = app.state.domain.categories[category_id]
    with Session(app.state.engine) as s:
        s.add(Grievance(id=gid, domain="district", category_id=cat.category_id, department_id=cat.responsible_department_id,
                        description="Pothole near bus stand call 9876543210", description_redacted="Pothole near bus stand call [PHONE]",
                        language="en", taluka=taluka, priority=cat.default_priority.value, priority_score=0.5,
                        sensitive=cat.sensitive, identity_hiding=cat.identity_hiding, status=status, officer_id=officer,
                        submitted_at=NOW, due_at=NOW + timedelta(days=cat.sla_days)))
        s.commit()
    return cat


def officers(app, cat, taluka="Loha"):
    return [o for o in app.state.domain.officers.values()
            if o.department_id == cat.responsible_department_id and taluka in o.jurisdiction_talukas and o.level == 1]


def get(app, gid="NS-000001"):
    with Session(app.state.engine) as s:
        return s.get(Grievance, gid)


def human_entries(c):
    return [e["record"] for e in c.get("/api/audit-logs").json() if e["record"]["actor"] == "HUMAN"]


def test_get_grievance_redacted_with_recommendation_label(ctx):
    c, app = ctx
    add(app)
    body = c.get("/api/grievances/NS-000001", headers=auth("D001-O2")).json()
    assert "9876543210" not in json.dumps(body)
    assert body["priority_score"]["label"] == "recommendation"
    assert c.get("/api/grievances/NS-404").status_code == 404


def test_get_sensitive_grievance_hides_text(ctx):
    c, app = ctx
    sens = next(k for k, v in app.state.domain.categories.items() if v.sensitive)
    add(app, category_id=sens)
    def read(**kw):
        return c.get("/api/grievances/NS-000001", **kw).json()["description"]

    assert read(headers=ANON) == read(headers=auth("D001-O2")) == "[SENSITIVE_CASE_TEXT_HIDDEN]"
    assert "9876543210" in read()  # a supervisor reads everything as it was written
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.officer_id = "D001-O2"
        s.add(g)
        s.commit()
    mine = read(headers=auth("D001-O2"))
    assert "HIDDEN" not in mine and "9876543210" not in mine  # the officer who has the case


def test_human_endpoints_require_user(ctx):
    c, app = ctx
    add(app)
    assert c.patch("/api/grievances/NS-000001/status", json={"status": "ASSIGNED"}, headers=ANON).status_code == 401


def test_first_assign_checks_jurisdiction(ctx):
    c, app = ctx
    cat = add(app)
    wrong = next(o for o in app.state.domain.officers.values() if o.department_id != cat.responsible_department_id)
    assert c.patch("/api/grievances/NS-000001/assign", json={"officer_id": wrong.officer_id}, headers=U).status_code == 400
    ok = officers(app, cat)[0]
    r = c.patch("/api/grievances/NS-000001/assign", json={"officer_id": ok.officer_id}, headers=U)
    assert r.status_code == 200
    g = get(app)
    assert g.officer_id == ok.officer_id and g.status == GrievanceStatus.ASSIGNED
    assert human_entries(c)[-1]["decision"] == "ASSIGN"


def test_assign_requires_supervisor_approval_when_configured(ctx):
    c, app = ctx
    cat = app.state.domain.categories["C001"]
    from app.core.lifecycle import assignment_problem

    eligible = [o for o in app.state.domain.officers.values() if assignment_problem(o, cat, "Loha") is None]
    assert len(eligible) >= 2, "roster should give each taluka a field officer plus a supervisor"
    first, second = eligible[:2]
    add(app, status=GrievanceStatus.ASSIGNED, officer=first.officer_id)
    r = c.patch("/api/grievances/NS-000001/assign", json={"officer_id": second.officer_id, "approved_by": "D001-O1"},
                headers=auth("D001-O2"))  # a field officer cannot claim a supervisor's approval
    assert r.status_code == 403 and r.json()["detail"]["rule_id"] == "RULE-8"
    assert get(app).officer_id == first.officer_id
    r = c.patch("/api/grievances/NS-000001/assign", json={"officer_id": second.officer_id}, headers=U)
    assert r.status_code == 200 and get(app).officer_id == second.officer_id
    assert human_entries(c)[-1]["decision"] == "REASSIGN"


def test_illegal_status_transition_409(ctx):
    c, app = ctx
    add(app, status=GrievanceStatus.ASSIGNED, officer="x")
    assert c.patch("/api/grievances/NS-000001/status", json={"status": "CLOSED"}, headers=U).status_code == 409
    assert c.patch("/api/grievances/NS-000001/status", json={"status": "REJECTED"}, headers=U).status_code == 422
    r = c.patch("/api/grievances/NS-000001/status", json={"status": "IN_PROGRESS", "note": "crew sent"}, headers=U)
    assert r.status_code == 200 and get(app).status == GrievanceStatus.IN_PROGRESS
    assert human_entries(c)[-1]["decision"] == "STATUS_IN_PROGRESS"


@pytest.mark.parametrize("src,dst", [("IN_PROGRESS", "PROVISIONALLY_CLOSED"), ("PROVISIONALLY_CLOSED", "CLOSED")])
def test_status_endpoint_cannot_close_a_case(ctx, src, dst):
    """Closing needs evidence, senior verification or the citizen; never a bare status change."""
    c, app = ctx
    add(app, status=GrievanceStatus(src), officer="D001-O1")
    r = c.patch("/api/grievances/NS-000001/status", json={"status": dst}, headers=U)
    assert r.status_code == 409 and "closure report" in r.json()["detail"]
    assert get(app).status == src


def test_work_order_created_and_notified(ctx):
    c, app = ctx
    cat = app.state.domain.categories["C001"]
    o = officers(app, cat)[0]
    add(app, status=GrievanceStatus.ASSIGNED, officer=o.officer_id)
    r = c.post("/api/work-orders", json={"grievance_id": "NS-000001", "officer_id": o.officer_id,
                                          "instructions": "Fill pothole, call 9876543210 on arrival"}, headers=U)
    assert r.status_code == 201
    with Session(app.state.engine) as s:
        assert s.exec(select(WorkOrder)).one().officer_id == o.officer_id
        out = s.exec(select(OutboxMessage)).all()
        assert out and all("9876543210" not in m.body_redacted for m in out)
    assert get(app).status == GrievanceStatus.IN_PROGRESS


def _item(app, kind, payload=None):
    with Session(app.state.engine) as s:
        item = ReviewItem(kind=kind, grievance_id="NS-000001", reason="test", payload_json=json.dumps(payload or {}))
        s.add(item)
        s.commit()
        return item.id


def test_review_queue_lists_open_items(ctx):
    c, app = ctx
    add(app)
    _item(app, "low_confidence")
    _item(app, "sensitive")
    assert {i["kind"] for i in c.get("/api/review-queue").json()} == {"low_confidence", "sensitive"}
    assert [i["kind"] for i in c.get("/api/review-queue?kind=sensitive").json()] == ["sensitive"]


def test_review_decision_logs_human(ctx):
    c, app = ctx
    cat = add(app)
    o = officers(app, cat)[0]
    iid = _item(app, "low_confidence", {"route": {"officer_id": o.officer_id}})
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "approve"}, headers=ANON).status_code == 401
    r = c.post(f"/api/review/{iid}/decision", json={"decision": "approve", "note": "route ok"}, headers=U)
    assert r.status_code == 200
    assert get(app).status == GrievanceStatus.ASSIGNED and get(app).officer_id == o.officer_id
    last = human_entries(c)[-1]
    assert last["decision"] == "REVIEW_APPROVE" and last["user_id"] == "D001-O1"
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "approve"}, headers=U).status_code == 409


def test_review_reject_never_rejects_grievance(ctx):
    c, app = ctx
    add(app)
    iid = _item(app, "low_confidence")
    r = c.post(f"/api/review/{iid}/decision", json={"decision": "reject", "note": "wrong dept"}, headers=U)
    assert r.status_code == 200
    assert get(app).status == GrievanceStatus.HUMAN_REVIEW  # the AI suggestion is rejected, not the grievance


def test_sensitive_approve_assigns_shield_department(ctx):
    c, app = ctx
    sens_id = next(k for k, v in app.state.domain.categories.items() if v.sensitive)
    cat = add(app, category_id=sens_id)
    iid = _item(app, "sensitive")
    r = c.post(f"/api/review/{iid}/decision", json={"decision": "approve"}, headers=U)
    assert r.status_code == 200
    g = get(app)
    assert g.status == GrievanceStatus.ASSIGNED and g.department_id == cat.responsible_department_id
