"""Hermetic tests for simulated missed-call IVR callback flow."""
import base64

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.models import OutboxMessage
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, IntakeDraftLLM
from app.main import create_app
from app.voice.base import Transcript
from app.voice.factory import VoiceBundle
from app.voice.fake import FakeSTT, FakeTTS, FakeTranslator
from sqlmodel import Session, select


def _app(tmp_path):
    llm = FakeLLM({
        IntakeDraftLLM: [
            IntakeDraftLLM(
                category_id="C001",
                description="pothole on road in Loha",
                taluka="Loha",
                language="mr",
                confidence=0.92,
                summary_en="pothole on road in Loha",
                english_text="Pothole on road in Loha",
                sentiment="frustrated",
            )
        ],
        AuditLLM: [
            AuditLLM(
                category_id="C001",
                department_id="D001",
                priority="HIGH",
                sensitive=False,
                confidence=0.95,
                reasoning_summary="road damage, PWD",
            )
        ],
    })
    voice = VoiceBundle(
        stt=FakeSTT(Transcript(text="लोहा येथे रस्त्यावर खड्डे आहेत", language="mr", confidence=0.9)),
        translator=FakeTranslator(),
        tts=FakeTTS(),
    )
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'ivr.db'}", hmac_secret="test-secret-ivr", llm_provider="fake"),
        seed=True,
        llm=llm,
    )
    return app, voice


def test_missed_call_creates_callback_without_raw_phone(tmp_path):
    app, voice = _app(tmp_path)
    phone = "9876543210"
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post("/api/ivr/missed-call", json={"phone": phone, "language": "mr"})
        assert r.status_code == 201
        body = r.json()
        assert body["session_id"]
        assert body["status"] == "callback_queued"
        assert phone not in str(body)
        with Session(app.state.engine) as s:
            msgs = s.exec(select(OutboxMessage).where(OutboxMessage.channel == "ivr")).all()
            assert len(msgs) == 1
            assert phone not in msgs[0].recipient_ref
            assert phone not in msgs[0].body_redacted


def test_callback_turn_and_confirm_and_voice_status(tmp_path):
    app, voice = _app(tmp_path)
    with TestClient(app) as c:
        app.state.voice = voice
        mc = c.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "mr"}).json()
        sid = mc["session_id"]

        turn1 = c.post(
            f"/api/ivr/callback/{sid}/turn",
            data={"language": "mr"},
            files={"audio": ("v.wav", b"RIFFfakewav", "audio/wav")},
        )
        assert turn1.status_code == 200
        t1 = turn1.json()
        assert t1["ready_to_confirm"] is True
        assert t1["reply_audio_b64"]
        assert base64.b64decode(t1["reply_audio_b64"])

        turn2 = c.post(
            f"/api/ivr/callback/{sid}/turn",
            data={"confirm": "true", "language": "mr"},
        )
        assert turn2.status_code == 200
        t2 = turn2.json()
        assert t2["submitted"] is True
        assert t2["grievance_id"].startswith("NS-")
        assert t2["reply_audio_b64"]

        st = c.get(f"/api/ivr/callback/{sid}/status")
        assert st.status_code == 200
        sb = st.json()
        assert sb["grievance_id"] == t2["grievance_id"]
        assert sb["grievance_status"] == "ASSIGNED"
        assert sb["status_audio_b64"]


def test_private_case_code_is_never_written_to_the_outbox(tmp_path, monkeypatch):
    from app.api import ivr

    app, voice = _app(tmp_path)
    real = ivr.submit_grievance
    monkeypatch.setattr(ivr, "submit_grievance", lambda *a: {**real(*a), "case_token": "secret-code"})
    with TestClient(app) as c:
        app.state.voice = voice
        sid = c.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "mr"}).json()["session_id"]
        c.post(f"/api/ivr/callback/{sid}/turn", data={"text": "लोहा येथे रस्त्यावर खड्डे", "language": "mr"})
        out = c.post(f"/api/ivr/callback/{sid}/turn", data={"confirm": "true", "language": "mr"}).json()
        assert out["case_token"] == "secret-code" and "secret-code" in out["reply_text"]
        with Session(app.state.engine) as s:
            assert all("secret-code" not in m.body_redacted for m in s.exec(select(OutboxMessage)))


def test_spoken_status_uses_words_in_every_language():
    from app.agents.i18n import status_name
    from app.db.models import GrievanceStatus

    for status in GrievanceStatus:
        names = {status_name(status.value, lang) for lang in ("en", "hi", "mr")}
        assert not any("_" in n or n == status.value for n in names) and len(names) >= 2


class _SpyTTS(FakeTTS):
    def __init__(self):
        super().__init__()
        self.said = []

    def synthesize(self, text, language="en"):
        self.said.append((text, language))
        return super().synthesize(text, language)


def test_switching_language_repeats_the_current_message_in_the_selected_language(tmp_path):
    from app.agents.i18n import status_name, t

    app, voice = _app(tmp_path)
    voice.tts = _SpyTTS()
    with TestClient(app) as c:
        app.state.voice = voice
        sid = c.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "en"}).json()["session_id"]

        def switch(lang):
            r = c.post(f"/api/ivr/callback/{sid}/language", json={"language": lang})
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["language"] == lang and body["prompt_audio_b64"]
            assert voice.tts.said[-1] == (body["prompt"], lang)
            return body["prompt"]

        assert switch("hi") == t("ivr_welcome", "hi")
        c.post(f"/api/ivr/callback/{sid}/turn", data={"text": "Pothole on road in Loha", "language": "hi"})
        assert switch("en") == t("confirm_draft", "en")
        gid = c.post(f"/api/ivr/callback/{sid}/turn", data={"confirm": "true", "language": "en"}).json()["grievance_id"]
        status = c.get(f"/api/ivr/callback/{sid}/status").json()
        assert status["language"] == "en"
        assert switch("mr") == t("ivr_status", "mr", grievance_id=gid, status=status_name(status["grievance_status"], "mr"))
        assert c.get(f"/api/ivr/callback/{sid}/status").json()["language"] == "mr"


def test_reply_uses_the_selected_language_not_the_detected_one(tmp_path):
    from app.agents.i18n import t

    app, voice = _app(tmp_path)
    voice.tts = _SpyTTS()
    with TestClient(app) as c:
        app.state.voice = voice
        sid = c.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "hi"}).json()["session_id"]
        r = c.post(f"/api/ivr/callback/{sid}/turn", data={"text": "लोहा येथे रस्त्यावर खड्डे आहेत", "language": "hi"}).json()
        assert r["language"] == "hi" and r["reply_text"] == t("confirm_draft", "hi")
        assert voice.tts.said[-1] == (r["reply_text"], "hi")


def test_switching_language_checks_the_call_and_the_language(tmp_path):
    app, voice = _app(tmp_path)
    with TestClient(app) as c:
        app.state.voice = voice
        assert c.post("/api/ivr/callback/IVR-none/language", json={"language": "hi"}).status_code == 404
        sid = c.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "en"}).json()["session_id"]
        assert c.post(f"/api/ivr/callback/{sid}/language", json={"language": "fr"}).status_code == 422


def _place_app(tmp_path, **draft):
    llm_out = IntakeDraftLLM(**{**dict(category_id="C001", description="pothole", taluka=None, language="hi", confidence=0.92,
                                       summary_en="pothole", english_text="Pothole on the road", sentiment="calm"), **draft})
    llm = FakeLLM({IntakeDraftLLM: [llm_out], AuditLLM: [AuditLLM(category_id="C001", department_id="D001", priority="HIGH",
                   sensitive=False, confidence=0.95, reasoning_summary="road")]})
    return create_app(Settings(database_url=f"sqlite:///{tmp_path / 'ivr2.db'}", hmac_secret="test-secret-ivr",
                               llm_provider="fake"), seed=True, llm=llm)


def test_call_turn_returns_the_place_list_it_asks_the_citizen_to_choose_from(tmp_path):
    with TestClient(_place_app(tmp_path)) as c:
        sid = c.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "hi"}).json()["session_id"]
        url = f"/api/ivr/callback/{sid}"
        r = c.post(f"{url}/turn", data={"text": "सड़क पर बड़े गड्ढे हैं", "language": "hi"}).json()
        assert {"Mumbai City", "Loha"} <= {o["id"] for o in r["taluka_options"]}
        switched = c.post(f"{url}/language", json={"language": "mr"}).json()
        assert next(o for o in switched["taluka_options"] if o["id"] == "Loha")["label"].startswith("लोहा")
        r = c.post(f"{url}/turn", data={"text": "Mumbai City", "language": "hi"}).json()
        assert r["ready_to_confirm"] is True and r["taluka_options"] == [] and "मुंबई" in r["reply_text"]


def test_call_can_be_submitted_when_the_place_is_not_listed(tmp_path):
    with TestClient(_place_app(tmp_path, taluka="Hyderabad")) as c:
        sid = c.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "en"}).json()["session_id"]
        url = f"/api/ivr/callback/{sid}/turn"
        r = c.post(url, data={"text": "Big potholes in Hyderabad", "language": "en"}).json()
        assert r["allow_unverified_location"] is True
        assert c.post(url, data={"confirm": "true", "language": "en"}).status_code == 409  # not chosen yet
        done = c.post(url, data={"confirm": "true", "not_listed": "true", "language": "en"}).json()
        assert done["submitted"] is True and done["grievance_status"] == "HUMAN_REVIEW"


def test_yes_to_the_suggested_category_answers_the_question_instead_of_submitting(tmp_path):
    app, voice = _app(tmp_path)
    with TestClient(app) as c:
        app.state.voice = voice
        app.state.llm = FakeLLM({IntakeDraftLLM: [IntakeDraftLLM(
            category_id="C001", description="standing outside", taluka="Loha", language="hi", confidence=0.4)]})
        sid = c.post("/api/ivr/missed-call", json={"phone": "9876543210", "language": "hi"}).json()["session_id"]
        url = f"/api/ivr/callback/{sid}/turn"
        asked = c.post(url, data={"text": "लोहा में बिल्डिंग के बाहर खड़े हैं", "language": "hi"}).json()
        assert asked["category_guess"]["category_id"] == "C001" and not asked["ready_to_confirm"]
        again = c.post(f"/api/ivr/callback/{sid}/language", json={"language": "en"}).json()
        assert again["category_guess"]["label"] in again["prompt"]
        agreed = c.post(url, data={"text": "हाँ", "language": "hi"}).json()
        assert not agreed["submitted"] and agreed["ready_to_confirm"] and agreed["category_guess"] is None
        assert c.post(url, data={"text": "हाँ", "language": "hi"}).json()["submitted"]
