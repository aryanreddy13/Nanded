"""New complaints under a changed policy: asked at once, in words or in a form, and never held up in an emergency."""
import json

import pytest

from app.config import Settings
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM
from app.main import create_app
from app.rules import questions
from tests.auth import staff_client
from tests.rules.helpers import case, files, send


def reader(system, user):
    return IntakeDraftLLM(category_id="C001", description=user[-200:], taluka="Nanded", locality=None, urgency="medium", language="en",
                          confidence=0.95, summary_en="pothole", sentiment="calm")


@pytest.fixture
def intake(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'q.db'}", hmac_secret="t", llm_provider="fake"), seed=True, llm=FakeLLM({IntakeDraftLLM: reader}))
    with staff_client(app) as c:
        app.state.rules.base = app.state.domain = app.state.domain.model_copy(update={"questions_off": ()})  # how questions work, whichever are turned off
        yield c, app


def test_questions_that_are_turned_off_are_never_asked(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'off.db'}", hmac_secret="t", llm_provider="fake"), seed=True, llm=FakeLLM({IntakeDraftLLM: reader}))
    with staff_client(app) as c:
        for v in (2, 3):
            send(c, "apply", v, files(f"V{v}"))
        d = agreed(c)
        assert [q["id"] for q in d["questions"]] == ["landmark"]  # the update also names access_blocked
        d = draft(c, "Opposite the bus stand", draft_id=d["draft_id"])
        assert d["ready_to_confirm"] and submit(c, d).status_code == 201


def draft(c, text="There is a big pothole on the main road in Nanded", **more):
    r = c.post("/api/intake/draft", json={"session_id": "s", "language": "en", "text": text, **more})
    assert r.status_code == 200, r.text
    return r.json()


def agreed(c):
    """A draft whose category guess is confirmed, as far as the old rules need."""
    d = draft(c)
    return draft(c, "yes", draft_id=d["draft_id"]) if d.get("category_guess") else d


def submit(c, d):
    return c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": "9876543210"})


def test_a_new_complaint_follows_the_update_at_once(intake):
    c, app = intake
    assert agreed(c)["questions"] == []
    send(c, "apply", 2, files("V2"))
    d = agreed(c)
    assert [q["id"] for q in d["questions"]] == ["landmark"] and not d["ready_to_confirm"]
    assert set(d["questions"][0]["prompt"]) == {"en", "hi", "mr"} and "landmark" in d["reply_text"].lower()
    assert submit(c, d).status_code == 409
    before = d["description"]
    d = draft(c, "Opposite the bus stand", draft_id=d["draft_id"])
    assert d["ready_to_confirm"] and d["description"] == before  # the answer is no part of the complaint
    r = submit(c, d)
    assert r.status_code == 201, r.text
    g = case(app, r.json()["grievance_id"])
    assert (g.department_id, (g.due_at - g.submitted_at).days, g.policy_version, json.loads(g.answers_json)) == ("D021", 4, 2, {"landmark": "Opposite the bus stand"})


def test_a_form_answers_all_questions_and_says_which_are_wrong(intake):
    c, _ = intake
    for v in (2, 3, 4):
        send(c, "apply", v, files(f"V{v}"))
    d = agreed(c)
    assert [q["id"] for q in d["questions"]] == ["landmark", "access_blocked", "days_seen"]
    url, body = "/api/intake/answers", {"session_id": "s", "draft_id": d["draft_id"], "language": "en"}
    high = next(q["high"] for q in d["questions"] if q["id"] == "days_seen")
    bad = c.post(url, json={**body, "answers": {"landmark": "School", "access_blocked": "yes", "days_seen": high + 1}})
    assert bad.status_code == 422 and bad.json()["detail"]["fields"] == ["access_blocked", "days_seen"]
    ok = c.post(url, json={**body, "answers": {"landmark": "School", "access_blocked": False, "days_seen": 3}}).json()
    assert ok["ready_to_confirm"] and ok["questions"] == [] and submit(c, d).status_code == 201
    assert c.post(url, json={**body, "session_id": "other", "answers": {}}).status_code in (403, 404)


def test_no_to_a_question_is_an_answer_and_not_a_wrong_category(intake):
    c, _ = intake
    for v in (2, 3):
        send(c, "apply", v, files(f"V{v}"))
    d = draft(c, "Near the school", draft_id=agreed(c)["draft_id"])
    assert [q["id"] for q in d["questions"]] == ["access_blocked"]
    d = draft(c, "no", draft_id=d["draft_id"])
    assert d["ready_to_confirm"] and d["category_suggestion"]["category_id"] == "C001"
    changed = draft(c, "not this category", draft_id=d["draft_id"])
    assert changed["category_suggestion"] is None and changed["questions"] == []  # an officer chooses, or the citizen from the list


def test_an_update_between_draft_and_submission_asks_and_loses_nothing(intake):
    c, app = intake
    d = agreed(c)
    assert d["ready_to_confirm"]
    send(c, "apply", 2, files("V2"))
    r = submit(c, d)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "questions"
    now = c.post("/api/intake/answers", json={"session_id": "s", "draft_id": d["draft_id"], "language": "mr", "answers": {}}).json()
    assert [q["id"] for q in now["questions"]] == ["landmark"] and now["description"] == d["description"]
    c.post("/api/intake/answers", json={"session_id": "s", "draft_id": d["draft_id"], "language": "mr", "answers": {"landmark": "Clock tower"}})
    assert submit(c, d).status_code == 201


def test_an_emergency_is_never_held_up(intake):
    c, _ = intake
    send(c, "apply", 2, files("V2"))
    d = draft(c, "My father has a heart attack, he is not breathing, Nanded")
    assert d["emergency"] and d["questions"] == []


def test_an_answer_nobody_understands_does_not_block_the_complaint(intake):
    c, app = intake
    for v in (2, 3):
        send(c, "apply", v, files(f"V{v}"))
    d = draft(c, "Near the school", draft_id=agreed(c)["draft_id"])
    for _ in range(2):
        d = draft(c, "I cannot say", draft_id=d["draft_id"])
    assert d["ready_to_confirm"]
    gid = submit(c, d).json()["grievance_id"]
    assert [q["id"] for q in c.get(f"/api/grievances/{gid}").json()["questions"]] == ["access_blocked"]  # asked again on the tracking page


@pytest.mark.parametrize("field,text,value", [
    ("access_blocked", "हो", True), ("access_blocked", "no", False), ("days_seen", "about ५ days", 5), ("days_seen", "5 or 6", None),
    ("days_seen", "-3", None), ("impact", "पूर्ण रस्त्यावर", "street"), ("impact", "street or area", None), ("landmark", "  ", None)])
def test_spoken_answers(live, field, text, value):
    c, app = live
    for v in (2, 3, 4):
        send(c, "apply", v, files(f"V{v}"))
    d = app.state.rules.current()
    from app.agents.nodes.intake import said
    assert questions.heard(d, d.fields[field], text, lambda x: said(x, "yes_words"), lambda x: said(x, "no_words")) == value
