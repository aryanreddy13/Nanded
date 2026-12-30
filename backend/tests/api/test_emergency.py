"""Emergencies: the alert goes out at once, with what is known, and nothing personal stays behind."""
import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Draft, EmergencyAlert, LedgerEntry
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM
from app.main import create_app
from app.notify.emergency import Mailer, get_mailer, is_emergency, needs_help_now
from app.voice.factory import VoiceBundle
from app.voice.fake import FakeSTT, FakeTTS, FakeTranslator

TO = {"ambulance": "a@test.invalid", "police": "p@test.invalid"}


@pytest.fixture
def app(tmp_path):
    english = IntakeDraftLLM(category_id="C001", description="x", taluka=None, confidence=0.9, language="mr", english_text="My father is not breathing")
    a = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'e.db'}", hmac_secret="t", llm_provider="fake"), seed=True,
                   llm=FakeLLM({IntakeDraftLLM: [english] * 5}))
    with TestClient(a) as c:
        c.mails, c.status = [], 200

        def handler(req: httpx.Request) -> httpx.Response:
            c.mails.append({**json.loads(req.content), "key": req.headers["Idempotency-Key"], "auth": req.headers["Authorization"]})
            return httpx.Response(c.status, json={"id": "1"})

        a.state.mailer = Mailer("k", "x@test.invalid", TO, transport=httpx.MockTransport(handler))
        a.state.voice = VoiceBundle(stt=FakeSTT(), translator=FakeTranslator(), tts=FakeTTS())
        yield c


def say(c, text, **kw):
    return c.post("/api/intake/draft", json={"session_id": "s", "text": text, "language": "en", **kw}).json()


@pytest.mark.parametrize("text", ["heart attack bro", "HEART  ATTACK", "हार्ट अटॅक सारखा वाटतंय", "मेरे सीने में दर्द है", "my father can\u2019t breathe", "घराला आग लागली आहे",
                                  "i want to suicide", "I want to kill myself", "मला आत्महत्या करायची आहे", "मैं आत्महत्या करना चाहता हूं", "there is a fire here", "he is bleeding",
                                  "accident near the bus stand", "I got a threat", "मुझे धमकी मिली है", "अपघात, लवकर या"])
def test_an_emergency_is_recognised(text):
    assert is_emergency(text)


@pytest.mark.parametrize("text", ["this pothole causes accidents", "paint is peeling", "no water for three days", "the fire station is closed", "विभागाकडे तक्रार आहे",
                                  "सड़क के आगे गड्ढा है", "this road may cause an accident", "accident prone road", "the fire brigade road is broken", "painting of the school"])
def test_ordinary_complaints_do_not_call_the_ambulance(text):
    assert not is_emergency(text) and not needs_help_now(text)


def test_the_alert_goes_to_both_services_with_what_is_known(app, caplog):
    caplog.set_level(logging.DEBUG)
    d = say(app, "heart attack bro", lat=18.961234, lon=77.141234, accuracy_m=12.4)
    assert d["help"] == {"state": "sent", "sent_to": ["ambulance", "police"], "has_location": True}
    assert sorted(m["to"][0] for m in app.mails) == sorted(TO.values()) and app.mails[0]["auth"] == "Bearer k"
    text = app.mails[0]["text"]
    assert "heart attack bro" in text and "18.961234,77.141234" in text and "12 m" in text and "Loha" in text
    assert d["missing_details"] == [] and "category_options" in d and d["category_options"] == []
    with Session(app.app.state.engine) as db:
        kept = str([x.model_dump() for m in (Draft, EmergencyAlert, LedgerEntry) for x in db.exec(select(m)) if "18.96" in str(x.model_dump())])
        assert any("ALERT_SENT" in str(x.model_dump()) for x in db.exec(select(LedgerEntry)))
    assert kept == "[]" and "18.96" not in caplog.text  # RULE-6


def test_name_number_and_location_follow_as_an_update(app):
    d = say(app, "heart attack")
    r = app.post("/api/emergency", json={"session_id": "s", "draft_id": d["draft_id"], "lat": 19.12, "lon": 72.85, "name": "Asha\nBcc: x", "phone": "+91 98765 43210"})
    assert r.json()["state"] == "sent"
    m = app.mails[-1]
    assert m["subject"].startswith("UPDATE") and "Andheri" in m["subject"] and "9876543210" in m["text"] and "Name: Asha Bcc: x\n" in m["text"]
    with Session(app.app.state.engine) as db:
        assert "9876543210" not in str([x.model_dump() for m in (Draft, EmergencyAlert, LedgerEntry) for x in db.exec(select(m))])


def test_every_emergency_alerts_by_itself_and_asks_nothing(app):
    d = say(app, "i want to suicide", lat=19.15, lon=77.31)
    assert d["help"]["state"] == "sent" and len(app.mails) == 2
    assert d["missing_details"] == [] and d["questions"] == []


def test_an_emergency_word_alerts_at_once_and_the_complaint_is_still_sorted(app):
    d = say(app, "he is bleeding from broken glass on the road")
    assert d["help"]["state"] == "sent" and len(app.mails) == 2 and "bleeding" in app.mails[0]["text"]
    assert d["category_suggestion"]["category_id"] == "C001"


def test_one_alert_per_conversation_however_often_it_is_said(app):
    d = say(app, "heart attack")
    again = say(app, "heart attack please", draft_id=d["draft_id"])
    assert len(app.mails) == 2 and again["help"]["state"] == "sent"


def test_words_only_clear_in_translation_also_bring_help(app):
    d = say(app, "बाबांना काहीतरी होतंय बघा", language="mr")
    assert d["help"]["state"] == "sent" and d["emergency_banner"] and "not breathing" in app.mails[0]["text"]


def test_a_refused_or_missing_mail_service_is_never_called_sent(app):
    app.status = 403
    d = say(app, "heart attack")
    assert d["help"]["state"] == "failed" and "108" in d["reply_text"] and "sent an alert" not in d["reply_text"] and len(app.mails) == 2
    app.app.state.mailer = None
    other = app.post("/api/intake/draft", json={"session_id": "s2", "text": "heart attack"}).json()
    assert other["help"]["state"] == "off" and other["emergency_banner"]


def test_a_server_error_is_tried_again_without_sending_twice(app):
    app.status = 500
    say(app, "heart attack")
    assert len(app.mails) == 4 and len({m["key"] for m in app.mails}) == 2


def test_alerts_are_limited_and_need_an_emergency(app):
    d = say(app, "heart attack")
    for _ in range(6):
        r = app.post("/api/emergency", json={"session_id": "s", "draft_id": d["draft_id"]})
    assert r.json()["state"] == "sent" and len(app.mails) == 8  # 4 rounds for 2 services
    calm = app.post("/api/intake/draft", json={"session_id": "s3", "text": "potholes", "language": "en"}).json()
    app.app.state.llm._responses[IntakeDraftLLM] = [IntakeDraftLLM(category_id="C001", description="x", confidence=0.9, english_text="potholes")]
    calm = app.post("/api/intake/draft", json={"session_id": "s4", "text": "potholes", "language": "en"}).json()
    assert app.post("/api/emergency", json={"session_id": "s4", "draft_id": calm["draft_id"]}).status_code == 409
    assert app.post("/api/emergency", json={"session_id": "x", "draft_id": d["draft_id"]}).status_code == 404


def test_a_call_brings_help_too_and_the_case_can_still_be_registered(app):
    call = app.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "en"}).json()
    r = app.post(f"/api/ivr/callback/{call['session_id']}/turn", data={"text": "my wife had a heart attack", "language": "en"}).json()
    assert r["help"]["state"] == "sent" and r["emergency"] and len(app.mails) == 2
    done = app.post(f"/api/ivr/callback/{call['session_id']}/turn", data={"confirm": "true", "not_listed": "true"}).json()
    assert done["submitted"]


def test_alerts_stay_off_without_a_key_or_with_example_addresses():
    base = dict(database_url="sqlite://", hmac_secret="t", llm_provider="fake")
    assert get_mailer(Settings(**base, emergency_police_email="p@police.gov")) is None
    assert get_mailer(Settings(**base, resend_api_key="k", emergency_police_email="demo@demo.invalid")) is None
    assert list(get_mailer(Settings(**base, resend_api_key="k", emergency_police_email="p@police.gov")).to) == ["police"]


def test_one_tap_sos_works_without_draft_and_supports_update_photo_and_single_unthrottled_cancel(app):
    from tests.api.test_photo_api import real_jpeg

    # Works without draft_id, with or without location
    r = app.post("/api/emergency/sos", json={"session_id": "sos-1", "language": "en", "lat": 19.16, "lon": 77.31, "accuracy_m": 18.0})
    assert r.status_code == 200
    body = r.json()
    assert body["state"] == "sent" and body["has_location"] is True and body["alert_id"] is not None
    assert len(app.mails) == 2 and "19.160000,77.310000" in app.mails[0]["text"]

    # Optional post-send update with type, name, phone and live photo (email attachment only, never stored in DB)
    u = app.post(
        "/api/emergency/sos/update",
        data={"session_id": "sos-1", "alert_id": str(body["alert_id"]), "sos_type": "Fire", "name": "Ravi", "phone": "9876543210"},
        files={"photo": ("sos.jpg", real_jpeg(), "image/jpeg")},
    )
    assert u.status_code == 200 and u.json()["state"] == "sent"
    assert "Type: Fire" in app.mails[-1]["text"] and len(app.mails[-1]["attachments"]) == 1

    # Exhaust PER_SESSION=4 rate limit on updates, then verify "Sent by mistake" cancel still succeeds
    for _ in range(4):
        app.post("/api/emergency/sos/update", json={"session_id": "sos-1", "sos_type": "Fire"})
    c1 = app.post("/api/emergency/sos/cancel", json={"session_id": "sos-1", "alert_id": body["alert_id"]})
    assert c1.status_code == 200 and c1.json()["state"] == "cancelled" and c1.json()["cancelled"] is True
    assert "SENT BY MISTAKE" in app.mails[-1]["text"]

    # Second cancel on the same sent alert is rejected (one cancellation per sent alert) and record stays
    c2 = app.post("/api/emergency/sos/cancel", json={"session_id": "sos-1", "alert_id": body["alert_id"]})
    assert c2.status_code == 409
    with Session(app.app.state.engine) as db:
        rows = db.exec(select(EmergencyAlert).where(EmergencyAlert.session_id == "sos-1")).all()
        assert len(rows) >= 3 and any(x.cancelled for x in rows)
        assert "9876543210" not in str([x.model_dump() for x in rows]) and "19.16" not in str([x.model_dump() for x in rows])

    # Works without location too; when mailer is off returns state="off"
    r_noloc = app.post("/api/emergency/sos", json={"session_id": "sos-2", "language": "hi"})
    assert r_noloc.status_code == 200 and r_noloc.json()["state"] == "sent" and r_noloc.json()["has_location"] is False
    app.app.state.mailer = None
    r_off = app.post("/api/emergency/sos", json={"session_id": "sos-3", "language": "en"})
    assert r_off.status_code == 200 and r_off.json()["state"] == "off"


def test_the_chat_helper_alerts_by_itself_once_and_says_what_came_of_it(app):
    ask = lambda text, sid="chat": app.post("/api/sevak/chat", json={"session_id": sid, "message": text, "language": "en"}).json()  # noqa: E731
    first = ask("i want to suicide, 9876543210")
    assert first["emergency"] and "alert has been sent" in first["reply"] and "108" in first["reply"] and len(app.mails) == 2
    assert "9876543210" not in app.mails[0]["text"]  # redacted like every other message
    assert "alert has been sent" in ask("there is a fire here")["reply"] and len(app.mails) == 2
    app.app.state.mailer = None
    off = ask("heart attack", "other")
    assert off["emergency"] and "could not be sent" in off["reply"] and "112" in off["reply"]
