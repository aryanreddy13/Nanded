"""Hermetic tests for voice STT -> redact -> intake -> TTS pipeline (no network)."""
import base64
import io

from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM
from app.main import create_app
from app.voice.base import Transcript, VoiceError
from app.voice.factory import VoiceBundle
from app.voice.fake import FakeSTT, FakeTTS, FakeTranslator


def _app(tmp_path, *, stt=None, translator=None, tts=None, llm=None):
    llm = llm or FakeLLM({
        IntakeDraftLLM: [
            IntakeDraftLLM(
                category_id="C001",
                description="pothole near bus stand",
                taluka="Loha",
                language="mr",
                confidence=0.9,
                summary_en="pothole near bus stand in Loha",
                english_text="There is a pothole near Loha bus stand",
                sentiment="frustrated",
            )
        ]
    })
    voice = VoiceBundle(
        stt=stt or FakeSTT(Transcript(text="लोहा बस स्टँडजवळ खड्डे आहेत", language="mr", confidence=0.92)),
        translator=translator or FakeTranslator({"लोहा बस स्टँडजवळ खड्डे आहेत": "Potholes near Loha bus stand"}),
        tts=tts or FakeTTS(),
    )
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'v.db'}", hmac_secret="t", llm_provider="fake"),
        seed=True,
        llm=llm,
    )
    return app, voice, llm


def test_audio_draft_uses_stt_language(tmp_path):
    app, voice, _ = _app(tmp_path)
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post(
            "/api/intake/draft",
            data={"session_id": "vs1"},
            files={"audio": ("sample.wav", b"RIFFfakewav", "audio/wav")},
        )
    assert r.status_code == 200
    body = r.json()
    assert body["language"] == "mr"
    assert body["ready_to_confirm"] is True
    assert body["location"]["taluka"] == "Loha"


def test_redaction_on_transcript_and_translation(tmp_path):
    raw_phone = "9876543210"
    stt = FakeSTT(Transcript(text=f"माझा नंबर {raw_phone} लोहा येथे खड्डे आहेत", language="mr", confidence=0.9))
    translator = FakeTranslator({f"माझा नंबर {raw_phone} लोहा येथे खड्डे आहेत": f"My number {raw_phone} potholes in Loha"})
    llm = FakeLLM({
        IntakeDraftLLM: [
            IntakeDraftLLM(
                category_id="C001",
                description="potholes in Loha [PHONE]",
                taluka="Loha",
                language="mr",
                confidence=0.9,
                summary_en="potholes in Loha",
                english_text=f"My number {raw_phone} potholes in Loha",
                sentiment="calm",
            )
        ]
    })
    app, voice, _ = _app(tmp_path, stt=stt, translator=translator, llm=llm)
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post(
            "/api/intake/draft",
            data={"session_id": "vs2"},
            files={"audio": ("sample.wav", b"RIFFfakewav", "audio/wav")},
        )
    assert r.status_code == 200
    body = r.json()
    assert raw_phone not in body["description"]
    assert raw_phone not in (body.get("transcript") or "")
    assert raw_phone not in body.get("english_text", "")
    assert all(raw_phone not in call["user"] for call in llm.calls)


def test_voice_reply_has_audio_in_citizen_language(tmp_path):
    tts = FakeTTS()
    app, voice, _ = _app(tmp_path, tts=tts)
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post(
            "/api/intake/draft",
            data={"session_id": "vs3"},
            files={"audio": ("sample.wav", b"RIFFfakewav", "audio/wav")},
        )
    assert r.status_code == 200
    body = r.json()
    assert body["reply_audio_b64"]
    decoded = base64.b64decode(body["reply_audio_b64"])
    assert len(decoded) > 0
    assert tts.calls[-1][1] == "mr"


def test_stt_failure_asks_to_type(tmp_path):
    stt = FakeSTT(raise_error=VoiceError("stt offline"))
    app, voice, _ = _app(tmp_path, stt=stt)
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post(
            "/api/intake/draft",
            data={"session_id": "vs4", "language": "hi"},
            files={"audio": ("sample.wav", b"RIFFfakewav", "audio/wav")},
        )
    assert r.status_code == 200
    body = r.json()
    assert body["ready_to_confirm"] is False
    assert body["review_hint"] == "stt_unavailable"
    assert body["reply_text"]


def test_tts_failure_still_returns_text_draft(tmp_path):
    tts = FakeTTS(raise_error=VoiceError("tts offline"))
    app, voice, _ = _app(tmp_path, tts=tts)
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post(
            "/api/intake/draft",
            data={"session_id": "vs5"},
            files={"audio": ("sample.wav", b"RIFFfakewav", "audio/wav")},
        )
    assert r.status_code == 200
    body = r.json()
    assert body["ready_to_confirm"] is True
    assert body["reply_audio_b64"] is None
