"""Faults found in the review of Extensions 05 and 06 and of the officer workspace."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.core import hotspots_ext06 as hs
from app.db.models import ClosureReport, DepartmentTask, Grievance, GrievanceStatus, InspectionRecommendation
from tests.api.test_closure_flow import _app, get, ledger
from tests.api.test_review_fixes import draft
from tests.auth import ANON, auth, staff_client


@pytest.fixture
def ctx(tmp_path):
    app = _app(tmp_path)
    with staff_client(app) as c:
        yield c, app


def case(gid, dep="D002", cat="C003", days=1, **more):
    at = datetime.now(timezone.utc) - timedelta(days=days)
    return Grievance(**{**dict(id=gid, domain="district", category_id=cat, department_id=dep, description="x", description_redacted="x", language="en", taluka="Loha",
                               locality="Loha", lat=19.15, lon=77.3, priority="HIGH", status=GrievanceStatus.CLOSED, submitted_at=at, due_at=at + timedelta(days=3)), **more})


def put(app, *rows):
    with Session(app.state.engine) as s:
        s.add_all(rows)
        s.commit()


def hotspot(app):
    put(app, case("NS-000001", days=90), case("NS-000002", days=2), ClosureReport(grievance_id="NS-000001", officer_id="D002-O3", action_text="patched",
                                                                              created_at=datetime.now(timezone.utc) - timedelta(days=80)))


def test_an_officer_finds_an_old_case_behind_many_of_other_departments(ctx):
    c, app = ctx
    put(app, case("NS-000001", days=50, officer_id="D002-O2"), *(case(f"NS-{i:06d}", dep="D001", cat="C001") for i in range(2, 12)))
    assert [g["grievance_id"] for g in c.get("/api/grievances", params={"limit": 5}, headers=auth("D002-O2")).json()] == ["NS-000001"]


def test_a_repeated_submission_belongs_to_its_draft_and_gives_the_code_again(ctx):
    c, app = ctx
    a = draft(c, "Water leakage near Loha bus stand")["draft_id"]
    b = draft(c, "Water leakage near Loha bus stand")["draft_id"]
    one = c.post("/api/grievances", json={"draft_id": a, "confirm": True, "idempotency_key": "key-0000001"}, headers=ANON)
    assert one.status_code == 201, one.text
    assert c.post("/api/grievances", json={"draft_id": b, "confirm": True, "idempotency_key": "key-0000001"}, headers=ANON).status_code == 409
    two = c.post("/api/grievances", json={"draft_id": a, "confirm": True, "idempotency_key": "key-0000001"}, headers=ANON).json()
    assert two["grievance_id"] == one.json()["grievance_id"] and two["idempotent"]
    if "case_token" in one.json():
        g = get(app, Grievance)[0]
        assert g.shield_token_hash == hashlib.sha256(two["case_token"].encode()).hexdigest()


def test_temporary_storage_takes_no_large_records(ctx):
    c, _ = ctx
    r = c.put("/api/temp/drafts/d1", headers={**ANON, "X-Session-Id": "session-12345"}, json={"payload": {"x": "a" * 200_000}})
    assert r.status_code == 413


def test_a_decided_inspection_is_not_suggested_again(ctx):
    c, app = ctx
    hotspot(app)
    r = c.get("/api/ext06/inspections").json()
    assert len(r) == 1
    assert c.post(f"/api/ext06/inspections/{r[0]['id']}/decide", json={"decision": "reject", "note": "known, new pipe is ordered"}).status_code == 200
    assert [x["status"] for x in c.get("/api/ext06/inspections").json()] == ["rejected"]


def test_only_a_supervisor_orders_an_inspection_and_a_field_officer_gets_it(ctx):
    c, app = ctx
    hotspot(app)
    rid = c.get("/api/ext06/inspections").json()[0]["id"]
    url = f"/api/ext06/inspections/{rid}/decide"
    assert c.post(url, json={"decision": "approve"}, headers=auth("D002-O2")).status_code == 403
    r = c.post(url, json={"decision": "approve", "note": "check the pipe"}, headers=auth("D002-O1"))
    t = get(app, DepartmentTask)[0]
    assert r.status_code == 200 and t.officer_id == "D002-O3"  # covers Loha
    assert any(x["actor"] == "HUMAN" and x["decision"] == "INSPECTION_APPROVE" for x in ledger(app))
    mine = c.get("/api/tasks", params={"mine": True}, headers=auth("D002-O3")).json()
    assert [x["id"] for x in mine] == [t.id]  # although its case is closed
    done = c.post(f"/api/tasks/{t.id}/status", json={"request_id": "request-1", "version": t.version, "status": "IN_PROGRESS"}, headers=auth("D002-O3"))
    assert done.status_code == 200, done.text


def test_hotspots_show_no_protected_and_no_foreign_cases(ctx):
    c, app = ctx
    hotspot(app)
    put(app, case("NS-000003", dep="D001", cat="C001", days=2), case("NS-000004", days=2, identity_hiding=True))
    mine = c.get("/api/ext06/hotspots", headers=auth("D002-O2")).text
    assert "NS-000003" not in mine and "NS-000004" not in mine
    boss = c.get("/api/ext06/hotspots").text
    assert "NS-000003" in boss and "NS-000004" not in boss


def test_assets_are_known_and_unique(ctx):
    c, _ = ctx
    a = {"id": "P-1", "kind": "water_pipeline", "name": "Pipe", "taluka": "Loha"}
    assert c.post("/api/ext06/assets", json=a).status_code == 201
    assert c.post("/api/ext06/assets", json=a).status_code == 409
    assert c.post("/api/ext06/assets/connect", json={"from_asset_id": "P-1", "to_asset_id": "nope"}).status_code == 404
