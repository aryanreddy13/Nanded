"""Every case can get a department, the workload follows, and the department hears about it."""
import pytest
from sqlmodel import Session, select

from app.db.models import Grievance, GrievanceStatus, ReviewItem
from tests.api.test_case_lifecycle import _item, add, ctx, get, human_entries  # noqa: F401
from tests.auth import ANON, auth

FIELD = auth("D001")


def load(c, department):
    return next(r["open"] for r in c.get("/api/officers/workload").json() if r["department_id"] == department)


@pytest.mark.parametrize("kind", ["unidentified", "low_confidence"])
def test_approving_without_a_department_is_refused_and_the_review_stays_open(ctx, kind):  # noqa: F811
    c, app = ctx
    add(app, taluka="Andheri")
    iid = _item(app, kind)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.category_id = g.department_id = None
        s.add(g)
        s.commit()
    r = c.post(f"/api/review/{iid}/decision", json={"decision": "approve"})
    assert r.status_code == 400 and "department" in r.text
    assert len(c.get("/api/review-queue").json()) == 1
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "approve", "department_id": "D001", "category_id": "C001"}).status_code == 200
    assert get(app).officer_id == "D001" and get(app).status == GrievanceStatus.ASSIGNED and load(c, "D001") == 1


def test_only_the_supervisor_places_a_case(ctx):  # noqa: F811
    c, app = ctx
    add(app, taluka="Andheri")
    body = {"department_id": "D001", "category_id": "C001"}
    assert c.get("/api/grievances/NS-000001/places", headers=ANON).status_code == 401
    assert c.patch("/api/grievances/NS-000001/assign", json=body, headers=FIELD).status_code == 403
    assert c.patch("/api/grievances/NS-000001/assign", json={**body, "department_id": "D002"}).status_code == 422  # C001 is not the work of D002
    assert c.patch("/api/grievances/NS-000001/assign", json={**body, "department_id": "D999"}).status_code in (400, 404, 422)
    assert c.patch("/api/grievances/NS-000001/assign", json={**body, "note": "Andheri is ours too"}).status_code == 200
    assert "Andheri is ours too" in human_entries(c)[-1]["note"]
    order = {"grievance_id": "NS-000001", "instructions": "Fill it"}
    assert c.post("/api/work-orders", json=order, headers=FIELD).status_code == 403
    assert c.post("/api/work-orders", json=order).status_code == 201


def test_the_places_name_every_department_with_its_kinds_of_problem(ctx):  # noqa: F811
    c, app = ctx
    add(app, taluka="Loha")
    seen = {d["department_id"]: d for d in c.get("/api/grievances/NS-000001/places").json()}
    assert set(seen) == set(app.state.domain.departments)
    assert "C001" in [k["category_id"] for k in seen["D001"]["works"]] and seen["D009"]["any_work"] and seen["D009"]["works"] == []


def test_assigning_from_the_case_settles_its_open_review(ctx):  # noqa: F811
    c, app = ctx
    add(app, taluka="Andheri")
    _item(app, "unidentified")
    c.patch("/api/grievances/NS-000001/assign", json={"department_id": "D001", "category_id": "C001"}).raise_for_status()
    assert c.get("/api/review-queue").json() == []


def test_a_person_can_give_a_category_to_a_case_without_one(ctx):  # noqa: F811
    c, app = ctx
    add(app)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.category_id = g.department_id = None
        s.add(g)
        s.commit()
    body = {"department_id": "D001", "category_id": "C001"}
    assert c.patch("/api/grievances/NS-000001/assign", json={"department_id": "D001"}).status_code == 422
    assert c.patch("/api/grievances/NS-000001/assign", json={**body, "category_id": "nope"}).status_code in (400, 422)
    assert c.patch("/api/grievances/NS-000001/assign", json=body).status_code == 200
    assert get(app).category_id == "C001" and get(app).department_id == "D001"
    assert "C001" in human_entries(c)[-1]["note"]
    sens = next(v for v in app.state.domain.categories.values() if v.sensitive)  # choosing a protected kind protects the case
    r = c.patch("/api/grievances/NS-000001/assign", json={"department_id": sens.responsible_department_id, "category_id": sens.category_id})
    assert r.status_code == 200 and get(app).sensitive


def test_the_workload_belongs_to_the_department_that_has_the_case(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.IN_PROGRESS, officer="D001")
    for _ in range(2):
        c.post("/api/work-orders", json={"grievance_id": "NS-000001", "instructions": "Fill it"}).raise_for_status()
    assert load(c, "D001") == 1 and load(c, "D002") == 0
    c.patch("/api/grievances/NS-000001/assign", json={"department_id": "D002", "category_id": "C003"}).raise_for_status()
    assert load(c, "D001") == 0 and load(c, "D002") == 1


def test_the_department_learns_of_new_work_once(ctx):  # noqa: F811
    c, app = ctx
    add(app, taluka="Andheri")
    assert c.get("/api/officers/me/tasks", headers=FIELD).json() == {"latest": 0, "tasks": []}
    c.patch("/api/grievances/NS-000001/assign", json={"department_id": "D001", "category_id": "C001"}).raise_for_status()
    new = c.get("/api/officers/me/tasks", headers=FIELD).json()
    assert [(t["kind"], t["grievance_id"]) for t in new["tasks"]] == [("assigned", "NS-000001")]
    assert c.get("/api/officers/me/tasks", params={"after": new["latest"]}, headers=FIELD).json()["tasks"] == []
    assert c.get("/api/officers/me/tasks", headers=auth("D002")).json()["tasks"] == []
    assert c.get("/api/officers/me/tasks", headers=ANON).status_code == 401
