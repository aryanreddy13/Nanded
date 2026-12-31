"""The WhatsApp service without WhatsApp: OpenWA is a stand-in, the backend a stand-in or the real app on a private database."""
import asyncio
import base64
import io
import json
import logging
import os
import shutil
import subprocess
import wave

import httpx
import pytest

from whatsapp_integration import messages, setup_openwa
from whatsapp_integration.app import create_whatsapp_app
from whatsapp_integration.config import WhatsAppSettings
from whatsapp_integration.flows import to_wav
from whatsapp_integration.openwa_client import OpenWAClient
from whatsapp_integration.security import (IdempotencyCache, SlidingWindowRateLimiter, hash_chat_id, is_sender_allowed, parse_allowed_numbers,
                                           sender_number, should_ignore_message, sign, signature_ok)
from whatsapp_integration.session_store import SessionStore

SECRET, KEY, SESSION = "webhook-secret-for-tests", "gateway-key-for-tests", "session-1"
PHONE = "9876543210"
CHAT = f"91{PHONE}@c.us"
LAT, LON = 19.138251, 77.320955


def draft(**more) -> dict:
    return {"draft_id": "d-1", "language": "en", "category_suggestion": {"category_id": "C001", "label": "Potholes", "confidence": 0.9}, "description": "big pothole",
            "location": {"taluka": "Nanded", "locality": "Station Road"}, "missing_details": [], "ready_to_confirm": True, "shield": False, "reply_text": "ok",
            "category_options": [], "questions": [], "emergency": False, **more}


ASK = dict(ready_to_confirm=False, missing_details=["taluka"], location={}, reply_text="Which taluka is this in?")


class World:
    """The service with both neighbours; `sent` is what the citizen reads."""

    def __init__(self, tmp_path, backend=None, **cfg):
        self.sent, self.calls, self.answers, self.n = [], [], {}, 0
        self.gateway_down = self.backend_down = False
        self.media = b""
        self.cfg = WhatsAppSettings(_env_file=None, **{
            "openwa_api_key": KEY, "openwa_session_id": SESSION, "openwa_webhook_secret": SECRET, "wa_allowed_numbers": PHONE,
            "wa_store_path": tmp_path / "wa_sessions.json", **cfg})
        self.app = create_whatsapp_app(self.cfg, backend or httpx.MockTransport(self._backend), httpx.MockTransport(self._gateway))

    def _backend(self, r: httpx.Request) -> httpx.Response:
        if self.backend_down:
            raise httpx.ConnectError("down")
        is_json = r.headers.get("content-type", "").startswith("application/json")
        self.calls.append((r.method, r.url.path, json.loads(r.content) if is_json and r.content else r.content))
        answer = self.answers.get(r.url.path, {"status": "ok"})
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

    def _gateway(self, r: httpx.Request) -> httpx.Response:
        if self.gateway_down:
            raise httpx.ConnectError("down")
        if r.url.path.endswith("/send-text"):
            assert r.headers["X-API-Key"] == KEY
            self.sent.append(json.loads(r.content))
        if r.url.path.endswith("/media"):
            return httpx.Response(200, content=self.media)
        return httpx.Response(200, json={"status": "ok"})

    def message(self, body="", **more) -> dict:
        self.n += 1
        return {"id": f"false_{CHAT}_{self.n}", "from": CHAT, "to": "me@c.us", "chatId": CHAT, "body": body, "type": "text", "timestamp": 1, "fromMe": False,
                "isGroup": False, "kind": "individual", **more}

    def run(self, *events, headers=None):
        """Posts each event as OpenWA does and waits for its answer. Returns the HTTP answers."""
        async def go():
            async with self.app.router.lifespan_context(self.app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(self.app), base_url="http://wa") as c:
                    out = []
                    for e in events:
                        e = self.message(e) if isinstance(e, str) else e
                        e = e if "event" in e else {"event": "message.received", "sessionId": SESSION, "idempotencyKey": e["id"], "data": e}
                        body = json.dumps(e).encode()
                        out.append(await c.post("/webhook/openwa", content=body, headers=headers or {"X-OpenWA-Signature": sign(body, SECRET), "X-OpenWA-Idempotency-Key": e.get("idempotencyKey", "")}))
                        while self.app.state.running:
                            await asyncio.wait(set(self.app.state.running))
                    return out
        return asyncio.run(go())

    def get(self, path):
        async def go():
            async with self.app.router.lifespan_context(self.app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(self.app), base_url="http://wa") as c:
                    return await c.get(path)
        return asyncio.run(go())

    def say(self, *texts) -> str:
        """What the last message was answered with."""
        self.run(*texts[:-1])
        before = len(self.sent)
        self.run(texts[-1])
        return "\n".join(s["text"] for s in self.sent[before:])

    def bodies(self, path) -> list:
        return [c[2] for c in self.calls if c[1] == path]

    def disk(self) -> str:
        p = self.cfg.wa_store_path
        return p.read_text(encoding="utf-8") if p.exists() else ""


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


def pin(w, lat=LAT, lon=LON):
    return w.message("/9j/thumbnail", type="location", location={"latitude": lat, "longitude": lon, "description": "Home", "address": "secret lane 5"})


# ---- health, signature, who is answered ----

def test_health_says_what_works_and_no_secret(w):
    out = w.get("/wa/health")
    assert out.json() == {"status": "ok", "backend_reachable": True, "openwa_reachable": True, "session_configured": True, "webhook_hmac_enabled": True, "allowlist_active": True, "allowlist_count": 1}
    assert not any(x in out.text for x in (SECRET, KEY, PHONE))
    w.gateway_down = w.backend_down = True
    out = w.get("/wa/health").json()
    assert (out["status"], out["backend_reachable"], out["openwa_reachable"]) == ("degraded", False, False)
    assert w.get("/").status_code == 404


def test_only_a_right_signature_is_accepted(w, tmp_path):
    body = b'{"event":"session.status"}'
    assert signature_ok(body, sign(body, SECRET), SECRET)
    assert not any(signature_ok(body, h, SECRET) for h in (None, "", "sha256=", "sha256=é", sign(body, "other"), sign(body + b" ", SECRET), sign(body, SECRET)[7:]))
    assert not signature_ok(body, sign(body, ""), "")
    for headers in ({"X-Nothing": "1"}, {"X-OpenWA-Signature": "sha256=" + "0" * 64}):
        assert w.run("1", headers=headers)[0].status_code == 401
    no_secret = World(tmp_path, openwa_webhook_secret="")
    assert no_secret.run("1", headers={"X-OpenWA-Signature": sign(b"", "")})[0].status_code == 401
    assert w.sent == [] and w.calls == []
    assert w.run({"event": "session.status", "sessionId": SESSION, "data": {"status": "ready"}})[0].status_code == 200


def test_a_body_that_is_no_event_or_too_large_is_refused(w, tmp_path):
    async def post(app, body):
        async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://wa") as c:
            return (await c.post("/webhook/openwa", content=body, headers={"X-OpenWA-Signature": sign(body, SECRET)})).status_code
    assert asyncio.run(post(w.app, b"no json")) == 400 and asyncio.run(post(w.app, b"[1]")) == 400
    assert asyncio.run(post(World(tmp_path, wa_max_body_bytes=100).app, b"x" * 101)) == 413


@pytest.mark.parametrize("more", [
    {"fromMe": True}, {"fromMe": None}, {"isGroup": True}, {"chatId": "123@g.us", "from": "123@g.us", "kind": "group"}, {"chatId": "1@newsletter"}, {"kind": "channel"},
    {"chatId": "status@broadcast"}, {"isStatusBroadcast": True}, {"chatId": "55@broadcast"}, {"chatId": None, "from": None}, {"hdCopyOf": "x"}])
def test_own_messages_groups_channels_and_status_posts_are_ignored(w, more):
    assert should_ignore_message(w.message("1", **more))
    assert w.run(w.message("1", **more))[0].json() == {"status": "ignored"}
    assert w.sent == [] and w.calls == [] and w.disk() == ""


def test_another_session_of_the_gateway_is_ignored(w):
    assert w.run({"event": "message.received", "sessionId": "other", "data": w.message("1")})[0].json() == {"status": "ignored"}
    assert w.sent == []


def test_the_same_message_is_answered_once(w):
    msg = w.message("hi")
    assert [r.json()["status"] for r in w.run(msg, msg)] == ["accepted", "duplicate"] and len(w.sent) == 1
    again = {"event": "message.received", "sessionId": SESSION, "idempotencyKey": "another-key", "data": msg}
    assert w.run(again)[0].json() == {"status": "duplicate"}
    cache = IdempotencyCache(max_items=2)
    assert [cache.seen(k) for k in ("a", "b", "a", "c", "a")] == [False, False, True, False, False]


def test_nobody_is_answered_until_numbers_are_added(tmp_path):
    assert WhatsAppSettings(_env_file=None).wa_allowed_numbers == "none"
    for raw in ("none", "", "*", "all", "everyone", "12345", "+1 987 654 3210", None):
        assert parse_allowed_numbers(raw) == frozenset(), raw
    w = World(tmp_path, wa_allowed_numbers="none")
    assert w.run("hi", "fire")[0].json() == {"status": "ignored"}
    assert w.sent == [] and w.calls == [] and w.disk() == "" and w.get("/wa/health").json()["allowlist_count"] == 0


def test_only_the_listed_numbers_are_answered(w):
    assert parse_allowed_numbers(f"+91 98765-43210, 0{PHONE};91{PHONE}, 9123456789") == {PHONE, "9123456789"}
    allowed = frozenset({PHONE})
    lid = {"chatId": "555@lid", "from": "555@lid"}
    assert is_sender_allowed(w.message(), allowed) and is_sender_allowed(w.message(**lid, senderPhone=f"91{PHONE}"), allowed)
    # unknown privacy id; another person; another country with the same last ten digits; ten digits that are a foreign number
    for more in (lid, {**lid, "senderPhone": None}, {"from": "919123456789@c.us", "chatId": "919123456789@c.us"}, {"from": f"44{PHONE}@c.us", "chatId": f"44{PHONE}@c.us"},
                 {"from": f"{PHONE}@c.us", "chatId": f"{PHONE}@c.us"}, {"from": f"91{PHONE}@lid", "chatId": f"91{PHONE}@lid"}):
        assert not is_sender_allowed(w.message(**more), allowed), more
    assert w.run(w.message("hi", **lid, senderPhone=f"91{PHONE}"))[0].json() == {"status": "accepted"}
    assert w.sent[-1]["chatId"] == "555@lid"


def test_a_flood_is_slowed_down_but_never_a_call_for_help(tmp_path):
    w = World(tmp_path, wa_messages_per_minute=2)
    assert [r.json()["status"] for r in w.run("hi", "hi", "hi", "aag lagi hai")] == ["accepted", "accepted", "limited", "accepted"]
    limiter = SlidingWindowRateLimiter(1, 60, max_keys=2)
    assert [limiter.allow(k) for k in ("a", "a", "b", "c")] == [True, False, True, True] and len(limiter._hits) == 2


# ---- language ----

@pytest.mark.parametrize("word, lang", [("hii", "en"), ("Hiiiii!", "en"), ("helo", "en"), ("namaskar", "hinglish"), ("नमस्कार", "mr"), ("नमस्ते", "hi")])
def test_a_greeting_opens_the_menu_in_its_language(w, word, lang):
    assert w.say(word) == messages.tell(lang, "menu")


@pytest.mark.parametrize("word, lang", [("1", "en"), ("2", "mr"), ("3", "hi"), ("4", "hinglish")])
def test_the_language_can_be_changed_by_number_or_name(w, word, lang):
    assert messages.LANGUAGE_MENU in w.say("4")
    assert messages.tell(lang, "menu") in w.say(word)
    assert messages.tell("hinglish", "menu") in w.say("hinglish")
    assert w.say("नमस्ते") == messages.tell("hinglish", "menu")  # chosen: no longer guessed


def test_every_sentence_exists_in_every_language():
    for key, texts in messages._T.items():
        assert len(texts) == 4 and (all(texts) or key in ("ask_taluka", "ask_description", "ask_category")), key
        assert len({t.count("{x}") for t in texts}) == 1, key
        assert not any("\u0900" <= ch <= "\u097f" for ch in texts[3].replace("भाषा", "")), key


# ---- register ----

def test_a_complaint_is_filed_only_after_a_yes(w):
    w.answers |= {"/api/intake/draft": [draft(**ASK), draft()], "/api/grievances": httpx.Response(201, json={"grievance_id": "NS-000042", "status": "SUBMITTED"})}
    assert "YES" in w.say("1")
    assert "Which taluka" in w.say("big pothole on the road")
    seen = w.say("Nanded station road")
    assert "Potholes" in seen and "Station Road, Nanded" in seen and "AI suggestion" in seen and "YES" in seen
    assert w.bodies("/api/grievances") == []
    assert "Not filed yet" in w.say("no") and w.bodies("/api/grievances") == []
    assert "NS-000042" in w.say("yes")
    first, second = w.bodies("/api/intake/draft")
    assert "draft_id" not in first and second["draft_id"] == "d-1" and first["session_id"] == second["session_id"]
    filed, = w.bodies("/api/grievances")
    assert filed["confirm"] is True and filed["phone"] == PHONE and filed["idempotency_key"] == first["session_id"]
    assert len(w.sent) == 5
    w.say("1", "another one")
    assert w.bodies("/api/intake/draft")[-1]["session_id"] != first["session_id"]


def test_a_confidential_complaint_gives_its_code_once_in_a_message_of_its_own(w, caplog):
    caplog.set_level(logging.DEBUG)
    w.answers |= {"/api/intake/draft": draft(shield=True), "/api/grievances": httpx.Response(201, json={"grievance_id": "NS-000043", "case_token": "private-code-1"})}
    assert "confidential" in w.say("1", "somebody harasses me near the school")
    w.run("yes")
    assert "NS-000043" in w.sent[-2]["text"] and "private-code-1" not in w.sent[-2]["text"] and "private-code-1" in w.sent[-1]["text"]
    ours = " ".join(r.getMessage() for r in caplog.records if r.name.startswith("nyaya"))
    for secret in ("private-code-1", "harasses", PHONE, KEY, SECRET):
        assert secret not in w.disk() and secret not in ours


def test_a_lost_answer_never_files_twice(w):
    w.answers |= {"/api/intake/draft": draft(), "/api/grievances": [httpx.ReadTimeout("late"), httpx.Response(200, json={"grievance_id": "NS-000044"})]}
    assert "never filed twice" in w.say("1", "big pothole", "yes")
    assert "NS-000044" in w.say("yes")
    a, b = w.bodies("/api/grievances")
    assert a == b


def test_cancel_and_zero_go_back_to_the_menu(w):
    w.answers["/api/intake/draft"] = draft()
    for word in ("0", "cancel", "radd", "रद्द"):
        out = w.say("1", "big pothole", word)
        assert "Nothing was filed" in out and "1. Register" in out
    assert w.bodies("/api/grievances") == [] and "d-1" not in w.disk()


def test_numbered_choices_and_the_policys_own_questions(w):
    options = [{"category_id": "C003", "label": "Leakage"}, {"category_id": "C004", "label": "No water"}]
    question = {"id": "days", "type": "integer", "prompt": {"en": "How many days?"}, "options": []}
    w.answers["/api/intake/draft"] = [draft(ready_to_confirm=False, missing_details=["category"], category_options=options),
                                      draft(ready_to_confirm=False, asking="days", questions=[question], reply_text="How many days?"), draft()]
    assert "2. No water" in w.say("1", "water problem in Nanded")
    assert "How many days?" in w.say("2")
    w.say("0")  # an answer here, not the menu
    assert [b["text"] for b in w.bodies("/api/intake/draft")] == ["water problem in Nanded", "C004", "0"]


def test_an_unknown_place_goes_to_the_supervisor(w):
    w.answers |= {"/api/intake/draft": draft(ready_to_confirm=False, allow_unverified_location=True, location={}, detected_place="Xyz"), "/api/grievances": {"grievance_id": "NS-000045"}}
    assert "supervisor will check" in w.say("1", "pothole in Xyz")
    assert "NS-000045" in w.say("yes") and w.bodies("/api/grievances")[0]["allow_unverified_location"] is True


def test_the_backend_being_down_is_said_and_nothing_is_lost(w):
    w.answers["/api/intake/draft"] = draft()
    w.say("1", "big pothole")
    w.backend_down = True
    assert "cannot be reached" in w.say("near the station")
    w.backend_down = False
    assert "YES" in w.say("near the station") and w.bodies("/api/intake/draft")[-1]["draft_id"] == "d-1"


# ---- Hinglish ----

@pytest.mark.parametrize("yes", ["haan", "theek hai", "sahi", "Haan ji"])
def test_hinglish_from_the_first_word_to_the_filed_complaint(w, yes):
    w.answers |= {"/api/intake/draft": [draft(**ASK), draft()], "/api/grievances": {"grievance_id": "NS-000046"}, "/api/sevak/chat": {"reply": "5 days", "intent": "catalog"}}
    assert "likhkar bhejein" in w.say("namaskar")
    assert "HAAN" in w.say("shikayat")
    assert "Yeh kis taluka" in w.say("sadak pe bada gadda hai")
    assert "HAAN" in w.say("Nanded")
    assert "aaram se" in w.say("ruko") and "Abhi darj nahi ki" in w.say("nahi")
    assert "darj ho gayi" in w.say(yes)
    w.say("3", "pothole ko kitna time lagega")
    asked = w.bodies("/api/intake/draft") + w.bodies("/api/sevak/chat")
    assert len(asked) == 3 and {b["language"] for b in asked} == {"en"}


# ---- location ----

def test_a_location_before_the_words_waits_in_memory_and_goes_with_them(w, caplog):
    caplog.set_level(logging.DEBUG, logger="nyaya")
    w.answers["/api/intake/draft"] = draft()
    assert "Location received" in w.say(pin(w)) and w.calls == []
    w.run("1", "big pothole")
    body, = w.bodies("/api/intake/draft")
    assert (body["lat"], body["lon"], body["text"]) == (LAT, LON, "big pothole")
    w.run("more words")
    assert "lat" not in w.bodies("/api/intake/draft")[-1]  # used once
    seen = w.disk() + caplog.text + json.dumps(w.sent)
    assert not any(x in seen for x in ("19.13", "77.32", "secret lane", "9j/thumbnail"))


def test_a_location_after_the_words_is_sent_at_once(w):
    w.answers["/api/intake/draft"] = [draft(**ASK), draft()]
    w.run("1", "big pothole")
    assert "YES" in w.say(pin(w))
    body = w.bodies("/api/intake/draft")[-1]
    assert (body["draft_id"], body["text"], body["lat"], body["lon"]) == ("d-1", "", LAT, LON)
    assert "19.13" not in w.disk() and "77.32" not in w.disk()


def test_a_held_location_ends_and_a_broken_one_is_refused(tmp_path):
    w = World(tmp_path, wa_location_ttl_s=0)
    w.answers["/api/intake/draft"] = draft()
    w.run("1", pin(w), "big pothole")
    assert "lat" not in w.bodies("/api/intake/draft")[0]
    for lat, lon in ((91, 0), (0, 181), (None, 1), ("19", "77"), (True, 1)):
        assert "could not read" in w.say(pin(w, lat, lon))


# ---- voice and photo ----

def _tone() -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(2), f.setsampwidth(2), f.setframerate(44100)
        f.writeframes(b"\x01\x02" * 44100)
    return out.getvalue()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_a_voice_note_becomes_16_khz_mono_and_starts_a_complaint(w):
    with wave.open(io.BytesIO(to_wav(_tone()))) as f:
        assert (f.getnchannels(), f.getframerate(), f.getsampwidth()) == (1, 16000, 2) and f.getnframes() > 1000
    w.answers["/api/intake/draft"] = draft(transcript="pothole in Nanded")
    out = w.say(pin(w), w.message(type="voice", media={"mimetype": "audio/ogg", "data": base64.b64encode(_tone()).decode()}))
    assert "pothole in Nanded" in out and "YES" in out
    sent, = w.bodies("/api/intake/draft")
    assert b'name="audio"' in sent and b"WAVE" in sent and str(LAT).encode() in sent


def test_a_voice_note_nobody_can_read_is_said(w):
    assert to_wav(b"") is None and to_wav(b"not audio") is None
    for media in ({"data": base64.b64encode(b"noise").decode()}, {"data": "%%%"}, {"omitted": True}, None):
        assert "could not understand the voice note" in w.say(w.message(type="voice", media=media))
    assert w.calls == []


def test_a_photo_with_words_goes_with_the_complaint(w):
    w.answers |= {"/api/intake/photo": {"status": "suggested", "message": "Potholes detected (suggestion)."}, "/api/intake/draft": draft()}
    out = w.say(w.message("pothole near the station", type="image", media={"mimetype": "image/jpeg", "data": base64.b64encode(b"JPEGDATA").decode()}))
    assert "suggestion" in out and "YES" in out
    ref = w.bodies("/api/intake/draft")[0]["session_id"]
    assert b"JPEGDATA" in w.bodies("/api/intake/photo")[0] and ref.encode() in w.bodies("/api/intake/photo")[0]
    w.media = b"LARGEPHOTO"
    w.run(w.message(type="image", media={"mimetype": "image/jpeg", "omitted": True, "sizeBytes": 2_000_000}))
    assert b"LARGEPHOTO" in w.bodies("/api/intake/photo")[1]


# ---- track, Sevak, emergency ----

OPEN = {"status": "IN_PROGRESS", "category_id": "C001", "sensitive": False, "needs_code": False, "department_name": {"en": "Road Cell", "hi": "सड़क"}, "taluka": "Nanded",
        "due_at": "2026-12-31T20:00:00Z", "description": "the citizen's words"}


@pytest.mark.parametrize("texts", [("2", "42"), ("NS-000042",), ("ns 42",), ("3", "ns-000042")])
def test_tracking_by_menu_and_by_number(w, texts):
    w.answers["/api/grievances/NS-000042"] = OPEN
    out = w.say(*texts)
    assert "Work in progress" in out and "Road Cell" in out and "01-01-2027" in out and "the citizen's words" not in out


def test_an_unknown_number(w):
    w.answers["/api/grievances/NS-000099"] = httpx.Response(404, json={"detail": "grievance not found"})
    assert "found no complaint NS-000099" in w.say("NS-000099")


def test_a_confidential_case_needs_its_code_and_the_code_stays_apart(w, caplog):
    caplog.set_level(logging.DEBUG, logger="nyaya")
    w.answers |= {"/api/grievances/NS-000043": {**OPEN, "sensitive": True}, "/api/sevak/chat": [{"needs_token": True, "reply": "x"}, {"needs_token": False, "reply": "NS-000043: In progress"}]}
    out = w.say("NS-000043")
    assert "private code" in out and "Road Cell" not in out and "progress" not in out
    assert "not right" in w.say("wrong-code") and "In progress" in w.say("right-Code-7")
    first, second = w.bodies("/api/sevak/chat")
    assert second["case_token"] == "right-Code-7" and second["grievance_id"] == "NS-000043" and "right-Code-7" not in second["message"]
    assert "ode-7" not in w.disk() + caplog.text + json.dumps(w.sent)


def test_guessing_codes_ends(w):
    w.answers |= {"/api/grievances/NS-000043": {**OPEN, "sensitive": True}, "/api/sevak/chat": {"needs_token": True, "reply": "x"}}
    assert "Too many wrong codes" in w.say("NS-000043", "a1", "a2", "a3", "a4", "a5")


def test_sevak_answers_until_zero(w):
    w.answers["/api/sevak/chat"] = [{"reply": "Within 5 days (demo data).", "intent": "catalog"}, {"reply": "Please register it.", "intent": "complaint"}]
    assert "AI helper" in w.say("3")
    assert "5 days" in w.say("how long for a pothole?")
    assert "0 and then 1" in w.say("there is a pothole")
    assert "1. Register" in w.say("0")


@pytest.mark.parametrize("text", ["aag lagi hai", "khoon beh raha hai", "woh behosh hai", "hamla hua", "current lag gaya", "there is a fire", "आग लागली आहे", "वह बेहोश है"])
def test_an_emergency_is_answered_at_once_with_108_and_112(w, text):
    w.answers["/api/sevak/chat"] = httpx.ReadTimeout("slow")
    w.run(text)
    assert "112" in w.sent[0]["text"] and "108" in w.sent[0]["text"]
    assert w.bodies("/api/sevak/chat")[0]["message"] == text  # the backend decides whether anyone is alerted


@pytest.mark.parametrize("text", ["current status", "fire station road", "current address", "आगे", "bhaag", "भाग", "aage badho"])
def test_everyday_words_are_no_emergency(text):
    assert not messages.is_urgent(text)


def test_an_emergency_inside_a_complaint_says_when_help_was_alerted(w):
    w.answers["/api/intake/draft"] = draft(emergency=True, help={"state": "sent", "sent_to": ["ambulance"]})
    out = w.say("1", "aag lagi hai Nanded station ke paas")
    assert out.count("*112*") == 1 and "also alerted" in out
    assert w.bodies("/api/sevak/chat") == []


# ---- what is kept ----

def test_the_file_holds_hashes_and_steps_only(w, tmp_path):
    w.answers["/api/intake/draft"] = draft()
    w.run("1", "big pothole at my house")
    kept = json.loads(w.disk())
    key, = kept
    assert key == hash_chat_id(CHAT, SECRET) and len(key) == 64 and key != hash_chat_id(CHAT, "other")
    assert set(kept[key]) == {"lang", "lang_chosen", "step", "ref", "draft_id", "ready", "asking", "grievance_id", "tries", "updated_at"}
    assert not any(x in w.disk() for x in (PHONE, "pothole", "house"))
    store = SessionStore(w.cfg.wa_store_path)
    assert store.get(key).step == "register"  # a restart does not lose the complaint
    with pytest.raises(ValueError):
        store.get(CHAT)
    assert SessionStore(w.cfg.wa_store_path, ttl_s=0).get(key).step == "menu"
    w.cfg.wa_store_path.write_text('{"' + key + '": {"lang": "xx"}, "a": 1', encoding="utf-8")
    assert SessionStore(w.cfg.wa_store_path).get(key).step == "menu"


# ---- set-up ----

@pytest.mark.skipif(os.name != "nt", reason="access lists of Windows")
def test_on_windows_only_this_user_can_open_the_settings(tmp_path):
    f = tmp_path / "secret"
    f.write_text("a")
    setup_openwa.only_me(f)
    f.write_text("b")  # still ours, also where the PC has the same name as the user
    assert f.read_text() == "b"
    rights = subprocess.run(["icacls", str(f)], capture_output=True, text=True).stdout
    assert rights.count(":(") == 1 and "(F)" in rights and "(I)" not in rights


def test_a_setting_with_a_line_break_is_refused(tmp_path):
    with pytest.raises(ValueError):
        setup_openwa.write_env(tmp_path / ".env.whatsapp", {"A": "x\nWA_ALLOWED_NUMBERS=1"})
    assert not list(tmp_path.iterdir())

def test_set_up_makes_one_session_and_one_signed_webhook_and_prints_no_secret(tmp_path, capsys):
    key_file, env = tmp_path / ".api-key", tmp_path / ".env.whatsapp"
    key_file.write_text("owa_k1_secret\n")
    sessions, hooks, seen = [], [], []

    def gateway(r: httpx.Request) -> httpx.Response:
        path, body = r.url.path, json.loads(r.content) if r.content else None
        seen.append((r.method, path, body))
        if path == "/api/sessions" and r.method == "POST":
            sessions.append({"id": "s-1", "name": body["name"], "status": "created"})
            return httpx.Response(201, json=sessions[-1])
        if path.endswith("/start"):
            sessions[0]["status"] = "qr_ready"
            return httpx.Response(200, json=sessions[0])
        if path.endswith("/webhooks") and r.method == "POST":
            hooks.append({"id": "h-1", "url": body["url"]})
        return httpx.Response(200, json=sessions if path == "/api/sessions" else hooks if r.method == "GET" and "webhooks" in path else {"id": "h-1"})

    go = lambda: asyncio.run(setup_openwa.main(key_file, env, httpx.MockTransport(gateway)))  # noqa: E731
    assert go() == 0
    first = WhatsAppSettings(_env_file=env)
    assert (first.openwa_session_id, first.openwa_api_key, first.wa_allowed_numbers) == ("s-1", "owa_k1_secret", "none") and len(first.openwa_webhook_secret) == 64
    hook = next(b for m, p, b in seen if m == "POST" and p.endswith("/webhooks"))
    assert hook == {"url": "http://127.0.0.1:8002/webhook/openwa", "secret": first.openwa_webhook_secret, "events": ["message.received", "session.status"]}
    if os.name != "nt":
        assert env.stat().st_mode & 0o777 == 0o600
    env.write_text(env.read_text().replace("NUMBERS=none", f"NUMBERS={PHONE}"))
    assert go() == 0
    second = WhatsAppSettings(_env_file=env)
    assert second.wa_allowed_numbers == PHONE and second.openwa_webhook_secret == first.openwa_webhook_secret and len(sessions) == len(hooks) == 1
    out = capsys.readouterr().out
    assert not any(x in out for x in ("owa_k1", first.openwa_webhook_secret, PHONE))
    assert asyncio.run(setup_openwa.main(tmp_path / "missing", env)) == 1


def test_the_gateway_client_sends_plain_text_to_one_chat():
    seen = []

    async def go():
        c = OpenWAClient("http://gw", KEY, httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200, json={})))
        await c.send_text("s 1", CHAT, "x" * 5000)
        await c.aclose()
    asyncio.run(go())
    assert seen[0].url.raw_path == b"/api/sessions/s%201/messages/send-text" and len(json.loads(seen[0].content)["text"]) == 4096
    assert sender_number({"from": "555@lid"}) is None
