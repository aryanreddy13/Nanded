"""Who may do what with department tasks, and that no way of closing passes an open one."""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.api.deps import get_domain
from app.citizen_auth import make_citizen_token
from app.core import tasks as core
from app.core.closure_flow import provisionally_close
from app.db.models import Grievance
from tests.auth import auth
from tests.rules.helpers import PHONE, case, files, send
from tests.tasks.helpers import GID, LIGHT, NEW, ROAD, SENIOR, WATER, act, burst, finish, items, move, ok, plan, rid, task

BODY = {"request_id": "somebody-else", "version": 1}
CALLS = [("GET", f"/api/grievances/{GID}/tasks", None), ("GET", f"/api/grievances/{GID}/tasks/suggestion", None), ("GET", "/api/tasks", None),
         ("GET", f"/api/tasks/{LIGHT}/evidence/1", None),
         ("POST", f"/api/grievances/{GID}/tasks", {"request_id": "somebody-else", "seen": 3, "tasks": items(())}),
         ("PATCH", f"/api/tasks/{LIGHT}", {**BODY, "reason": "just because", "mandatory": False}),
         ("POST", f"/api/tasks/{LIGHT}/status", {**BODY, "status": "IN_PROGRESS"}),
         ("POST", f"/api/tasks/{LIGHT}/progress", {**BODY, "note": NEW}),
         ("POST", f"/api/tasks/{LIGHT}/transfer", {**BODY, "to_department_id": "D008", "reason": "not for us"}),
         ("POST", f"/api/tasks/{LIGHT}/resolve", {**BODY, "department_id": "D008", "note": "take it please"})]


@pytest.fixture
def case_(live):
    c, app = live
    burst(app)
    ok(plan(c))
    return c, app


def state(c):
    return [(t["id"], t["status"], t["version"], t["department_id"], t["mandatory"], len(t["history"])) for t in c.get(f"/api/grievances/{GID}/tasks").json()["tasks"]]


@pytest.mark.parametrize("token", ["", "Bearer nonsense", "citizen", "wrong secret"])
def test_nobody_but_an_officer_reaches_any_task_operation(case_, token):
    c, _ = case_
    before = state(c)
    head = {"citizen": {"Authorization": f"Bearer {make_citizen_token(PHONE, 't')[0]}"}, "wrong secret": auth(secret="other")}.get(token, {"Authorization": token})
    for method, url, body in CALLS:
        assert c.request(method, url, json=body, headers=head).status_code == 401, url
    assert c.post(f"/api/tasks/{LIGHT}/evidence", data=BODY, files={"file": ("a.png", b"x")}, headers=head).status_code == 401
    assert state(c) == before


@pytest.mark.parametrize("officer", ["D003", "D002", "D005"])
def test_an_officer_changes_only_their_own_task(case_, officer):
    """Of another department, the officer of the case itself, and a colleague of the same department."""
    c, app = case_
    if officer not in app.state.domain.officers or task(c, LIGHT)["officer_id"] == officer or app.state.domain.officers[officer].level > 1:
        pytest.skip("not a field officer of this roster")
    before = state(c)
    for method, url, body in CALLS:
        if method != "GET":
            r = c.request(method, url, json=body, headers=auth(officer))
            assert r.status_code == (409 if url.endswith("resolve") else 403), (url, r.text)
    assert state(c) == before


def test_only_the_designated_officer_or_one_above_releases_an_escalated_task(case_):
    c, app = case_
    move(c, LIGHT, "D008"), move(c, LIGHT, "D005")
    roster, chief = app.state.domain.officers, app.state.domain.officers[SENIOR]
    v = task(c, LIGHT)["version"]
    for o in roster.values():
        if o.officer_id != SENIOR and o.level <= chief.level:
            r = act(c, LIGHT, "resolve", o.officer_id, version=v, department_id="D008", note="I decide this myself")
            assert r.status_code == 403, o.officer_id
    assert task(c, LIGHT)["status"] == "ESCALATED"
    ok(act(c, LIGHT, "resolve", SENIOR, department_id="D005", note="Electricity does it"))


def test_the_audit_log_does_not_repeat_what_is_written_about_a_confidential_case(live):
    """A department reads the audit log of the cases it has a part in, and never the words of a confidential one there."""
    c, app = live
    burst(app, sensitive=True, identity_hiding=True)
    ok(plan(c))
    secret = "The witness Kamble was threatened at the culvert"
    who = task(c, LIGHT)["officer_id"]
    ok(act(c, LIGHT, "progress", who, note=secret))
    ok(act(c, LIGHT, "transfer", to_department_id="D008", reason=secret, findings=secret))
    ok(act(c, LIGHT, "transfer", to_department_id="D005", reason=secret))
    ok(act(c, LIGHT, "resolve", SENIOR, department_id="D005", note=secret))
    ok(c.patch(f"/api/tasks/{LIGHT}", json={"request_id": rid(), "version": task(c, LIGHT)["version"], "reason": secret, "mandatory": False}))
    ok(act(c, LIGHT, "status", task(c, LIGHT)["officer_id"], status="IN_PROGRESS", note=secret))
    ok(act(c, LIGHT, "status", task(c, LIGHT)["officer_id"], status="COMPLETED", note=secret))
    log = c.get("/api/audit-logs?limit=500", headers=auth("D001")).text  # it has the road
    assert c.get("/api/audit-logs?limit=500", headers=auth("D003")).json() == []  # it has no part in the case
    assert "TASK_PROGRESS" in log and "TASK_TRANSFERRED" in log and "witness" not in log and "threatened" not in log
    assert any(secret in h["note"] for h in task(c, LIGHT)["history"])  # it stays with the case


def test_a_task_planned_while_the_case_closes_cannot_slip_through(case_, tmp_path, monkeypatch):
    """Between the check for open tasks and the end of the closing transaction another server adds a mandatory task."""
    c, app = case_
    for t in (WATER, LIGHT, ROAD):
        finish(c, t)
    other, real, tried = create_engine(str(app.state.engine.url), connect_args={"timeout": 0}), core.pending, []

    def meanwhile(session, gid, *a, **kw):
        out = real(session, gid, *a, **kw)
        if not tried:
            try:
                with other.begin() as conn:
                    conn.execute(text("UPDATE departmenttask SET status='READY' WHERE id=:i"), {"i": ROAD})
                tried.append("written")
            except OperationalError:
                tried.append("had to wait")
        return out

    monkeypatch.setattr(core, "pending", meanwhile)
    with Session(app.state.engine) as s:
        provisionally_close(s, s.get(Grievance, GID), app.state.domain, "HUMAN", "SUPERVISOR", "verified")
        s.commit()
    other.dispose()
    assert tried == ["had to wait"] and case(app, GID).status == "PROVISIONALLY_CLOSED"


def test_a_plan_begun_under_the_old_policy_follows_the_new_one(live):
    """The rules were read, then an update came into force, then the plan is written."""
    c, app = live
    burst(app)
    old = app.state.domain
    assert send(c, "apply", 2, files("V2")).status_code == 200
    app.dependency_overrides[get_domain] = lambda: old
    r = plan(c)
    app.dependency_overrides.clear()
    ok(r)
    new = app.state.domain
    assert new.policy_version == 2 and task(c, WATER)["department_id"] == "D022" == new.categories["C003"].responsible_department_id
    assert task(c, ROAD)["department_id"] == new.categories["C001"].responsible_department_id
