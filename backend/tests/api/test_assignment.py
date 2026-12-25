"""Every case can get an officer, the workload follows, and the officer hears about it."""
import pytest
from sqlmodel import Session, select

from app.db.models import Grievance, GrievanceStatus, ReviewItem
from tests.api.test_case_lifecycle import _item, add, ctx, get, human_entries  # noqa: F401
from tests.auth import ANON, auth

FIELD = auth("D001-O2")


def load(c, officer):
    return next(r["open"] for r in c.get("/api/officers/workload").json() if r["officer_id"] == officer)


@pytest.mark.parametrize("kind", ["supervisor", "low_confidence"])
def test_approving_without_an_officer_is_refused_and_the_review_stays_open(ctx, kind):  # noqa: F811
    c, app = ctx
    add(app, taluka="Andheri")
    iid = _item(app, kind)
    r = c.post(f"/api/review/{iid}/decision", json={"decision": "approve"})
    assert r.status_code == 400 and "choose the officer" in r.json()["detail"]
    assert len(c.get("/api/review-queue").json()) == 1
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "approve", "officer_id": "D001-O2"}).status_code == 200
    assert get(app).officer_id == "D001-O2" and get(app).status == GrievanceStatus.ASSIGNED and load(c, "D001-O2") == 1


def test_a_place_nobody_covers_is_for_a_supervisor_to_decide(ctx):  # noqa: F811
    c, app = ctx
    add(app, taluka="Andheri")
    who = c.get("/api/grievances/NS-000001/assignees").json()
    assert who["covered"] is False and {o["officer_id"][:4] for o in who["officers"]} == {"D001"}
    assert c.get("/api/grievances/NS-000001/assignees", headers=FIELD).json()["officers"] == []
    assert c.get("/api/grievances/NS-000001/assignees", headers=ANON).status_code == 401
    r = c.patch("/api/grievances/NS-000001/assign", json={"officer_id": "D001-O2"}, headers=FIELD)
    assert r.status_code == 400 and "supervisor" in r.json()["detail"]
    assert c.patch("/api/grievances/NS-000001/assign", json={"officer_id": "D002-O2"}).status_code == 400  # other department
    assert c.patch("/api/grievances/NS-000001/assign", json={"officer_id": "D001-O2"}).status_code == 200
    assert "nobody covers Andheri" in human_entries(c)[-1]["note"]
    order = {"grievance_id": "NS-000001", "officer_id": "D001-O2", "instructions": "Fill it"}
    assert c.post("/api/work-orders", json=order, headers=FIELD).status_code == 201


def test_where_somebody_covers_the_place_the_usual_checks_stay(ctx):  # noqa: F811
    c, app = ctx
    add(app, taluka="Loha")
    who = c.get("/api/grievances/NS-000001/assignees").json()
    assert who["covered"] and all("Loha" in app.state.domain.officers[o["officer_id"]].jurisdiction_talukas for o in who["officers"])


def test_assigning_from_the_case_settles_its_open_review(ctx):  # noqa: F811
    c, app = ctx
    add(app, taluka="Andheri")
    _item(app, "supervisor")
    c.patch("/api/grievances/NS-000001/assign", json={"officer_id": "D001-O2"}).raise_for_status()
    assert c.get("/api/review-queue").json() == []


def test_a_person_can_give_a_category_to_a_case_without_one(ctx):  # noqa: F811
    c, app = ctx
    add(app)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.category_id = g.department_id = None
        s.add(g)
        s.commit()
    assert c.get("/api/grievances/NS-000001/assignees").json()["officers"] == []
    officer = c.get("/api/grievances/NS-000001/assignees", params={"category_id": "C001"}).json()["officers"][0]["officer_id"]
    body = {"officer_id": officer, "category_id": "C001"}
    assert c.patch("/api/grievances/NS-000001/assign", json={**body, "category_id": "nope"}).status_code == 400
    assert c.patch("/api/grievances/NS-000001/assign", json=body).status_code == 200
    assert get(app).category_id == "C001" and get(app).department_id == "D001"
    assert "SET_CATEGORY" in [e["decision"] for e in human_entries(c)]
    sens = next(k for k, v in app.state.domain.categories.items() if v.sensitive)
    assert c.patch("/api/grievances/NS-000001/assign", json={**body, "category_id": sens}).status_code == 409


def test_work_orders_count_as_work_until_the_case_moves_on(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.IN_PROGRESS, officer="D001-O1")
    helper = c.get("/api/grievances/NS-000001/assignees").json()["officers"]
    helper = next(o["officer_id"] for o in helper if o["officer_id"] != "D001-O1")
    for _ in range(2):
        c.post("/api/work-orders", json={"grievance_id": "NS-000001", "officer_id": helper, "instructions": "Fill it"}).raise_for_status()
    assert load(c, helper) == 1 and load(c, "D001-O1") == 1
    c.patch("/api/grievances/NS-000001/assign", json={"officer_id": helper}).raise_for_status()
    assert load(c, helper) == 1 and load(c, "D001-O1") == 0


def test_the_officer_learns_of_new_work_once(ctx):  # noqa: F811
    c, app = ctx
    add(app, taluka="Andheri")
    assert c.get("/api/officers/me/tasks", headers=FIELD).json() == {"latest": 0, "tasks": []}
    c.patch("/api/grievances/NS-000001/assign", json={"officer_id": "D001-O2"}).raise_for_status()
    new = c.get("/api/officers/me/tasks", headers=FIELD).json()
    assert [(t["kind"], t["grievance_id"]) for t in new["tasks"]] == [("assigned", "NS-000001")]
    assert c.get("/api/officers/me/tasks", params={"after": new["latest"]}, headers=FIELD).json()["tasks"] == []
    assert c.get("/api/officers/me/tasks", headers=auth("D001-O3")).json()["tasks"] == []
    assert c.get("/api/officers/me/tasks", headers=ANON).status_code == 401
