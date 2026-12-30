"""A reopened case: its finished department tasks stay as they are, and what has to be done again becomes new tasks."""
from datetime import datetime, timedelta, timezone

from sqlmodel import Session

from app.core.closure_flow import provisionally_close
from app.db.models import DepartmentTask, Grievance, ReworkDeadline, TaskDependency, TaskEvent, TaskTransfer
from tests.auth import auth
from tests.rules.helpers import PHONE, case, files, send
from tests.tasks.helpers import GID, LIGHT, ROAD, WATER, act, board, burst, finish, items, mails, ok, plan, rid, rows, status_of, task

AGAIN, ROAD2 = f"{GID}-T4", f"{GID}-T5"


def redo(after=(WATER,)):
    return [{"key": "again", "category_id": "C003", "description": "Seal the joint that leaks again", "after": list(after)},
            {"key": "road", "category_id": "C001", "description": "Repair the road once more", "after": ["again", ROAD]}]


def more(c, tasks, seen=3, **kw):
    return c.post(f"/api/grievances/{GID}/tasks", json={"request_id": rid(), "seen": seen, "tasks": tasks}, **kw)


def report(c, text="Pipe sealed, road repaired and the light works"):
    return c.post(f"/api/grievances/{GID}/closure-report", data={"officer_id": case_officer(c), "action_text": text}, headers=auth(case_officer(c)))


def case_officer(c):
    return c.get(f"/api/grievances/{GID}").json()["officer_id"]


def kept(app):
    return {m.__name__: [r.model_dump() for r in rows(app, m, grievance_id=GID)] for m in (DepartmentTask, TaskEvent, TaskTransfer, TaskDependency)}


def reopened(c, app):
    burst(app)
    ok(plan(c))
    for t in (WATER, LIGHT, ROAD):
        finish(c, t)
    with Session(app.state.engine) as s:
        provisionally_close(s, s.get(Grievance, GID), app.state.domain, "HUMAN", "D001-O1", "verified")
        s.commit()
    r = c.post(f"/api/grievances/{GID}/dispute", json={"phone": PHONE, "reason": "it leaks again"})
    assert r.status_code == 200 and case(app, GID).status == "REOPENED", r.text


def test_finished_tasks_stay_and_rework_becomes_new_tasks(live):
    c, app = live
    reopened(c, app)
    before, was = kept(app), case(app, GID)
    r = ok(more(c, redo()))
    after = kept(app)
    for name, old in before.items():
        assert after[name][:len(old)] == old, name  # nothing rewritten, nothing taken away
    assert [t["id"] for t in r["tasks"]] == [WATER, LIGHT, ROAD, AGAIN, ROAD2]
    assert status_of(c, WATER, LIGHT, ROAD, AGAIN, ROAD2) == ["COMPLETED"] * 3 + ["READY", "BLOCKED"]
    now = case(app, GID)
    assert (now.id, now.submitted_at, now.due_at, now.rework_due_at) == (was.id, was.submitted_at, was.due_at, was.rework_due_at)
    assert len(rows(app, Grievance)) == len({g.id for g in rows(app, Grievance)}) and len(rows(app, ReworkDeadline, grievance_id=GID)) == 1
    v = task(c, WATER)["version"]
    assert act(c, WATER, "status", "D002-O2", status="IN_PROGRESS").status_code == 409  # a finished task is never opened again
    assert c.patch(f"/api/tasks/{WATER}", json={"request_id": rid(), "version": v, "reason": "once more", "description": "do it again"}).status_code == 409
    assert kept(app)["DepartmentTask"][:3] == before["DepartmentTask"]


def test_the_case_closes_only_after_the_rework_too(live):
    c, app = live
    reopened(c, app)
    ok(more(c, redo()))
    r = report(c)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "tasks_open" and r.json()["detail"]["tasks"] == [AGAIN, ROAD2]
    finish(c, AGAIN)
    assert status_of(c, ROAD2) == ["READY"] and len([m for m in mails(app, "task_ready") if ROAD2 in m.body_redacted]) == 1
    assert report(c).status_code == 409
    finish(c, ROAD2)
    assert board(c)["ready_to_close"] and report(c).status_code == 200


def test_rework_is_due_by_the_rework_days_counted_from_now(live):
    """Not from the deadline of a prerequisite that was finished long before its date."""
    c, app = live
    reopened(c, app)
    ok(more(c, redo()))
    days = case(app, GID).rework_due_at - rows(app, ReworkDeadline, grievance_id=GID)[0].opened_at
    due = datetime.fromisoformat(task(c, AGAIN)["due_at"].replace("Z", "+00:00"))
    due = due if due.tzinfo else due.replace(tzinfo=timezone.utc)
    assert abs(due - datetime.now(timezone.utc) - days) < timedelta(minutes=1)


def test_a_plan_after_an_early_finish_counts_from_now(live):
    c, app = live
    burst(app)
    ok(plan(c))
    finish(c, WATER)
    ok(more(c, [{"key": "x", "category_id": "C009", "description": "Test the streetlight again", "after": [WATER]}]))
    days = app.state.domain.categories["C009"].sla_days
    due = datetime.fromisoformat(task(c, AGAIN)["due_at"].replace("Z", "+00:00"))
    assert abs((due if due.tzinfo else due.replace(tzinfo=timezone.utc)) - datetime.now(timezone.utc) - timedelta(days=days)) < timedelta(minutes=1)


def test_rework_of_the_cases_own_department_follows_the_case(live):
    c, app = live
    reopened(c, app)
    ok(more(c, redo()))
    old = kept(app)["DepartmentTask"][0]
    assert send(c, "apply", 2, files("V2")).status_code == 200  # C003 goes to the Water Operations Cell
    g = case(app, GID)
    assert g.department_id == "D022"
    t = task(c, AGAIN)
    assert (t["department_id"], t["officer_id"]) == (g.department_id, g.officer_id)
    assert kept(app)["DepartmentTask"][0] == old  # the finished one keeps who did it


def test_starting_the_rework_shows_on_the_case(live):
    c, app = live
    reopened(c, app)
    ok(more(c, redo()))
    ok(act(c, AGAIN, "status", task(c, AGAIN)["officer_id"], status="IN_PROGRESS"))
    assert case(app, GID).status == "IN_PROGRESS"


def test_a_second_reopening_adds_to_the_same_list(live):
    c, app = live
    reopened(c, app)
    ok(more(c, redo()))
    finish(c, AGAIN), finish(c, ROAD2)
    with Session(app.state.engine) as s:
        provisionally_close(s, s.get(Grievance, GID), app.state.domain, "HUMAN", "D001-O1", "verified")
        s.commit()
    assert more(c, redo(), seen=5).status_code == 409  # closed: no plan
    assert c.post(f"/api/grievances/{GID}/dispute", json={"phone": PHONE, "reason": "still not dry"}).status_code == 200
    ok(more(c, [{"key": "third", "category_id": "C003", "description": "Replace the pipe section", "after": [ROAD2, AGAIN]}], seen=5))
    assert task(c, f"{GID}-T6")["status"] == "READY" and board(c)["open_mandatory"] == [f"{GID}-T6"]


def test_only_a_supervisor_plans_rework_and_an_old_page_plans_nothing(live):
    c, app = live
    reopened(c, app)
    assert more(c, redo(), headers=auth("D002-O2")).status_code == 403
    assert more(c, redo(), seen=0).status_code == 409
    assert more(c, [{**items()[0], "after": [f"{GID}-T9"]}]).status_code == 422
    assert len(rows(app, DepartmentTask)) == 3
