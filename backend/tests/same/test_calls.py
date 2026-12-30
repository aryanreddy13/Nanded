"""The phone line reads out a case about the same problem and understands "same", "I need help" and "different"."""
import pytest

from fastapi.testclient import TestClient

from app.core.same_problem import spoken_choice
from tests.auth import ANON, auth
from tests.same.helpers import FIRST, audits, case, count, phone, portal, public, send
from tests.same.test_same_citizen import reading

TEXT = "Potholes on the main road of Loha"


@pytest.fixture
def main(tmp_path):
    app = portal(tmp_path, reading, audits())
    with TestClient(app, headers=auth("SUPERVISOR")) as c:
        yield c, app, send(c).json()["grievance_id"]


def ring(c, tel):
    sid = c.post("/api/ivr/missed-call", json={"phone": tel, "language": "en"}, headers=ANON).json()["session_id"]

    def say(text=None, **form):
        r = c.post(f"/api/ivr/callback/{sid}/turn", data={**({"text": text} if text else {}), "language": "en", **form}, headers=ANON)
        assert r.status_code == 200, r.text
        return r.json()
    say(TEXT)
    return sid, say


def test_the_match_is_read_out_and_same_joins(main):
    c, app, gid = main
    before = count(app)
    sid, say = ring(c, phone(1))
    asked = say(confirm="1")
    assert not asked["submitted"] and asked["same"]["grievance_id"] == gid and "1 person" in asked["reply_text"] and "Say same, I need help, or different" in asked["reply_text"]
    assert "same" in say("what do you mean")["reply_text"].lower() and count(app) == before  # asked again
    hindi = c.post(f"/api/ivr/callback/{sid}/language", json={"language": "hi"}, headers=ANON).json()
    assert "वही" in hindi["prompt"]
    done = say("Same")
    assert done["submitted"] and done["grievance_id"] == gid and done["people"] == 2 and gid in done["reply_text"]
    assert count(app) == before and public(c, gid)["people"] == 2


def test_i_need_help_makes_an_urgent_case_beside_it(main):
    c, app, gid = main
    _, say = ring(c, phone(1))
    say(confirm="1")
    done = say("I need help")
    own = case(app, done["grievance_id"])
    assert own.id != gid and (own.main_case_id, own.link_kind, own.emergency) == (gid, "help", True) and "112" in done["reply_text"]


def test_different_registers_the_complaint(main):
    c, app, gid = main
    _, say = ring(c, phone(1))
    say(confirm="1")
    done = say("different")
    assert done["submitted"] and done["grievance_id"] != gid and case(app, done["grievance_id"]).main_case_id is None and public(c, gid)["people"] == 1


def test_the_first_citizen_adds_to_their_own_case(main):
    c, app, gid = main
    before = count(app)
    _, say = ring(c, FIRST)
    assert say(confirm="1")["same"]["kind"] == "mine"
    done = say("same")
    assert done["grievance_id"] == gid and "added" in done["reply_text"] and count(app) == before and public(c, gid)["people"] == 1


@pytest.mark.parametrize("words,choice", [
    ("Same.", "same"), ("yes", "same"), ("not the same", "different"), ("I need help!", "help"), ("I don't need help, it is the same", "same"), ("it's different", "different"), ("no", "different"),
    ("वही समस्या है", "same"), ("मुझे मदद चाहिए", "help"), ("यह अलग है", "different"), ("तीच समस्या", "same"), ("मला मदत हवी", "help"), ("वेगळी समस्या आहे", "different"), ("the water is deep", None), ("", None),
])
def test_what_a_caller_may_answer(words, choice):
    assert spoken_choice(words) == choice
