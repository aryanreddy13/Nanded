"""Review fix: a watchdog reassignment suggestion is only approved with a chosen officer (RULE-8); any officer
change re-arms the watchdog's first reminder for the new owner."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import CheckpointFired, Grievance, GrievanceStatus, ReviewItem
from app.llm.fake import FakeLLM
from app.main import create_app

U = {"X-User-Id": "supervisor-1"}
NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'r.db'}", hmac_secret="t", llm_provider="fake"),
                     seed=True, llm=FakeLLM({}))
    with TestClient(app) as c:
        d = app.state.domain
        cat = next(x for x in d.categories.values() if not x.sensitive)
        cur = next(o for o in sorted(d.officers.values(), key=lambda o: o.officer_id)
                   if o.department_id == cat.responsible_department_id and o.level == 1 and "Loha" in o.jurisdiction_talukas)
        sup = next(o for o in d.officers.values() if o.department_id == cat.responsible_department_id and o.level == 2
                   and "Loha" in o.jurisdiction_talukas)
        with Session(app.state.engine) as s:
            s.add(Grievance(id="NS-000001", domain="district", category_id=cat.category_id,
                            department_id=cat.responsible_department_id, officer_id=cur.officer_id, description="x",
                            description_redacted="x", language="en", taluka="Loha", priority="MEDIUM",
                            status=GrievanceStatus.IN_PROGRESS, submitted_at=NOW, due_at=NOW + timedelta(days=5)))
            for k in ("remind", "workload", "escalate"):
                s.add(CheckpointFired(grievance_id="NS-000001", checkpoint=k, fired_at=NOW))
            item = ReviewItem(kind="reassign", grievance_id="NS-000001", reason="overloaded (recommendation)",
                              payload_json=json.dumps({"current_officer": cur.officer_id,
                                                       "eligible_officers": [sup.officer_id]}))
            s.add(item)
            s.commit()
            yield c, app, item.id, cur.officer_id, sup.officer_id


def _g(app):
    with Session(app.state.engine) as s:
        return s.get(Grievance, "NS-000001"), {c.checkpoint for c in s.exec(select(CheckpointFired))}


def test_approve_without_officer_is_refused(ctx):
    c, app, item, cur, _ = ctx
    r = c.post(f"/api/review/{item}/decision", json={"decision": "approve"}, headers=U)
    assert r.status_code == 400 and "officer" in r.text
    assert c.get("/api/review-queue?kind=reassign").json()[0]["id"] == item  # still open
    assert _g(app)[0].officer_id == cur


def test_approve_with_officer_reassigns_and_rearms_watchdog(ctx):
    c, app, item, cur, sup = ctx
    r = c.post(f"/api/review/{item}/decision",
               json={"decision": "approve", "officer_id": sup, "approved_by": "supervisor-1"}, headers=U)
    assert r.status_code == 200, r.text
    g, fired = _g(app)
    assert g.officer_id == sup and g.status == GrievanceStatus.IN_PROGRESS
    assert fired == {"escalate"}
    human = [e["record"] for e in c.get("/api/audit-logs").json() if e["record"]["actor"] == "HUMAN"]
    assert any(h["decision"] == "REASSIGN" for h in human)


def test_reassign_still_needs_supervisor_approval(ctx):
    c, app, item, cur, sup = ctx
    r = c.post(f"/api/review/{item}/decision", json={"decision": "approve", "officer_id": sup}, headers=U)
    assert r.status_code == 403 and _g(app)[0].officer_id == cur


def test_reject_keeps_officer(ctx):
    c, app, item, cur, _ = ctx
    assert c.post(f"/api/review/{item}/decision", json={"decision": "reject"}, headers=U).status_code == 200
    assert _g(app)[0].officer_id == cur


def test_assign_endpoint_rearms_watchdog(ctx):
    c, app, _, cur, sup = ctx
    r = c.patch("/api/grievances/NS-000001/assign", json={"officer_id": sup, "approved_by": "supervisor-1"}, headers=U)
    assert r.status_code == 200, r.text
    assert _g(app)[1] == {"escalate"}
