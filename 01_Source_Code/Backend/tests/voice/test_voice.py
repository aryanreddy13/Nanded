"""Hermetic tests for voice STT -> redact -> intake -> TTS pipeline (no network)."""
import base64
import io

import httpx
import pytest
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
        assert body["reply_audio_url"] and body["reply_audio_url"].startswith("/api/tts?text_id=")
        assert "stt" in body["latency_ms"] and "llm" in body["latency_ms"]
        tts_resp = c.get(body["reply_audio_url"])
        assert tts_resp.status_code == 200
        assert tts_resp.headers["content-type"] == "audio/mpeg"
        assert len(tts_resp.content) > 0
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
        assert body["reply_audio_url"]
        assert c.get(body["reply_audio_url"]).status_code == 503


def test_web_speech_text_fast_path_returns_async_tts_url(tmp_path):
    app, voice, _ = _app(tmp_path)
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post(
            "/api/intake/draft",
            json={"session_id": "vs-ws", "text": "लोहा बस स्टँडजवळ खड्डे आहेत", "language": "mr", "is_voice": True},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["transcript"] == "लोहा बस स्टँडजवळ खड्डे आहेत"
        assert body["reply_audio_url"].startswith("/api/tts?text_id=")
        assert body["latency_ms"]["stt"] == 0.0
        assert c.get(body["reply_audio_url"]).status_code == 200


def test_groq_whisper_stt_sends_language_hint_and_falls_back():
    import httpx
    from app.voice.stt import GroqWhisperSTT

    seen = {}

    def ok_handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.content.decode("latin1", errors="ignore")
        return httpx.Response(200, json={"text": "लोहा येथे खड्डे आहेत"})

    stt = GroqWhisperSTT(api_key="gsk-test", transport=httpx.MockTransport(ok_handler))
    tr = stt.transcribe(b"RIFFfakewav", language="mr")
    assert tr.text == "लोहा येथे खड्डे आहेत"
    assert tr.language == "mr"
    assert "whisper-large-v3-turbo" in seen["body"]

    # On 500 error, falls back to secondary STT
    def err_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "down"})

    fb = FakeSTT(Transcript(text="fallback ok", language="hi", confidence=0.8))
    stt2 = GroqWhisperSTT(api_key="gsk-test", fallback=fb, transport=httpx.MockTransport(err_handler))
    tr2 = stt2.transcribe(b"RIFFfakewav", language="hi")
    assert tr2.text == "fallback ok"
    assert len(fb.calls) == 1


def test_google_stt_uses_locale_codes(monkeypatch):
    import io
    import wave
    import speech_recognition as sr
    from app.voice.stt import GoogleSTT

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 1600)
    wav_bytes = buf.getvalue()

    seen = []

    def fake_recognize(self, audio_data, language="en-US"):
        seen.append(language)
        return "test transcript"

    monkeypatch.setattr(sr.Recognizer, "recognize_google", fake_recognize)
    stt = GoogleSTT()
    for short, locale in [("mr", "mr-IN"), ("hi", "hi-IN"), ("en", "en-IN")]:
        tr = stt.transcribe(wav_bytes, language=short)
        assert tr.language == short
    assert seen == ["mr-IN", "hi-IN", "en-IN"]


def test_non_wav_without_ffmpeg_fails_cleanly(tmp_path, monkeypatch):
    import subprocess
    from app.voice.stt import GoogleSTT

    def no_ffmpeg(*args, **kwargs):
        raise FileNotFoundError("ffmpeg missing")

    monkeypatch.setattr(subprocess, "run", no_ffmpeg)
    app, voice, _ = _app(tmp_path, stt=GoogleSTT())
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post(
            "/api/intake/draft",
            data={"session_id": "vs-nowav", "language": "mr"},
            files={"audio": ("bad.webm", b"webm-opus-bytes", "audio/webm")},
        )
    assert r.status_code == 200
    assert r.json()["review_hint"] == "stt_unavailable"


def test_groq_english_text_skips_lib_translator(tmp_path):
    tr = FakeTranslator()
    app, voice, _ = _app(tmp_path, translator=tr)
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post(
            "/api/intake/draft",
            data={"session_id": "vs-notr", "language": "mr"},
            files={"audio": ("sample.wav", b"RIFFfakewav", "audio/wav")},
        )
    assert r.status_code == 200
    assert tr.calls == []  # IntakeDraftLLM provided english_text; fallback translator not called


def test_raw_audio_never_persisted_in_db(tmp_path):
    from sqlmodel import Session, select
    from app.db.models import Draft

    sentinel = b"RIFF_UNIQUE_RAW_AUDIO_SENTINEL"
    app, voice, _ = _app(tmp_path)
    with TestClient(app) as c:
        app.state.voice = voice
        r = c.post(
            "/api/intake/draft",
            data={"session_id": "vs-priv", "language": "mr"},
            files={"audio": ("sample.wav", sentinel, "audio/wav")},
        )
    assert r.status_code == 200
    with Session(app.state.engine) as s:
        drafts = s.exec(select(Draft)).all()
        assert len(drafts) == 1
        assert "UNIQUE_RAW_AUDIO_SENTINEL" not in drafts[0].payload_json
        assert "reply_audio_b64" not in drafts[0].payload_json or '"reply_audio_b64":null' in drafts[0].payload_json


@pytest.mark.parametrize("audio, name", [
    (b"RIFF\x00\x00\x00\x00WAVEfmt ", "audio.wav"),
    (b"\x00\x00\x00\x18ftypM4A \x00\x00", "audio.m4a"),  # Android and iPhone recordings
    (b"\x1a\x45\xdf\xa3webm", "audio.webm"),
    (b"something else", "audio.wav"),
])
def test_groq_is_told_the_real_format_of_the_recording(audio, name):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content
        return httpx.Response(200, json={"text": "ok"})

    from app.voice.stt import GroqWhisperSTT

    GroqWhisperSTT(api_key="k", transport=httpx.MockTransport(handler)).transcribe(audio, language="hi")
    assert f'filename="{name}"'.encode() in seen["body"]
