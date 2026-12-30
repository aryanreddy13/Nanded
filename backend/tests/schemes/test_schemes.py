"""After a complaint is sent: a government scheme that may fit, its questions, and an answer. A suggestion, never a decision."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core import schemes
from app.db.models import Draft, LedgerEntry
from tests.auth import ANON
from tests.handover.helpers import PHONE, portal, reads

FLOOD = "Flood water damaged my house in Loha"
YES = {"natural_cause": True, "damaged": "house", "reported": True}


def sent(c, text=FLOOD, submit=True) -> dict:
    who = {"session_id": "s-1"}
    d = c.post("/api/intake/draft", json={**who, "text": text}, headers=ANON).json()
    who["draft_id"] = d["draft_id"]
    if submit:
        r = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": PHONE}, headers=ANON)
        assert r.status_code == 201, r.text
    return who


def offer(c, who):
    r = c.post("/api/schemes/suggest", json=who, headers=ANON)
    assert r.status_code == 200, r.text
    return r.json()["scheme"]


def ask(c, who, scheme="disaster_relief", **answers):
    return c.post("/api/schemes/check", json={**who, "scheme_id": scheme, "answers": answers}, headers=ANON)


def test_a_flood_complaint_gets_the_relief_scheme_with_questions_in_three_languages(tmp_path):
    with TestClient(portal(tmp_path, reads("C027", text=FLOOD))) as c:
        s = offer(c, sent(c))
    assert s["id"] == "disaster_relief" and s["label_kind"] == "recommendation"
    assert [q["id"] for q in s["questions"]] == ["natural_cause", "damaged", "reported"]
    for q in s["questions"]:
        assert all(q["prompt"][lang] for lang in ("en", "hi", "mr"))


def test_a_pothole_gets_no_scheme(tmp_path):
    with TestClient(portal(tmp_path, reads("C001"))) as c:
        assert offer(c, sent(c, "Potholes near Loha bus stand")) is None


def test_the_words_find_the_relief_scheme_even_in_a_sensitive_category(tmp_path):
    words = "my house is damaged under earthquake"
    with TestClient(portal(tmp_path, reads("C026", text=words))) as c:
        assert offer(c, sent(c, words, submit=False))["id"] == "disaster_relief"


def test_an_emergency_gets_no_scheme(tmp_path):
    with TestClient(portal(tmp_path, reads("C027", text=FLOOD))) as c:
        who = sent(c, submit=False)
        with Session(c.app.state.engine) as s:
            row = s.get(Draft, who["draft_id"])
            row.payload_json = json.dumps({**json.loads(row.payload_json), "emergency": True})
            s.add(row)
            s.commit()
        assert offer(c, who) is None


@pytest.mark.parametrize("answers,result", [
    (YES, "likely"), ({**YES, "natural_cause": False}, "unlikely"), ({**YES, "damaged": "other"}, "check"),
    ({"natural_cause": False, "damaged": "other", "reported": True}, "unlikely"),
])
def test_the_answers_give_the_final_answer(tmp_path, answers, result):
    with TestClient(portal(tmp_path, reads("C027", text=FLOOD))) as c:
        r = ask(c, sent(c), **answers)
    out = r.json()
    assert r.status_code == 200 and out["result"] == result
    assert bool(out["reasons"]) == (result != "likely")
    assert out["link"].startswith("https://") and out["apply"]["mr"] and out["documents"]


def test_missing_or_wrong_answers_are_refused_by_name(tmp_path):
    with TestClient(portal(tmp_path, reads("C027", text=FLOOD))) as c:
        r = ask(c, sent(c), natural_cause="yes", damaged="house")
    assert r.status_code == 422 and r.json()["detail"]["fields"] == ["natural_cause", "reported"]


def test_only_the_citizen_who_wrote_the_complaint_can_ask(tmp_path):
    with TestClient(portal(tmp_path, reads("C027", text=FLOOD))) as c:
        who = {**sent(c), "session_id": "somebody-else"}
        assert c.post("/api/schemes/suggest", json=who, headers=ANON).status_code == 404
        assert ask(c, who, **YES).status_code == 404


def test_the_ledger_has_the_suggestion_once_and_never_the_answers(tmp_path):
    with TestClient(portal(tmp_path, reads("C027", text=FLOOD))) as c:
        who = sent(c)
        offer(c, who), offer(c, who), ask(c, who, **YES)
        with Session(c.app.state.engine) as s:
            rows = [json.loads(e.record_json) for e in s.exec(select(LedgerEntry))]
            draft = s.get(Draft, who["draft_id"]).payload_json
    mine = [r for r in rows if r["tool"] == "scheme_suggestion"]
    assert [r["decision"] for r in mine] == ["SCHEME_SUGGESTED", "SCHEME_CHECKED"]
    assert all(r["actor"] == "AI_SYSTEM" for r in mine)
    assert "natural_cause" not in json.dumps(mine) + draft and "likely" not in json.dumps(mine)


def test_age_decides_between_two_pensions():
    s = schemes.load("district")["niradhar_pension"]
    base = {"group": True, "income_low": True, "resident_15": True}
    assert schemes.decide(s, {**base, "age": 64})["result"] == "likely"
    assert schemes.decide(s, {**base, "age": 65})["result"] == "check"


def test_a_scheme_that_has_ended_is_not_suggested():
    pick = lambda day: schemes.pick("district", "C009", "streetlight not working", sensitive=False, today=day)
    assert pick(date(2027, 3, 31)).id == "surya_ghar" and pick(date(2027, 4, 1)) is None


def test_a_portal_without_schemes_suggests_nothing():
    assert schemes.pick("college", "C001", "flood", sensitive=False, today=date(2026, 12, 31)) is None


@pytest.mark.parametrize("text", ["the floodlight is broken", "storm water drain is blocked"])
def test_words_match_whole_words_only(text):
    assert schemes.pick("district", "C008", text, sensitive=False, today=date(2026, 12, 31)) is None


def test_every_text_is_there_in_every_language():
    for s in schemes.load("district").values():
        for said in schemes.texts(s):
            assert set(said) == {"en", "hi", "mr"} and all(said.values()), s.id
