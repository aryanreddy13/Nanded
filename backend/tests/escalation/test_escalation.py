"""Extension 07: a dispute or a missed deadline moves the case exactly one level up, once, under the same number."""
import json
from datetime import timedelta

import pytest
from sqlmodel import Session

from app.db.models import Alert, CitizenAnswer, Grievance, LedgerEntry, ReworkDeadline, StatusEvent
from app.ledger import chain
from tests.auth import auth
from tests.escalation.helpers import (AUTHORITY, BOSS, DUTY, GID, SENIOR, START, case, dispute, events, leak, mails, moves, repaired, rows, scores, standing, tick,
                                      utc)
from tests.rules.helpers import files, send


def test_a_dispute_reopens_the_same_case_one_level_higher(live):
    c, app = live
    leak(app)
    repaired(app, hours=24)
    before = case(app)
    assert dispute(c).status_code == 200
    g = case(app)
    assert [x.id for x in rows(app, Grievance)] == [GID] and g.status == "REOPENED"
    assert (g.submitted_at, g.due_at, g.description) == (before.submitted_at, before.due_at, before.description)
    assert g.officer_id == BOSS and moves(app) == [("dispute", 2, BOSS)]
    st, e = standing(app), events(app)[-1]
    assert (st.level, st.owner_id) == (2, BOSS) and (e.from_officer_id, e.from_level) == (DUTY, 1)
    assert "still leaking" in e.reason
    assert utc(st.due_at) == START + timedelta(hours=24 + 48)  # the configuration, as the shipped policy names no hours
    assert len(rows(app, ReworkDeadline, grievance_id=GID)) == 1 and rows(app, CitizenAnswer, grievance_id=GID)[0].reason == "Water is still leaking"
    assert len(mails(app, f"officer:{BOSS}", template="escalation_assigned")) == 1


def test_a_dispute_sent_twice_escalates_once(live):
    c, app = live
    leak(app)
    repaired(app)
    assert dispute(c).status_code == 200 and dispute(c).status_code == 409
    assert len(moves(app)) == 1 and len(rows(app, CitizenAnswer, grievance_id=GID)) == 1 and len(rows(app, ReworkDeadline, grievance_id=GID)) == 1
    assert len(mails(app, f"officer:{BOSS}", template="escalation_assigned")) == 1


def test_from_duty_officer_to_human_intervention(live):
    c, app = live
    leak(app)
    repaired(app, hours=24)
    dispute(c)
    tick(app, 47)
    assert len(moves(app)) == 1  # the supervisor still has an hour
    tick(app, 2)
    assert moves(app) == [("dispute", 2, BOSS), ("supervisor_sla", 3, SENIOR)] and case(app).officer_id == SENIOR
    assert len(mails(app, f"officer:{SENIOR}", template="escalation_assigned")) == 1
    st = standing(app)
    assert (st.level, st.human_at) == (3, None) and utc(st.due_at) == app.state.clock.now() + timedelta(hours=24)
    tick(app, 25)
    st = standing(app)
    assert st.level == 3 and st.human_at and st.owner_id == SENIOR and case(app).priority == "CRITICAL"
    assert [e.trigger for e in events(app) if e.outcome == "human_intervention"] == ["senior_sla"]
    assert len(mails(app, AUTHORITY, template="human_intervention")) == 1
    assert [a.tier for a in rows(app, Alert, grievance_id=GID, kind="human_intervention")] == ["Critical"]
    n = len(events(app))
    for _ in range(3):
        tick(app, 30)
    assert len(moves(app)) == 2 and len(mails(app, AUTHORITY, template="human_intervention")) == 1
    assert {e.trigger for e in events(app)[n:]} <= {"original_sla", "rework_sla"}  # noted, nobody above to go to


def test_the_original_deadline_moves_an_unfinished_case(live):
    _, app = live
    leak(app)
    tick(app, 71)
    assert moves(app) == []
    tick(app, 2)
    assert moves(app) == [("original_sla", 2, BOSS)] and case(app).status == "ASSIGNED"
    tick(app)
    assert len(moves(app)) == 1


def test_a_missed_rework_deadline_moves_the_case(live):
    from app.core.closure_flow import reopen
    _, app = live
    leak(app)
    repaired(app, hours=1)
    with Session(app.state.engine) as s:
        assert reopen(s, s.get(Grievance, GID), app.state.domain, "D001-O1", "HUMAN", "not repaired", tool="t", decision="REJECT", now=app.state.clock.now())
    assert case(app).officer_id == DUTY and moves(app) == []  # a supervisor's rejection leaves the officer their rework
    tick(app, 73)
    assert moves(app) == [("rework_sla", 2, BOSS)]


def test_a_deadline_that_passes_at_a_higher_level_is_noted_without_a_second_move(live):
    c, app = live
    app.state.domain  # C003: 3 days for the case, 48 hours for the supervisor
    leak(app)
    repaired(app, hours=60)
    dispute(c)
    tick(app, 20)
    assert [(e.trigger, e.outcome) for e in events(app)] == [("dispute", "moved"), ("original_sla", "recorded")]
    assert standing(app).level == 2


def test_waiting_for_the_citizen_is_no_missed_deadline(live):
    _, app = live
    leak(app)
    repaired(app)
    tick(app, 24 * 30)
    assert moves(app) == [] and case(app).status == "PROVISIONALLY_CLOSED"


def test_a_long_jump_moves_one_level_only(live):
    _, app = live
    leak(app)
    tick(app, 24 * 60)
    assert standing(app).level == 2 and utc(standing(app).due_at) > app.state.clock.now()


def test_without_a_senior_officer_a_person_is_asked(live):
    _, app = live
    leak(app)
    d = app.state.rules.base
    app.state.rules.base = app.state.domain = d.model_copy(update={"officers": {k: o for k, o in d.officers.items() if o.level < 3}})
    tick(app, 73)
    tick(app, 49)
    assert standing(app).level == 2 and standing(app).human_at and case(app).officer_id == BOSS


def test_a_confidential_case_stays_in_its_department(live):
    _, app = live
    leak(app, category_id="C017", officer="D017-O2", priority="CRITICAL")
    tick(app, 25)
    assert case(app).department_id == "D017" and moves(app) == [("original_sla", 2, "D017-O1")]


def test_the_hours_of_the_policy_in_force_count(live):
    c, app = live
    for v in ("V2", "V3", "V4"):
        assert send(c, "apply", int(v[1]), files(v)).status_code == 200
    hours = app.state.rules.current().rule("C003", "Nanded").escalation_hours
    assert hours
    leak(app)
    repaired(app)
    dispute(c)
    assert utc(standing(app).due_at) == START + timedelta(hours=hours[0])
    e = events(app)[-1]
    assert e.policy_version == 4 and e.hours == hours[0]


def test_a_later_policy_leaves_dates_already_given(live):
    c, app = live
    leak(app)
    repaired(app)
    dispute(c)
    due, original = standing(app).due_at, case(app).due_at
    assert send(c, "apply", 2, files("V2")).status_code == 200
    assert standing(app).due_at == due and case(app).due_at == original and events(app)[-1].new_due_at == due


def test_the_deadline_is_missed_to_the_second_also_around_midnight_in_india(live):
    _, app = live
    start = START.replace(hour=18, minute=29)  # 23:59 in India
    leak(app, submitted=start, clock=start)
    tick(app, 72)
    assert moves(app) == []
    app.state.clock.advance(timedelta(seconds=1))
    tick(app)
    assert len(moves(app)) == 1


def test_everything_stays_in_the_history_and_the_ledger_holds(live):
    c, app = live
    leak(app)
    repaired(app)
    dispute(c)
    tick(app, 49)
    tick(app, 25)
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok
    said = [json.loads(e.record_json) for e in rows(app, LedgerEntry)]
    assert [r["actor"] for r in said if r["decision"] in ("OWNER_ESCALATED", "HUMAN_INTERVENTION_REQUIRED")] == ["AI_SYSTEM"] * 3
    notes = [e.note for e in rows(app, StatusEvent, grievance_id=GID)]
    assert sum("level" in n for n in notes) == 3 and "submitted" in notes
    v = c.get(f"/api/grievances/{GID}/escalation").json()
    assert [o["officer_id"] for o in v["owners"]] == [DUTY, BOSS, SENIOR] and v["human_intervention"]["since"]
    assert v["violations"] == 2 + sum(e.trigger in ("original_sla", "rework_sla") for e in events(app))
    kinds = [d["kind"] for d in v["deadlines"]]
    assert kinds.count("original") == 1 and kinds.count("rework") == 1 and kinds.count("escalation") == 2


def test_the_citizen_sees_the_stage_but_no_scores(live):
    from tests.auth import ANON
    c, app = live
    leak(app)
    repaired(app)
    dispute(c)
    v = c.get(f"/api/grievances/{GID}", headers=ANON).json()
    assert v["stage"] == {"level": "supervisor", "reopened": 1, "escalated": 1, "expected_by": v["stage"]["expected_by"], "times": v["stage"]["times"]}
    assert v["stage"]["expected_by"] and v["priority"] is None and "score" not in json.dumps(v["stage"])
    assert c.get(f"/api/grievances/{GID}/escalation", headers=ANON).status_code == 401
    citizen = [m for m in rows(app, __import__("app.db.models", fromlist=["OutboxMessage"]).OutboxMessage, grievance_id=GID) if m.recipient_ref.startswith("citizen:")]
    assert [m.template for m in citizen].count("citizen_reopened_higher") == 1


def test_an_ordinary_officer_does_not_get_the_list_of_escalations(live):
    c, app = live
    leak(app)
    repaired(app)
    dispute(c)
    assert [r["grievance_id"] for r in c.get("/api/escalations", headers=auth("D001-O1")).json()["cases"]] == [GID]
    for path in ("/api/escalations", f"/api/grievances/{GID}/escalation"):
        assert c.get(path, headers=auth("D002-O2")).status_code == 403


@pytest.mark.parametrize("q,found", [("department=D002", 1), ("department=D001", 0), ("taluka=Nanded", 1), ("taluka=Loha", 0), ("officer=D002-O1", 1), ("level=2", 1),
                                     ("level=3", 0), ("severity=HIGH", 1), ("severity=LOW", 0), ("bucket=disputed", 1), ("bucket=human", 0)])
def test_the_list_can_be_filtered(live, q, found):
    c, app = live
    leak(app)
    repaired(app)
    dispute(c)
    v = c.get(f"/api/escalations?{q}").json()
    assert len(v["cases"]) == found and v["counts"]["disputed"] >= found
    if found:
        r = v["cases"][0]
        assert r["level"] == 2 and r["score"] == scores(app)[-1].score and r["officer_id"] == BOSS and set(r["components"]) == set(v["weights"])


def test_the_trends_count_what_was_recorded(live):
    c, app = live
    leak(app)
    tick(app, 73)
    v = c.get("/api/escalations/trends?days=14").json()
    assert sum(d["breaches"] for d in v["days"]) == 1 and len(v["days"]) == 14
    assert v["days"][-1]["average_score"] == scores(app)[-1].score


def test_a_case_goes_up_one_level_at_a_time_and_stays_in_its_department(live):
    from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
    cat = live[1].state.domain.rule("C003", "Nanded")
    act = ProposedAction(kind=ActionKind.ESCALATE, actor="AI_SYSTEM", grievance_id="x", confidence=1.0, target_id="y")
    ok = lambda step, same: evaluate(act, PolicyContext(category=cat, status="ASSIGNED", escalation_step=step, escalation_same_department=same)).allowed  # noqa: E731
    assert ok(1, True) and not ok(2, True) and not ok(1, False) and not ok(0, True) and not ok(None, True)


def test_the_policy_hands_a_raised_case_to_the_same_level_of_the_new_department(live):
    c, app = live
    leak(app, category_id="C001", officer="D001-O2")
    repaired(app)
    dispute(c)
    assert case(app).officer_id == "D001-O1" and send(c, "apply", 2, files("V2")).status_code == 200
    g = case(app)
    assert (g.department_id, g.officer_id, g.escalation_level, standing(app).owner_id) == ("D021", "D021-O1", 2, "D021-O1")
    tick(app, 49)
    assert case(app).officer_id == "D021-S1"
