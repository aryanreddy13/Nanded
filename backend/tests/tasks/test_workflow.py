"""Department tasks: planning, dependencies, assignment and the life of the parent case."""
import json
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from app.db.models import Grievance, GrievanceStatus, LedgerEntry
from app.ledger import chain
from tests.auth import ANON, auth
from tests.rules.helpers import PHONE, case
from tests.tasks.helpers import *  # noqa: F403
from tests.tasks.helpers import GID, LIGHT, ROAD, WATER, act, board, burst, finish, items, mails, ok, plan, rows, status_of, task


def closing(c, gid=GID, officer="D002-O2"):
    return c.post(f"/api/grievances/{gid}/closure-report", headers=auth(officer),
                  data={"officer_id": officer, "action_text": "Pipeline repaired, pressure tested and the trench refilled"})


# 1, 2, 3: one case, several tasks
def test_one_grievance_gets_several_department_tasks_and_no_second_grievance(live):
    c, app = live
    burst(app)
    before = case(app, GID)
    b = ok(plan(c))
    assert [(t["id"], t["department_id"]) for t in b["tasks"]] == [(WATER, "D002"), (LIGHT, "D005"), (ROAD, "D001")]
    assert [t["primary"] for t in b["tasks"]] == [True, False, False]
    assert all(t["officer_id"] and t["created_at"] and t["due_at"] and t["history"] for t in b["tasks"])
    assert len(rows(app, Grievance)) == 1
    after = case(app, GID)
    assert (after.id, after.submitted_at, after.due_at) == (before.id, before.submitted_at, before.due_at)


def test_independent_departments_are_ready_together_and_the_dependent_one_is_blocked(live):
    c, app = live
    burst(app)
    b = ok(plan(c))
    assert status_of(c, WATER, LIGHT, ROAD) == ["READY", "READY", "BLOCKED"]
    road = b["tasks"][2]
    assert [w["id"] for w in road["waiting_for"]] == [WATER] and road["waiting_for"][0]["department_name"]["en"] == "Water Supply Department"
    assert [t["wave"] for t in b["tasks"]] == [0, 0, 1]
    who = road["officer_id"]
    r = act(c, ROAD, "status", who, status="IN_PROGRESS")
    assert r.status_code == 409 and status_of(c, ROAD) == ["BLOCKED"]


# 4, 5: activation
def test_finishing_the_prerequisite_makes_the_dependent_task_ready_by_itself(live):
    c, app = live
    burst(app)
    ok(plan(c))
    finish(c, LIGHT)
    assert status_of(c, ROAD) == ["BLOCKED"]
    finish(c, WATER)
    assert status_of(c, WATER, LIGHT, ROAD) == ["COMPLETED", "COMPLETED", "READY"]
    assert [m.recipient_ref for m in mails(app, "task_ready")].count(f"officer:{task(c, ROAD)['officer_id']}") == 1
    done = [json.loads(e.record_json) for e in rows(app, LedgerEntry)]
    assert any(e["decision"] == "TASK_READY" and e["actor"] == "AI_SYSTEM" for e in done)


def test_a_task_waits_for_every_prerequisite(live):
    c, app = live
    burst(app)
    ok(plan(c, tasks=items(("water", "light"))))
    finish(c, WATER)
    assert status_of(c, ROAD) == ["BLOCKED"]
    assert [w["id"] for w in task(c, ROAD)["waiting_for"]] == [LIGHT]
    assert len(mails(app, "prerequisite_done")) == 1
    finish(c, LIGHT)
    assert status_of(c, ROAD) == ["READY"]


# 6: cycles and other bad plans
def test_a_circle_of_dependencies_is_refused_and_nothing_is_kept(live):
    c, app = live
    burst(app)
    t = items()
    t[0]["after"] = ["road"]
    r = plan(c, tasks=t)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "circle"
    assert board(c)["tasks"] == [] and rows(app, TaskDependency) == []  # noqa: F405


def test_a_later_change_cannot_make_a_circle_either(live):
    c, app = live
    burst(app)
    ok(plan(c))
    v = task(c, WATER)["version"]
    r = c.patch(f"/api/tasks/{WATER}", json={"request_id": "circle-later", "version": v, "after": [ROAD], "reason": "order changed"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "circle"
    assert status_of(c, WATER, ROAD) == ["READY", "BLOCKED"]


@pytest.mark.parametrize("change", [
    {"after": ["nobody"]}, {"after": ["road"]}, {"category_id": "C999"}, {"department_id": "D999"}, {"officer_id": "D005-O2"}, {"description": "x"},
    {"due_at": "2020-01-01T00:00:00Z"}])
def test_a_plan_that_makes_no_sense_is_refused(live, change):
    c, app = live
    burst(app)
    t = items()
    t[2].update(change)
    assert plan(c, tasks=t).status_code in (400, 422)
    assert board(c)["tasks"] == []


def test_the_department_of_the_case_must_have_a_task(live):
    c, app = live
    burst(app)
    assert plan(c, tasks=items()[1:2]).status_code == 422


# 7, 8: the parent
def test_the_case_stays_open_until_every_mandatory_task_is_done_and_then_closes_the_usual_way(live):
    c, app = live
    burst(app, status=GrievanceStatus.IN_PROGRESS)
    ok(plan(c))
    finish(c, WATER)
    finish(c, LIGHT)
    r = closing(c)
    assert r.status_code == 409 and ROAD in str(r.json()["detail"])
    assert case(app, GID).status == "IN_PROGRESS" and not board(c)["ready_to_close"]
    finish(c, ROAD)
    assert board(c)["ready_to_close"] and case(app, GID).status == "IN_PROGRESS"  # tasks never close a case by themselves
    ok(closing(c))
    item = next(i for i in c.get("/api/review-queue").json() if i["kind"] == "closure")
    ok(c.post(f"/api/review/{item['id']}/decision", json={"decision": "approve"}))
    assert case(app, GID).status == "PROVISIONALLY_CLOSED"
    ok(c.post(f"/api/grievances/{GID}/confirm", json={"phone": PHONE}, headers=ANON))
    assert case(app, GID).status == "CLOSED"


@pytest.mark.parametrize("state", ["PENDING", "READY", "IN_PROGRESS", "BLOCKED", "ESCALATED"])
def test_no_way_of_closing_gets_past_an_open_task(live, state):
    from app.core.tasks import TaskError
    from app.core.closure_flow import provisionally_close
    from app.jobs.clock import OffsetClock
    from app.jobs.watchdog import run_tick
    from app.notify.channels import Notifier

    c, app = live
    burst(app, status=GrievanceStatus.IN_PROGRESS)
    ok(plan(c, tasks=items()[:1]))
    with Session(app.state.engine) as s:
        t = s.get(DepartmentTask, WATER)  # noqa: F405
        t.status = state
        s.add(t)
        s.commit()
        with pytest.raises(TaskError):
            provisionally_close(s, s.get(Grievance, GID), app.state.domain, "HUMAN", "D001-O1", "done")
        s.rollback()
        g = s.get(Grievance, GID)  # however it came to be provisionally closed
        g.status = GrievanceStatus.PROVISIONALLY_CLOSED
        from app.db.models import StatusEvent
        s.add(StatusEvent(grievance_id=GID, from_status="IN_PROGRESS", to_status="PROVISIONALLY_CLOSED", actor="HUMAN", note="old", at=g.submitted_at))
        s.commit()
        clock = OffsetClock()
        run_tick(s, app.state.domain, clock, Notifier.mock(s))
    assert case(app, GID).status == "PROVISIONALLY_CLOSED"
    assert c.post(f"/api/grievances/{GID}/confirm", json={"phone": PHONE}, headers=ANON).status_code == 409


def test_an_optional_task_does_not_hold_the_case(live):
    c, app = live
    burst(app)
    t = items()[:2]
    t[1]["mandatory"] = False
    ok(plan(c, tasks=t))
    finish(c, WATER)
    assert board(c)["ready_to_close"]


def test_a_closed_case_takes_no_new_tasks_but_a_reopened_one_does(live):
    c, app = live
    burst(app, status=GrievanceStatus.PROVISIONALLY_CLOSED)
    assert plan(c).status_code == 409
    ok(c.post(f"/api/grievances/{GID}/dispute", json={"phone": PHONE, "reason": "still leaking"}, headers=ANON))
    due = case(app, GID).due_at
    ok(plan(c))
    assert case(app, GID).due_at == due and case(app, GID).rework_due_at


# assignment and access
def test_only_supervisors_plan_and_edit_and_only_the_owner_or_a_supervisor_works_on_a_task(live):
    c, app = live
    burst(app)
    assert plan(c, headers=auth("D002-O2")).status_code == 403
    assert plan(c, headers=ANON).status_code == 401
    assert c.get(f"/api/grievances/{GID}/tasks", headers=ANON).status_code == 401
    ok(plan(c))
    assert act(c, WATER, "status", "D005-O2", status="IN_PROGRESS").status_code == 403
    assert act(c, WATER, "transfer", "D002-O2", to_department_id="D005", reason="not for us at all").status_code == 403
    assert c.patch(f"/api/tasks/{WATER}", json={"request_id": "edit-by-officer", "version": 1, "mandatory": False, "reason": "no need"}, headers=auth("D002-O2")).status_code == 403


def test_a_supervisor_can_give_a_task_to_another_qualified_officer(live):
    c, app = live
    burst(app)
    ok(plan(c))
    t = task(c, LIGHT)
    edit = lambda who, key: c.patch(f"/api/tasks/{LIGHT}", json={"request_id": key, "version": t["version"], "officer_id": who, "reason": "on leave"})  # noqa: E731
    assert edit("D001-O2", "wrong-department").status_code == 400
    assert edit("D005-O3", "wrong-taluka").status_code == 400
    ok(edit("D005-O1", "right-officer"))
    after = task(c, LIGHT)
    assert after["officer_id"] == "D005-O1" and after["due_at"] == t["due_at"]
    assert any("D005-O1" in h["note"] for h in after["history"])


def test_a_task_nobody_can_take_is_pending_until_somebody_is_chosen(live):
    c, app = live
    burst(app)
    officers = {k: v for k, v in app.state.domain.officers.items() if v.department_id != "D005"}
    whole = app.state.domain
    app.state.domain = whole.model_copy(update={"officers": officers})
    ok(plan(c))
    assert status_of(c, LIGHT) == ["PENDING"]
    app.state.domain = whole
    ok(c.patch(f"/api/tasks/{LIGHT}", json={"request_id": "somebody", "version": task(c, LIGHT)["version"], "officer_id": "D005-O2", "reason": "found"}))
    assert status_of(c, LIGHT) == ["READY"]


def test_illegal_steps_are_refused(live):
    c, app = live
    burst(app)
    ok(plan(c))
    who = task(c, WATER)["officer_id"]
    assert act(c, WATER, "status", who, status="COMPLETED", note="Finished and checked on the spot").status_code == 409
    assert act(c, WATER, "status", who, status="READY").status_code == 422
    ok(act(c, WATER, "status", who, status="IN_PROGRESS"))
    assert act(c, WATER, "status", who, status="COMPLETED").status_code == 422
    assert act(c, WATER, "status", who, status="COMPLETED", note="letter sent").status_code == 422
    finish(c, WATER)
    assert act(c, WATER, "status", who, status="IN_PROGRESS").status_code == 409
    assert act(c, WATER, "transfer", to_department_id="D005", reason="not for us at all").status_code == 409


def test_the_primary_task_follows_its_case_to_a_new_officer(live):
    c, app = live
    burst(app)
    ok(plan(c))
    ok(c.patch(f"/api/grievances/{GID}/assign", json={"officer_id": "D002-O1"}))
    assert task(c, WATER)["officer_id"] == "D002-O1" and task(c, LIGHT)["officer_id"].startswith("D005")


def test_a_policy_update_moves_the_case_and_its_primary_task_only(live):
    from tests.rules.helpers import files, send
    c, app = live
    burst(app)
    from tests.rules.helpers import add_case as add
    add(app, "NND-2026-000901", category_id="C001", description="Pothole")
    ok(plan(c, "NND-2026-000901", [{"key": "a", "category_id": "C001", "description": "Fill the pothole"}, {"key": "b", "category_id": "C009", "description": "Check the light"}]))
    old = board(c, "NND-2026-000901")["tasks"]
    assert send(c, "apply", 2, files("V2")).status_code == 200
    g, new = case(app, "NND-2026-000901"), board(c, "NND-2026-000901")["tasks"]
    assert g.department_id != "D001" and (new[0]["department_id"], new[0]["officer_id"]) == (g.department_id, g.officer_id)
    assert (new[1]["department_id"], new[1]["officer_id"]) == (old[1]["department_id"], old[1]["officer_id"])
    assert [t["due_at"] for t in new] == [t["due_at"] for t in old]


# notices, overdue, privacy
def test_an_overdue_task_is_announced_once(live):
    from app.jobs.clock import OffsetClock
    from app.jobs.watchdog import run_tick
    from app.notify.channels import Notifier

    c, app = live
    burst(app)
    ok(plan(c))
    clock = OffsetClock()
    clock.advance(timedelta(days=60)) if hasattr(clock, "advance") else setattr(clock, "offset", timedelta(days=60))
    for _ in range(3):
        with Session(app.state.engine) as s:
            run_tick(s, app.state.domain, clock, Notifier.mock(s))
    to = [m.recipient_ref for m in mails(app, "task_overdue") if WATER in m.body_redacted]
    assert sorted(to) == ["officer:D002-O1", "officer:D002-O2"]
    assert not any(ROAD in m.body_redacted for m in mails(app, "task_overdue"))  # it waits; the task it waits for was announced


def test_a_citizen_sees_the_progress_of_departments_and_no_names_or_notes(live):
    c, app = live
    burst(app)
    assert c.get(f"/api/grievances/{GID}", headers=ANON).json()["departments"] == []
    ok(plan(c))
    finish(c, WATER)
    seen = c.get(f"/api/grievances/{GID}", headers=ANON).json()["departments"]
    assert [(d["department_name"]["en"], d["status"]) for d in seen][0] == ("Water Supply Department", "COMPLETED")
    said = json.dumps(seen)
    assert "-O" not in said and "Repair" not in said and "checked on the spot" not in said


def test_a_confidential_case_shows_its_tasks_only_to_those_who_work_on_it(live):
    c, app = live
    burst(app, sensitive=True, identity_hiding=True)
    ok(plan(c))
    assert c.get(f"/api/grievances/{GID}", headers=ANON).json()["departments"] == []
    assert c.get(f"/api/grievances/{GID}/tasks", headers=auth("D003-O2")).status_code == 403
    own = board(c, officer=task(c, LIGHT)["officer_id"])["tasks"]
    assert [bool(t["description"]) for t in own] == [False, True, False]
    assert c.get(f"/api/grievances/{GID}/tasks/suggestion").json()["departments"] == []


def test_the_dashboard_lists_tasks_across_cases(live):
    c, app = live
    burst(app)
    ok(plan(c))
    assert {t["id"] for t in c.get("/api/tasks").json()} == {WATER, LIGHT, ROAD}
    assert [t["id"] for t in c.get("/api/tasks?mine=true", headers=auth("D002-O2")).json()] == [WATER]


def test_every_step_is_in_the_audit_chain(live):
    c, app = live
    burst(app)
    ok(plan(c))
    finish(c, WATER)
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok
        said = [json.loads(e.record_json)["decision"] for e in s.exec(select(LedgerEntry))]
    for d in ("TASK_PLAN_SUGGESTED", "TASKS_CREATED", "TASK_IN_PROGRESS", "TASK_COMPLETED", "TASK_READY"):
        assert d in said
