"""An ordinary officer does the work given to them, or gives it to a sub officer. The rest is for supervisors."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.db.models import DepartmentTask, Grievance, GrievanceStatus, OutboxMessage, StatusEvent, TaskStatus, WorkOrder
from tests.api.test_case_lifecycle import add, ctx, get, human_entries  # noqa: F401
from tests.auth import auth

G = "NS-000001"
ME, SUB, OTHER, BOSS = "D001-O2", "D001-O3", "D001-O4", "D001-O1"


def give(c, to, who=ME, gid=G):
    return c.post("/api/work-orders", json={"grievance_id": gid, "officer_id": to, "instructions": "Fill the pothole"}, headers=auth(who))


def choices(c, who=ME):
    r = c.get("/api/work-orders/officers", params={"grievance_id": G}, headers=auth(who))
    assert r.status_code == 200, r.text
    return [o["officer_id"] for o in r.json()]


def cases(c, who):
    return [g["grievance_id"] for g in c.get("/api/grievances", headers=auth(who)).json()]


def water_task(app, officer="D002-O2"):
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
    assert cases(c, ME) == cases(c, "D002-O2") == cases(c, BOSS) == [G]
    assert cases(c, SUB) == cases(c, "D002-O3") == []  # the same department is not enough
    assert [t["id"] for t in c.get("/api/tasks", headers=auth("D002-O2")).json()] == [f"{G}-T1"]
    assert c.get("/api/tasks", headers=auth("D002-O3")).json() == []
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
    mine, sub, boss = (c.get("/api/officers/me/overview", headers=auth(w)).json() for w in (ME, SUB, BOSS))
    assert mine["counts"]["assigned_grievances"] == mine["counts"]["new_attention"] == 1 and len(mine["recent_activity"]) == 1
    assert mine["priority_queue"] == [] and boss["priority_queue"]
    assert sub["counts"]["assigned_grievances"] == 0 and sub["recent_activity"] == []


def test_an_officer_gives_the_work_to_any_sub_officer_and_stays_responsible(ctx):  # noqa: F811
    c, app = ctx
    add(app, taluka="Nanded", status=GrievanceStatus.ASSIGNED, officer=ME)
    assert SUB in choices(c) and choices(c)[0] == ME and BOSS not in choices(c) and all(o.startswith("D001") for o in choices(c))
    assert "Nanded" not in app.state.domain.officers[SUB].jurisdiction_talukas  # any officer of the department, wherever they usually work
    assert give(c, SUB).status_code == 201
    g = get(app)
    assert g.officer_id == ME and g.status == GrievanceStatus.IN_PROGRESS  # who answers for the case has not changed
    assert cases(c, SUB) == [G] and cases(c, OTHER) == []
    assert human_entries(c)[-1]["decision"] == "WORK_ORDER"
    with Session(app.state.engine) as s:
        assert [w.officer_id for w in s.exec(select(WorkOrder))] == [SUB]
        assert "work_order" in [m.template for m in s.exec(select(OutboxMessage).where(OutboxMessage.recipient_ref == f"officer:{SUB}"))]


def test_work_is_not_given_upwards_or_away_or_by_somebody_else(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.IN_PROGRESS, officer=ME)
    assert give(c, BOSS).status_code == 400
    assert give(c, "D002-O2").status_code == 400
    assert give(c, SUB, who=OTHER).status_code == 403 and choices(c, OTHER) == []
    assert give(c, SUB).status_code == 201
    assert give(c, OTHER, who=SUB).status_code == 403  # a helper does not pass it on
    assert give(c, SUB, who=BOSS).status_code in (201, 400)  # a supervisor: the checks as before


def test_the_officer_of_a_department_task_gives_it_to_the_own_people(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.IN_PROGRESS, officer=ME)
    water_task(app)
    assert "D002-O3" in choices(c, "D002-O2") and all(o.startswith("D002") for o in choices(c, "D002-O2"))
    assert give(c, "D002-O3", who="D002-O2").status_code == 201 and give(c, SUB, who="D002-O2").status_code == 400


def test_a_confidential_case_is_not_passed_on_by_an_officer(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.IN_PROGRESS, officer=ME)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, G)
        g.identity_hiding = True
        s.add(g)
        s.commit()
    assert choices(c) == [ME]
    assert give(c, SUB).status_code == 403


def test_whoever_has_the_work_acknowledges_it_once(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.ASSIGNED, officer=ME)
    ack = lambda who: c.post(f"/api/grievances/{G}/acknowledge", headers=auth(who))  # noqa: E731
    seen = lambda who=ME: [a["officer_id"] for a in c.get(f"/api/grievances/{G}", headers=auth(who)).json()["acknowledged"]]  # noqa: E731
    assert seen() == [] and ack(SUB).status_code == 403
    assert ack(ME).status_code == 200 and ack(ME).status_code == 200
    assert seen() == [ME] and get(app).status == GrievanceStatus.ASSIGNED  # reading it is not yet working on it
    assert [e["decision"] for e in human_entries(c)].count("ACKNOWLEDGED") == 1
    give(c, SUB).raise_for_status()
    assert ack(SUB).status_code == 200 and seen(BOSS) == [ME, SUB]
    assert c.get(f"/api/grievances/{G}", headers={"Authorization": ""}).json()["acknowledged"] is None
