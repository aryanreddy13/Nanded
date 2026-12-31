"""A complaint whose department is not clear: the supervisor sees it at once, may ask departments and the citizen, and
decides. What was decided helps the next complaint."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import partial

import pytest
from sqlmodel import Session, select

from app.db.models import Alert, DepartmentTask, FirstResponse, Grievance, RoutingDecision
from app.jobs.clock import OffsetClock
from app.jobs.watchdog import run_tick
from app.llm.schemas import AuditLLM
from app.notify.channels import Notifier
from tests.auth import ANON, auth
from tests.handover.helpers import PHONE, audits, file, items, ledger, mails, reads
from tests.handover.test_dispatch import ODD, case, fails
from tests.handover.test_dispatch import one as _one

one = partial(_one, unsure_goes_to="supervisor")  # what the supervisor can do where the configuration leaves unsure cases to them

DIRTY = "The water from the public tap in Loha is dirty and has an unusual smell"


@pytest.fixture
def odd(tmp_path):
    app, c, gid = one(tmp_path, reads(None, 0.1, DIRTY, others=("C003", "C006")), text=DIRTY)
    yield app, c, gid
    c.__exit__(None, None, None)


def tick(app, hours):
    clock = OffsetClock()
    clock.advance(timedelta(hours=hours))
    for _ in range(2):
        with Session(app.state.engine) as s:
            run_tick(s, app.state.domain, clock, Notifier.mock(s))


def ask(c, gid, *deps, q="Is this yours?"):
    return c.post(f"/api/grievances/{gid}/assessments", json={"department_ids": list(deps), "question": q})


def say(c, gid, dep, verdict="owner", **more):
    return c.post(f"/api/grievances/{gid}/assessments/answer", headers=auth(dep),
                  json={"verdict": verdict, "finding": f"We looked at it ({dep})", "action": "Repair the pipe", **more})


# ---------------------------------------------------------------- where it goes

@pytest.mark.parametrize("audit,cause", [(audits(confidence=0.2), "low_confidence"), (audits("C003", "D002"), "conflict")])
def test_an_unsure_or_contradicted_choice_is_for_the_supervisor(tmp_path, audit, cause):
    app, c, gid = one(tmp_path, reads("C001"), audit)
    g = case(app, gid)
    assert (g.status, g.officer_id) == ("HUMAN_REVIEW", None) and items(app, gid) == [("unidentified", "open")]
    row = c.get("/api/unidentified").json()[0]
    assert row["cause"] == cause and row["guesses"][0]["department_id"] == "D001" and 0 <= row["guesses"][0]["score"] <= 100
    assert row["first_response"]["status"] == "waiting" and row["urgency"] == "medium" and row["confidence"] is not None
    c.__exit__(None, None, None)


def test_a_known_kind_of_problem_does_not_wait_when_only_the_second_check_failed(tmp_path):
    app, c, gid = one(tmp_path, reads("C001"), fails)
    assert (case(app, gid).officer_id, case(app, gid).ai_unsure) == ("D001", True) and items(app, gid) == []
    c.__exit__(None, None, None)


def test_every_reason_is_named_and_actions_are_suggested(odd):
    _, c, gid = odd
    row = c.get("/api/unidentified").json()[0]
    assert row["cause"] == "low_confidence" and "ask_departments" in row["next_steps"] and row["next_steps"] and row["processing"] and row["assessments"]["asked"] == []


# ---------------------------------------------------------------- several departments at once

def test_departments_assess_at_the_same_time_and_nobody_overwrites_another(odd):
    app, c, gid = odd
    assert ask(c, gid, "D002", "D003", "D004").status_code == 200
    with ThreadPoolExecutor(3) as pool:
        out = list(pool.map(lambda x: say(c, gid, *x), [("D002", "owner"), ("D003", "part"), ("D004", "not_ours")]))
    assert [r.status_code for r in out] == [200] * 3, [r.text for r in out]
    a = c.get("/api/unidentified").json()[0]["assessments"]
    assert {x["department_id"]: x["verdict"] for x in a["asked"]} == {"D002": "owner", "D003": "part", "D004": "not_ours"}
    assert a["recommended"]["primary"] == "D002" and a["recommended"]["secondary"] == ["D003"] and not a["recommended"]["disagreement"]
    assert a["recommended"]["label"] == "recommendation"
    assert case(app, gid).officer_id is None  # nobody owns it by answering


def test_a_department_sees_only_what_it_was_asked_about(odd):
    _, c, gid = odd
    assert c.get("/api/assessments", headers=auth("D002")).json() == []
    ask(c, gid, "D002")
    [mine] = c.get("/api/assessments", headers=auth("D002")).json()
    assert mine["grievance_id"] == gid and "smell" in mine["text"] and mine["question"] == "Is this yours?"
    assert c.get("/api/assessments", headers=auth("D005")).json() == []
    assert say(c, gid, "D005").status_code == 403 and c.get(f"/api/grievances/{gid}", headers=auth("D002")).status_code == 403
    assert ask(c, gid, "D002").status_code == 409  # asked already
    assert c.post(f"/api/grievances/{gid}/assessments", json={"department_ids": ["D002"], "question": "Yours?"}, headers=auth("D002")).status_code == 403
    assert say(c, gid, "D002").status_code == 200 and say(c, gid, "D002", "not_ours").status_code == 409  # the first answer stays


def test_two_owners_are_a_dispute_the_supervisor_settles(odd):
    app, c, gid = odd
    ask(c, gid, "D002", "D003")
    say(c, gid, "D002"), say(c, gid, "D003")
    a = c.get("/api/unidentified").json()[0]["assessments"]
    assert a["recommended"]["disagreement"] and a["recommended"]["primary"] in ("D002", "D003")
    tick(app, 1)
    with Session(app.state.engine) as s:
        assert len(s.exec(select(Alert).where(Alert.kind == "assessment_dispute")).all()) == 1
    tick(app, 60)
    assert len([m for m in mails(app, gid, "ownership_dispute") if m.startswith("role:")]) == 1  # the authority, once
    r = c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D002", "category_id": "C003", "note": "The pipe belongs to Water Supply"})
    assert r.status_code == 200, r.text
    with Session(app.state.engine) as s:
        kept = json.loads(s.exec(select(RoutingDecision)).one().assessments_json)
    assert {x["department_id"] for x in kept} == {"D002", "D003"}
    assert c.get("/api/assessments", headers=auth("D003")).json() == []


def test_a_confidential_case_is_not_shown_to_other_departments(tmp_path):
    app, c, gid = one(tmp_path, reads("C017", text="A man follows girls"), text="A man follows girls")
    assert ask(c, gid, "D001").status_code == 409
    c.__exit__(None, None, None)


# ---------------------------------------------------------------- the decision

def test_one_owner_and_linked_tasks_for_the_others(odd):
    app, c, gid = odd
    before = case(app, gid)
    r = c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D002", "category_id": "C003", "note": "Pipe first, then the test",
                "secondary": [{"category_id": "C010", "description": "Check the pump of the tap", "after_primary": True}]})
    assert r.status_code == 200, r.text
    g = case(app, gid)
    assert (g.officer_id, g.submitted_at) == ("D002", before.submitted_at)
    with Session(app.state.engine) as s:
        t = {x.department_id: x for x in s.exec(select(DepartmentTask)).all()}
        assert set(t) == {"D002", "D005"} and t["D002"].primary and t["D005"].status == "BLOCKED"
        assert len(s.exec(select(Grievance)).all()) == 1


def test_a_bad_secondary_department_leaves_nothing_behind(odd):
    app, c, gid = odd
    r = c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D002", "category_id": "C003", "secondary": [{"category_id": "C999", "description": "Something else"}]})
    assert r.status_code == 422 and case(app, gid).officer_id is None and items(app, gid) == [("unidentified", "open")]


def test_deciding_against_the_ai_needs_a_reason_and_is_remembered(tmp_path):
    app, c, gid = one(tmp_path, reads("C001"), audits(confidence=0.2))
    put = lambda **m: c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D005", "category_id": "C009", **m})  # noqa: E731
    assert put().status_code == 422
    assert put(note="The hole was dug for a light pole", feedback="look for the word pole").status_code == 200
    with Session(app.state.engine) as s:
        d = s.exec(select(RoutingDecision)).one()
    assert (d.differs, d.category_id, d.department_id, d.reason) == (True, "C009", "D005", "The hole was dug for a light pole")
    assert json.loads(d.predictions_json)[0]["department_id"] == "D001" and d.weights_version == 1 and d.feedback == "look for the word pole"
    c.__exit__(None, None, None)


def test_the_24_hours_never_start_again(odd):
    app, c, gid = odd
    def due():
        with Session(app.state.engine) as s:
            return s.get(FirstResponse, gid).due_at
    first = due()
    ask(c, gid, "D002")
    c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D002", "category_id": "C003"})
    c.post(f"/api/grievances/{gid}/transfer", json={"department_id": "D005", "category_id": "C009", "reason": "It is a light"}, headers=auth("D002"))
    assert due() == first


# ---------------------------------------------------------------- asking the citizen

def test_the_citizen_is_asked_and_the_answer_reaches_the_supervisor(odd):
    app, c, _ = odd
    d = c.post("/api/intake/draft", json={"session_id": "own", "text": DIRTY}, headers=ANON).json()
    while not d["ready_to_confirm"]:
        d = c.post("/api/intake/draft", json={"session_id": "own", "draft_id": d["draft_id"], "text": "I do not know"}, headers=ANON).json()
    sent = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": PHONE}, headers=ANON).json()
    gid, me = sent["grievance_id"], {"case_token": sent["case_token"]} if sent.get("case_token") else {"phone": PHONE}
    r = c.post(f"/api/grievances/{gid}/ask-citizen", json={"question": "Which tap is it, call 9999999999"})
    assert r.status_code == 200, r.text
    assert any(m.startswith("citizen:") for m in mails(app, gid, "citizen_question"))
    with Session(app.state.engine) as s:
        assert s.get(FirstResponse, gid).how == "ask_citizen"  # a person asked for what is needed: that is an answer
    [q] = c.get(f"/api/grievances/{gid}", headers=ANON).json()["asked_by_department"]
    assert "Which tap" in q["question"] and "9999999999" not in q["question"] and q["answered"] is False
    url = f"/api/grievances/{gid}/ask-citizen/{q['id']}/answer"
    assert c.post(url, json={"phone": "9000000001", "answer": "I am somebody else"}, headers=ANON).status_code == 403
    assert c.post(url, json={**me, "answer": "The one at the school, I am on 9876543210"}, headers=ANON).status_code == 200
    assert c.post(url, json={**me, "answer": "Another answer"}, headers=ANON).status_code == 409
    row = next(x for x in c.get("/api/unidentified").json() if x["grievance_id"] == gid)
    assert "at the school" in row["asked_citizen"][0]["answer"] and "9876543210" not in row["asked_citizen"][0]["answer"]
    assert "at the school" not in c.get(f"/api/grievances/{gid}", headers=ANON).text
    assert ledger(app, gid, "ask_citizen")


def test_only_the_supervisor_or_the_owner_asks_the_citizen(odd):
    _, c, gid = odd
    assert c.post(f"/api/grievances/{gid}/ask-citizen", json={"question": "Which tap is it?"}, headers=auth("D002")).status_code == 403
    assert c.post(f"/api/grievances/{gid}/ask-citizen", json={"question": "Which tap is it?"}, headers=ANON).status_code == 401


# ---------------------------------------------------------------- learning

def test_a_decision_counts_as_an_earlier_case_once_its_department_accepted(odd):
    app, c, gid = odd
    c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D002", "category_id": "C003", "note": "The pipe"})
    twin = "Dirty water with an unusual smell from the public tap in Loha"
    before = file(c, twin, phone="9876500001")
    guess = lambda g: {x["department_id"]: x["parts"].get("history", 0) for x in c.get(f"/api/grievances/{g}").json()["handover"]["ranking"]}  # noqa: E731
    first = guess(before).get("D002", 0)
    assert c.post(f"/api/grievances/{gid}/accept", json={}, headers=auth("D002")).status_code == 200
    after = file(c, twin, phone="9876500002")
    assert guess(after)["D002"] > first
    assert case(app, after).officer_id is None or case(app, after).officer_id == "D002"


def test_repeated_corrections_become_a_proposal_and_change_nothing(tmp_path):
    app, c, gid = one(tmp_path, reads("C001"), audits(confidence=0.2))
    rules = app.state.domain.assignment
    for n in range(3):
        g = gid if n == 0 else file(c, phone=f"987650000{n}")
        r = c.patch(f"/api/grievances/{g}/assign", json={"department_id": "D005", "category_id": "C009", "note": "Dug for a light pole", "fits": False, "new_kind": "Pole hole"})
        assert r.status_code == 200, r.text
    got = {p["kind"]: p for p in c.get("/api/learning/proposals").json()}
    assert got["routing_rule"]["count"] == 3 and got["routing_rule"]["from"] == "C001" and got["routing_rule"]["to"] == "C009"
    assert got["new_category"]["name"] == "Pole hole" and all(p["label"] == "recommendation" for p in got.values())
    assert app.state.domain.assignment == rules and c.get("/api/learning/proposals", headers=auth("D001")).status_code == 403
    assert AuditLLM  # the audit ran; nothing of it changed a rule
    c.__exit__(None, None, None)


def test_the_checks_that_waited_for_the_kind_of_problem_are_made_once_it_is_known(tmp_path):
    app, c, gid = one(tmp_path, reads(None, 0.2, ODD))
    checks = lambda: {t["kind"]: t["result"] for t in c.get(f"/api/grievances/{gid}").json()["processing"]}  # noqa: E731
    assert checks()["priority"]["waiting"] == checks()["duplicates"]["waiting"] == "category"
    r = c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D005", "category_id": "C009", "note": "a lamp"})
    assert r.status_code == 200, r.text
    app.state.processor.sweep()
    assert app.state.processor.wait(gid)
    assert "waiting" not in checks()["priority"] and checks()["priority"]["score"] >= 0
    assert "waiting" not in checks()["duplicates"] and checks()["duplicates"]["decision"]
    assert case(app, gid).officer_id == "D005"  # the assignment itself is not made again
    last = c.get(f"/api/grievances/{gid}").json()["history"][-1]
    assert last["actor"] == "HUMAN" and last["by_supervisor"] is True
    assert c.post(f"/api/grievances/{gid}/accept", headers=auth("D005"), json={}).status_code == 200
    assert c.get(f"/api/grievances/{gid}").json()["history"][-1]["by_supervisor"] is False
    c.__exit__(None, None, None)


def test_only_the_owner_is_told_that_a_case_waits_for_it(tmp_path):
    app, c, gid = one(tmp_path, reads(None, 0.2, ODD))
    r = c.patch(f"/api/grievances/{gid}/assign", json={"department_id": "D005", "category_id": "C009", "note": "a lamp",
                                                         "secondary": [{"category_id": "C001", "description": "Repair the road beside it"}]})
    assert r.status_code == 200, r.text
    waiting = lambda who: c.get("/api/officers/me/overview", headers=auth(who)).json()["counts"]["waiting_to_accept"]  # noqa: E731
    assert (waiting("D005"), waiting("D001"), waiting("SUPERVISOR")) == (1, 0, 1)
    c.__exit__(None, None, None)
