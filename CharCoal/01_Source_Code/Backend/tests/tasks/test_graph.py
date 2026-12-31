"""Changes of the dependency graph while departments are already working."""
from app.db.models import TaskDependency, TaskEvent
from tests.tasks.helpers import GID, LIGHT, ROAD, WATER, act, board, burst, finish, items, mails, ok, plan, rid, rows, status_of, task
from tests.tasks.test_together import sound, together


def edit(c, tid, version=None, **change):
    return c.patch(f"/api/tasks/{tid}", json={"request_id": rid(), "version": version or task(c, tid)["version"], "reason": "the order of work changed", **change})


def start(c, tid):
    return act(c, tid, "status", task(c, tid)["officer_id"], status="IN_PROGRESS")


def became_ready(app, tid):
    return [e for e in rows(app, TaskEvent, task_id=tid) if e.to_status == "READY" and e.from_status == "BLOCKED"]


def test_what_a_started_task_waited_for_cannot_be_changed(live):
    c, app = live
    burst(app)
    ok(plan(c))
    finish(c, WATER)
    ok(start(c, ROAD)), ok(start(c, LIGHT))
    for after in ([], [LIGHT], [WATER, LIGHT]):
        r = edit(c, ROAD, after=after)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "started"
    assert edit(c, LIGHT, after=[WATER]).status_code == 409  # not even something that is finished: it started without it
    assert status_of(c, ROAD, LIGHT) == ["IN_PROGRESS"] * 2 and [(d.task_id, d.prerequisite_id) for d in rows(app, TaskDependency)] == [(ROAD, WATER)]
    assert ok(edit(c, ROAD, after=[WATER], description="Repair the road and its edge"))["outcome"] == "edited"  # the same order is no change


def test_a_finished_task_accepts_no_change_and_never_goes_back(live):
    c, app = live
    burst(app)
    ok(plan(c))
    finish(c, WATER)
    assert edit(c, WATER, after=[LIGHT]).status_code == 409
    ok(edit(c, ROAD, after=[WATER, LIGHT]))
    assert status_of(c, WATER, ROAD) == ["COMPLETED", "BLOCKED"]


def test_a_task_that_has_to_wait_again_tells_its_officer(live):
    c, app = live
    burst(app)
    ok(plan(c))
    finish(c, WATER)
    assert status_of(c, ROAD) == ["READY"] and len(mails(app, "task_ready")) == 1
    who = task(c, ROAD)["officer_id"]
    ok(edit(c, ROAD, after=[WATER, LIGHT]))
    assert status_of(c, ROAD) == ["BLOCKED"] and start(c, ROAD).status_code == 409
    told = mails(app, "task_blocked")
    assert [m.recipient_ref for m in told] == [f"officer:{who}"] and LIGHT in told[0].body_redacted
    finish(c, LIGHT)
    assert status_of(c, ROAD) == ["READY"] and len(mails(app, "task_ready")) == 2


def test_a_blocked_task_becomes_ready_exactly_once(live):
    c, app = live
    burst(app)
    ok(plan(c, tasks=items(("water", "light"))))
    finish(c, WATER)
    assert status_of(c, ROAD) == ["BLOCKED"] and not became_ready(app, ROAD)
    v = ok(start(c, LIGHT)) and task(c, LIGHT)["version"]
    who, key = task(c, LIGHT)["officer_id"], rid()
    done = [act(c, LIGHT, "status", who, key, v, status="COMPLETED", note="Work finished and checked on the spot") for _ in range(3)]
    assert [r.status_code for r in done] == [200] * 3
    assert len(became_ready(app, ROAD)) == 1 and len([m for m in mails(app, "task_ready") if f"{ROAD} can start" in m.body_redacted]) == 1


def test_two_edits_at_once_cannot_make_a_circle_together(live):
    c, app = live
    burst(app)
    ok(plan(c, tasks=items(())))
    a, b = task(c, LIGHT)["version"], task(c, ROAD)["version"]
    out = together(lambda: edit(c, LIGHT, a, after=[ROAD]), lambda: edit(c, ROAD, b, after=[LIGHT]))
    assert sorted(r.status_code for r in out) == [200, 422] and len(rows(app, TaskDependency)) == 1
    assert sorted(status_of(c, LIGHT, ROAD)) == ["BLOCKED", "READY"]
    assert edit(c, WATER, after=[WATER]).status_code == 422
    sound(app)


def test_a_new_prerequisite_and_a_start_at_once_never_both_succeed(live):
    c, app = live
    burst(app)
    ok(plan(c))
    v, who = task(c, LIGHT)["version"], task(c, LIGHT)["officer_id"]
    out = together(lambda: edit(c, LIGHT, v, after=[WATER]), lambda: act(c, LIGHT, "status", who, version=v, status="IN_PROGRESS"))
    assert sorted(r.status_code for r in out) == [200, 409]
    t = next(t for t in board(c, GID)["tasks"] if t["id"] == LIGHT)
    assert (t["status"], t["after"]) in (("BLOCKED", [WATER]), ("IN_PROGRESS", []))
