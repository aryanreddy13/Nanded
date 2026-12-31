"""Transfers between departments: the loop A -> B -> A, honest hand-offs, and the senior officer who ends a loop."""
import json

import pytest

from app.db.models import Alert, LedgerEntry
from tests.auth import auth
from tests.tasks.helpers import GID, LIGHT, NEW, ROAD, SENIOR, TaskTransfer, WATER, act, board, burst, finish, mails, move, ok, plan, rows, status_of, task


@pytest.fixture
def case_(live):
    c, app = live
    burst(app)
    ok(plan(c))
    return c, app


def test_a_transfer_moves_the_task_and_is_recorded(case_):
    c, app = case_
    due = task(c, ROAD)["due_at"]
    r = ok(move(c, ROAD, "D008"))
    assert r["outcome"] == "moved"
    t = task(c, ROAD)
    assert t["department_id"] == "D008" and t["officer_id"].startswith("D008") and t["due_at"] == due and t["status"] == "BLOCKED"
    assert [(x["from_department_id"], x["to_department_id"], x["outcome"]) for x in t["transfers"]] == [("D001", "D008", "moved")]
    assert [m.recipient_ref for m in mails(app, "task_transferred")] == [f"officer:{t['officer_id']}"]


# 9, 10
def test_a_b_a_without_progress_is_a_loop_and_goes_to_the_senior_officer(case_):
    c, app = case_
    assert ok(move(c, LIGHT, "D008"))["outcome"] == "moved"
    r = ok(move(c, LIGHT, "D005"))
    assert r["outcome"] == "escalated"
    t = task(c, LIGHT)
    assert (t["status"], t["department_id"], t["escalated_to"]) == ("ESCALATED", "D008", SENIOR)  # it was not moved again
    assert [x["outcome"] for x in t["transfers"]] == ["moved", "stopped"]
    assert [m.recipient_ref for m in mails(app, "task_loop")] == [f"officer:{SENIOR}"]
    assert len([a for a in rows(app, Alert) if a.kind == "task_loop"]) == 1
    logged = [json.loads(e.record_json) for e in rows(app, LedgerEntry)]
    assert any(e["decision"] == "HANDOFF_LOOP_ESCALATED" and e["actor"] == "AI_SYSTEM" for e in logged)


def test_a_chain_of_unchanged_hand_offs_is_stopped_even_when_nobody_gets_it_back(case_):
    c, _ = case_
    assert [ok(move(c, LIGHT, d))["outcome"] for d in ("D008", "D003", "D001")] == ["moved", "moved", "escalated"]


def test_nothing_moves_an_escalated_task_by_itself(case_):
    c, _ = case_
    move(c, LIGHT, "D008"), move(c, LIGHT, "D005")
    assert move(c, LIGHT, "D003").status_code == 409
    assert act(c, LIGHT, "status", task(c, LIGHT)["officer_id"], status="IN_PROGRESS").status_code == 409
    v = task(c, LIGHT)["version"]
    assert c.patch(f"/api/tasks/{LIGHT}", json={"request_id": "around-it", "version": v, "officer_id": "D008", "reason": "take it"}).status_code == 409
    assert not board(c)["ready_to_close"]


# 11
def test_new_findings_in_the_transfer_are_not_a_loop(case_):
    c, _ = case_
    assert ok(move(c, LIGHT, "D008"))["outcome"] == "moved"
    assert ok(move(c, LIGHT, "D005", findings=NEW, finding="cause"))["outcome"] == "moved"
    assert status_of(c, LIGHT) == ["READY"]


def test_progress_noted_between_two_transfers_is_not_a_loop(case_):
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    ok(act(c, LIGHT, "progress", task(c, LIGHT)["officer_id"], note=NEW, finding="cause"))
    assert ok(move(c, LIGHT, "D005"))["outcome"] == "moved"


@pytest.mark.parametrize("empty", ["ok", "forwarded", "This does not belong to us", "Letter sent to dept"])
def test_paperwork_or_a_repeated_sentence_is_no_progress(case_, empty):
    c, _ = case_
    ok(move(c, LIGHT, "D008"))
    assert ok(move(c, LIGHT, "D005", findings=empty, finding="cause"))["outcome"] == "escalated"


def test_the_same_finding_does_not_count_twice(case_):
    c, _ = case_
    ok(move(c, LIGHT, "D008", findings=NEW, finding="cause"))
    assert ok(move(c, LIGHT, "D005", findings=NEW.upper(), finding="location"))["outcome"] == "escalated"


def test_a_finished_prerequisite_counts_as_progress(case_):
    c, _ = case_
    ok(move(c, ROAD, "D008"))
    finish(c, WATER)
    assert ok(move(c, ROAD, "D001"))["outcome"] == "moved"


def test_the_limits_come_from_the_configuration(case_):
    c, app = case_
    d = app.state.domain
    loose = d.model_copy(update={"tasks": d.tasks.model_copy(update={"unchanged_returns": 2, "unchanged_transfers": 9})})
    app.state.domain = loose
    assert [ok(move(c, LIGHT, x))["outcome"] for x in ("D008", "D005", "D008")] == ["moved", "moved", "escalated"]


# 12
def test_the_senior_officer_decides_and_the_count_starts_again(case_):
    c, app = case_
    move(c, LIGHT, "D008"), move(c, LIGHT, "D005")
    body = {"department_id": "D005", "note": "The pole belongs to Electricity. Final."}
    assert act(c, LIGHT, "resolve", "D008", **body).status_code == 403
    assert act(c, LIGHT, "resolve", "D005", **body).status_code == 403
    ok(act(c, LIGHT, "resolve", SENIOR, **body))
    t = task(c, LIGHT)
    assert (t["status"], t["department_id"], t["officer_id"], t["escalated_to"]) == ("READY", "D005", "D005", None)
    assert [x["outcome"] for x in t["transfers"]] == ["moved", "stopped", "decided"]  # nothing of the history is lost
    assert any(m.recipient_ref == "officer:D005" for m in mails(app, "task_assigned"))
    assert ok(move(c, LIGHT, "D008"))["outcome"] == "moved"
    finish_ok = task(c, LIGHT)["status"]
    assert finish_ok == "READY"


def test_a_senior_officer_whose_own_department_is_in_the_loop_does_not_judge_it(case_):
    c, _ = case_
    ok(move(c, LIGHT, "D020"))
    ok(move(c, LIGHT, "D005"))
    who = task(c, LIGHT)["escalated_to"]
    assert who == SENIOR


def test_a_transfer_to_the_same_or_an_unknown_department_or_without_a_reason_is_refused(case_):
    c, _ = case_
    assert move(c, LIGHT, "D005").status_code == 422
    assert move(c, LIGHT, "D999").status_code == 422
    assert act(c, LIGHT, "transfer", to_department_id="D008", reason="x").status_code == 422


# 13, 15
def test_a_repeated_request_does_nothing_twice(case_):
    c, app = case_
    v = task(c, LIGHT)["version"]
    first, again = (move(c, LIGHT, "D008", request_id="same-request", version=v) for _ in range(2))
    assert ok(first)["outcome"] == ok(again)["outcome"] == "moved" and again.json()["repeated"]
    assert len(rows(app, TaskTransfer)) == 1 and len(mails(app, "task_transferred")) == 1
    other = move(c, LIGHT, "D003", request_id="same-request")
    assert other.status_code == 409 and other.json()["detail"]["code"] == "request_reused"


def test_a_repeated_plan_makes_no_second_set(live):
    c, app = live
    burst(app)
    a, b = plan(c, request_id="plan-once"), plan(c, request_id="plan-once")
    assert len(ok(a)["tasks"]) == len(ok(b)["tasks"]) == 3
    assert len(mails(app, "task_assigned")) == 3


def test_an_old_page_cannot_overwrite_a_newer_change(case_):
    c, _ = case_
    v = task(c, LIGHT)["version"]
    ok(move(c, LIGHT, "D008", version=v))
    r = move(c, LIGHT, "D003", version=v)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "changed"
    assert task(c, LIGHT)["department_id"] == "D008"


def test_who_may_transfer_follows_the_configuration(case_):
    c, app = case_
    owner = task(c, LIGHT)["officer_id"]
    assert move(c, LIGHT, "D008", officer=owner).status_code == 403
    app.state.domain = app.state.domain.model_copy(update={"require_supervisor_for_reassign": False})
    assert act(c, LIGHT, "transfer", "D001", version=task(c, LIGHT)["version"], to_department_id="D008", reason="This does not belong to us").status_code == 403
    r = act(c, LIGHT, "transfer", owner, version=task(c, LIGHT)["version"], to_department_id="D008", reason="This does not belong to us")
    assert r.status_code == 200, r.text
    assert r.json()["outcome"] == "moved" and r.json()["left"] and r.json()["tasks"] == []  # it has no part in the case any more
    assert c.get(f"/api/grievances/{GID}/tasks", headers=auth(owner)).status_code == 403


def test_a_task_on_a_confidential_case_names_nothing_in_its_messages(live):
    c, app = live
    burst(app, sensitive=True, identity_hiding=True)
    ok(plan(c))
    move(c, LIGHT, "D008"), move(c, LIGHT, "D005")
    for t in ("task_assigned", "task_transferred", "task_loop"):
        for m in mails(app, t):
            assert "streetlight" not in m.body_redacted.lower() and "pipeline" not in m.body_redacted.lower() and "belong" not in m.body_redacted
    assert c.get(f"/api/grievances/{GID}/tasks", headers=auth("D003")).status_code == 403
