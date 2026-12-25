"""Speech-to-text providers. Default: Groq Whisper (whisper-large-v3-turbo); GoogleSTT secondary; optional local Whisper."""
import io
import subprocess

import httpx

from app.voice.base import SpeechToText, Transcript, VoiceError
from app.voice.languages import normalize_lang, provider_code

_SUPPORTED_MAGIC = (b"RIFF", b"fLaC", b"FORM")


def _ensure_wav(audio: bytes) -> bytes:
    """SpeechRecognition accepts WAV/FLAC/AIFF. Convert other formats (e.g. webm/opus) via ffmpeg if installed."""
    if len(audio) >= 4 and audio[:4] in _SUPPORTED_MAGIC:
        return audio
    try:
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", "pipe:0", "-ar", "16000", "-ac", "1", "-f", "wav", "pipe:1"],
            input=audio,
            capture_output=True,
            timeout=15,
        )
    except FileNotFoundError as e:
        raise VoiceError("Unsupported audio format (need WAV/FLAC/AIFF or ffmpeg installed)") from e
    except Exception as e:
        raise VoiceError(f"Audio conversion failed: {type(e).__name__}") from e
    if proc.returncode != 0 or not proc.stdout:
        raise VoiceError("Unsupported audio format; could not convert to WAV via ffmpeg")
    return proc.stdout


class GoogleSTT:
    """Sends audio bytes to Google Web Speech API via SpeechRecognition."""

    name = "google"

    def transcribe(self, audio: bytes, language: str | None = None) -> Transcript:
        if not audio:
            raise VoiceError("empty audio payload")
        try:
            import speech_recognition as sr
        except ImportError as e:
            raise VoiceError("SpeechRecognition not installed") from e

        wav_bytes = _ensure_wav(audio)
        lang = normalize_lang(language, default="mr")
        stt_lang = provider_code(lang, "stt")
        rec = sr.Recognizer()
        try:
            with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
                recorded = rec.record(source)
            text = rec.recognize_google(recorded, language=stt_lang)
        except Exception as e:
            raise VoiceError(f"Google STT failed: {type(e).__name__}") from e
        if not text or not text.strip():
            raise VoiceError("empty transcript")
        return Transcript(text=text.strip(), language=lang, confidence=0.85)


def _upload_name(audio: bytes) -> tuple[str, str]:
    """File name and type by content: Whisper goes by the name, and phones record M4A, browsers WAV or WebM."""
    if audio[4:8] == b"ftyp":
        return "audio.m4a", "audio/mp4"
    if audio[:4] == b"\x1a\x45\xdf\xa3":
        return "audio.webm", "audio/webm"
    return "audio.wav", "audio/wav"


class GroqWhisperSTT:
    """Default server-side STT using Groq whisper-large-v3-turbo with optional secondary fallback."""

    name = "groq"
    URL = "https://api.groq.com/openai/v1/audio/transcriptions"

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "whisper-large-v3-turbo",
        fallback: SpeechToText | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.api_key = api_key
        self.model = model
        self.fallback = fallback
        self._transport = transport

    def transcribe(self, audio: bytes, language: str | None = None) -> Transcript:
        if not audio:
            raise VoiceError("empty audio payload")
        lang = normalize_lang(language, default="mr")
        if self.api_key:
            name, mime = _upload_name(audio)
            try:
                kw = {"transport": self._transport} if self._transport else {}
                with httpx.Client(timeout=12.0, **kw) as client:
                    resp = client.post(
                        self.URL,
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        data={"model": self.model, "language": lang},
                        files={"file": (name, audio, mime)},
                    )
                if resp.status_code == 200:
                    text = (resp.json().get("text") or "").strip()
                    if text:
                        return Transcript(text=text, language=lang, confidence=0.9)
            except Exception:
                pass
        if self.fallback is not None:
            return self.fallback.transcribe(audio, language=language)
        raise VoiceError("Groq Whisper STT failed and no fallback succeeded")


class WhisperSTT:
    """Optional local faster-whisper STT (no external audio upload)."""

    name = "whisper"

    def __init__(self, model_size: str = "small"):
        self.model_size = model_size
        self._model = None

    def transcribe(self, audio: bytes, language: str | None = None) -> Transcript:
        if not audio:
            raise VoiceError("empty audio payload")
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise VoiceError("faster-whisper not installed") from e
        if self._model is None:
            self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
        lang = normalize_lang(language) if language else None
        try:
            segments, info = self._model.transcribe(io.BytesIO(audio), language=lang)
            text = " ".join(s.text.strip() for s in segments).strip()
        except Exception as e:
            raise VoiceError(f"Whisper STT failed: {type(e).__name__}") from e
        if not text:
            raise VoiceError("empty transcript")
        detected = normalize_lang(getattr(info, "language", None) or lang, default="en")
        return Transcript(text=text, language=detected, confidence=0.85)
