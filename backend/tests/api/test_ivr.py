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
