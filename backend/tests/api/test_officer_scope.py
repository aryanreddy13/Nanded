"""A department sees and does its own work. The rest is for the supervisor."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.db.models import DepartmentTask, Grievance, GrievanceStatus, OutboxMessage, StatusEvent, TaskStatus, WorkOrder
from tests.api.test_case_lifecycle import add, ctx, get, human_entries  # noqa: F401
from tests.auth import auth

G = "NS-000001"
ME, OTHER, BOSS = "D001", "D003", "SUPERVISOR"


def cases(c, who):
    return [g["grievance_id"] for g in c.get("/api/grievances", headers=auth(who)).json()]


def water_task(app, officer="D002"):
    now = datetime.now(timezone.utc)
    with Session(app.state.engine) as s:
        s.add(DepartmentTask(id=f"{G}-T1", grievance_id=G, number=1, category_id="C003", department_id="D002", officer_id=officer, description="Check the pipe", mandatory=True,
                             primary=False, status=TaskStatus.READY.value, created_by=BOSS, created_at=now, due_at=now + timedelta(days=2)))
        s.commit()


@pytest.mark.parametrize("path", ["/api/escalations", "/api/escalations/trends", f"/api/grievances/{G}/escalation"])
def test_priority_and_escalation_is_for_supervisors(ctx, path):  # noqa: F811
    c, app = ctx
    add(app, officer=ME)
    assert c.get(path, headers=auth(ME)).status_code == 403
    assert c.get(path, headers=auth(BOSS)).status_code == 200


def test_an_officer_lists_only_the_own_work(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.IN_PROGRESS, officer=ME)
    water_task(app)
    assert cases(c, ME) == cases(c, "D002") == cases(c, BOSS) == [G]
    assert cases(c, OTHER) == []
    assert [t["id"] for t in c.get("/api/tasks", headers=auth("D002")).json()] == [f"{G}-T1"]
    assert c.get("/api/tasks", headers=auth(OTHER)).json() == []
    assert len(c.get("/api/tasks", headers=auth(BOSS)).json()) == 1


def test_the_overview_of_an_officer_is_figures_and_activity_of_the_own_work(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.ASSIGNED, officer=ME)
    add(app, gid="NS-000002")  # waits for a review
    with Session(app.state.engine) as s:
        s.add(StatusEvent(grievance_id=G, to_status="ASSIGNED", actor="HUMAN", user_id=BOSS))
        s.commit()
        s.add_all(StatusEvent(grievance_id="NS-000099", to_status="ASSIGNED", actor="HUMAN", user_id=BOSS) for _ in range(70))  # others are busy
        s.commit()
    mine, other, boss = (c.get("/api/officers/me/overview", headers=auth(w)).json() for w in (ME, OTHER, BOSS))
    assert mine["counts"]["assigned_grievances"] == mine["counts"]["new_attention"] == 1 and len(mine["recent_activity"]) == 1
    assert mine["priority_queue"] == [] and boss["priority_queue"]
    assert other["counts"]["assigned_grievances"] == 0 and other["recent_activity"] == []


def test_an_instruction_of_the_supervisor_reaches_the_department(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.ASSIGNED, officer=ME)
    order = {"grievance_id": G, "instructions": "Fill the pothole"}
    assert c.post("/api/work-orders", json=order, headers=auth(ME)).status_code == 403
    assert c.post("/api/work-orders", json=order, headers=auth(OTHER)).status_code == 403
    assert c.post("/api/work-orders", json=order, headers=auth(BOSS)).status_code == 201
    g = get(app)
    assert g.officer_id == ME and g.status == GrievanceStatus.ASSIGNED and human_entries(c)[-1]["decision"] == "WORK_ORDER"
    with Session(app.state.engine) as s:
        assert [w.officer_id for w in s.exec(select(WorkOrder))] == [ME]
        assert "work_order" in [m.template for m in s.exec(select(OutboxMessage).where(OutboxMessage.recipient_ref == f"officer:{ME}"))]


def test_whoever_has_the_work_acknowledges_it_once(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.ASSIGNED, officer=ME)
    ack = lambda who: c.post(f"/api/grievances/{G}/acknowledge", headers=auth(who))  # noqa: E731
    seen = lambda who=ME: [a["officer_id"] for a in c.get(f"/api/grievances/{G}", headers=auth(who)).json()["acknowledged"]]  # noqa: E731
    assert seen() == [] and ack(OTHER).status_code == 403
    assert ack(ME).status_code == 200 and ack(ME).status_code == 200
    assert seen() == [ME] and get(app).status == GrievanceStatus.ASSIGNED  # reading it is not yet working on it
    assert [e["decision"] for e in human_entries(c)].count("ACKNOWLEDGED") == 1
    water_task(app)  # a department with a task of the case acknowledges it too
    assert ack("D002").status_code == 200 and seen(BOSS) == [ME, "D002"]
    assert c.get(f"/api/grievances/{G}", headers={"Authorization": ""}).json()["acknowledged"] is None
