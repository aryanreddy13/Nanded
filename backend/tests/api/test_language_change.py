"""The citizen changes the language halfway: everything shown is available in the new one."""
import re

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import Settings
from app.db.models import Draft
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM, TranslatedLinesLLM
from app.main import create_app
from app.voice.base import VoiceError
from app.voice.factory import VoiceBundle
from app.voice.fake import FakeSTT, FakeTTS, FakeTranslator

LATIN, DEVANAGARI = re.compile(r"[A-Za-z]{3,}"), re.compile(r"[\u0900-\u097f]")


def intake(**kw):
    return IntakeDraftLLM(**{**dict(category_id="C001", description="x", taluka=None, locality=None, language="mr", confidence=0.9), **kw})


@pytest.fixture
def start(tmp_path):
    clients = []

    def _start(drafts, translated=(), stt=None):
        fake = FakeLLM({IntakeDraftLLM: list(drafts), TranslatedLinesLLM: [TranslatedLinesLLM(lines=x) for x in translated]})
        app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'l.db'}", hmac_secret="t", llm_provider="fake"), seed=True, llm=fake,
                         )
        c = TestClient(app)
        c.__enter__()
        app.state.voice = VoiceBundle(stt=stt or FakeSTT(), translator=FakeTranslator(), tts=FakeTTS())
        clients.append(c)
        return c

    yield _start
    for c in clients:
        c.__exit__(None, None, None)


def say(c, text, lang, **kw):
    return c.post("/api/intake/draft", json={"session_id": "s", "text": text, "language": lang, **kw}).json()


def change(c, lang, **kw):
    return c.post("/api/intake/language", json={"session_id": "s", "language": lang, **kw})


def test_the_whole_conversation_is_given_in_the_new_language(start):
    c = start([intake(confidence=0.3)], [["I feel a heart attack, there are potholes"]])
    d = say(c, "हृदयविकार आहे, खड्डे आहेत", "mr")
    assert d["category_guess"] and d["emergency_banner"]
    r = change(c, "en", draft_id=d["draft_id"], refs=[d["reply_ref"], "photo_unsure", "nonsense", "reply:99"]).json()
    shown = r["draft"]
    assert not DEVANAGARI.search(" ".join([shown["reply_text"], shown["emergency_banner"], shown["category_guess"]["label"]]))
    assert set(r["replies"]) == {d["reply_ref"], "photo_unsure"}
    assert r["replies"][d["reply_ref"]]["text"] == shown["reply_text"]
    assert r["words"]["हृदयविकार आहे, खड्डे आहेत"] == "I feel a heart attack, there are potholes"
    assert DEVANAGARI.search(change(c, "mr").json()["labels"]["C001"]) and not DEVANAGARI.search(r["labels"]["C001"])
    assert c.get(r["replies"][d["reply_ref"]]["audio_url"]).status_code == 200
    assert "raw_text" not in shown and "urgency" not in shown and "replies" not in shown


def test_place_options_and_the_place_change_language_too(start):
    c = start([intake()])
    d = say(c, "potholes on our road", "en", lat=18.96, lon=77.14)
    assert d["place_text"] == "Loha, Nanded"
    shown = change(c, "mr", draft_id=d["draft_id"]).json()["draft"]
    assert "लोहा" in shown["place_text"] and "नांदेड" in shown["place_text"]
    assert DEVANAGARI.search(shown["taluka_options"][0]["label"]) and DEVANAGARI.search(shown["category_suggestion"]["label"])


def test_the_complaint_itself_is_not_changed_and_words_are_translated_once(start):
    c = start([intake()], [["There are potholes, call [PHONE]"]])
    said = "खड्डे आहेत, 9876543210 वर फोन करा"
    d = say(c, said, "mr")
    first, again = (change(c, "en", draft_id=d["draft_id"]).json() for _ in range(2))
    assert first["words"][said] == first["words"][d["description"]] == "There are potholes, call [PHONE]"
    assert again["words"] == first["words"]
    llm = c.app.state.llm
    sent = [str(x) for x in llm.calls if "Translate" in str(x)]
    assert len(sent) == 1 and "9876543210" not in sent[0]  # RULE-6
    with Session(c.app.state.engine) as db:
        row = db.get(Draft, d["draft_id"])
        assert row.language == "mr" and "खड्डे" in row.payload_json


def test_without_the_model_the_words_stay_and_the_rest_changes(start):
    c = start([intake()])
    d = say(c, "रस्त्यावर मोठे खड्डे आहेत", "mr")
    r = change(c, "en", draft_id=d["draft_id"])
    assert r.status_code == 200 and r.json()["words"] == {} and not DEVANAGARI.search(r.json()["draft"]["reply_text"])


def test_another_persons_draft_is_not_shown(start):
    c = start([intake()])
    d = say(c, "रस्त्यावर मोठे खड्डे आहेत", "mr")
    assert c.post("/api/intake/language", json={"session_id": "other", "language": "en", "draft_id": d["draft_id"]}).status_code == 404


def test_a_recording_that_cannot_be_understood_loses_nothing(start):
    c = start([intake()], stt=FakeSTT(raise_error=VoiceError("x")))
    d = say(c, "potholes on our road", "en")
    r = c.post("/api/intake/draft", data={"session_id": "s", "language": "en", "draft_id": d["draft_id"]}, files={"audio": ("a.wav", b"x")}).json()
    assert r["draft_id"] == d["draft_id"] and r["description"] == "potholes on our road" and r["reply_ref"] == "stt_unavailable"
    fresh = c.post("/api/intake/draft", data={"session_id": "s", "language": "en"}, files={"audio": ("a.wav", b"x")}).json()
    assert fresh["draft_id"] == ""  # nothing to continue


def test_a_whole_call_is_given_in_the_new_language(start):
    c = start([intake()], [["Big potholes on the road"]])
    call = c.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "mr"}).json()
    turn = c.post(f"/api/ivr/callback/{call['session_id']}/turn", data={"text": "रस्त्यावर मोठे खड्डे आहेत", "language": "mr"}).json()
    r = c.post(f"/api/ivr/callback/{call['session_id']}/language", json={"language": "en", "refs": [call["reply_ref"], turn["reply_ref"]]}).json()
    assert set(r["replies"]) == {"welcome", turn["reply_ref"]} and r["words"][turn["transcript"]] == "Big potholes on the road"
    assert not any(DEVANAGARI.search(x["text"]) for x in r["replies"].values())
