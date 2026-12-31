"""Hermetic fake voice providers for tests (no network, deterministic)."""
from app.voice.base import Transcript, VoiceError
from app.voice.languages import normalize_lang


class FakeSTT:
    name = "fake"

    def __init__(self, transcript: Transcript | None = None, *, raise_error: Exception | None = None):
        self._transcript = transcript or Transcript(text="pothole on main road in Loha", language="en", confidence=0.9)
        self._raise_error = raise_error
        self.calls: list[tuple[int, str | None]] = []

    def transcribe(self, audio: bytes, language: str | None = None) -> Transcript:
        self.calls.append((len(audio), language))
        if self._raise_error:
            raise self._raise_error
        if not audio:
            raise VoiceError("empty audio")
        return self._transcript


class FakeTranslator:
    name = "fake"

    def __init__(self, mapping: dict[str, str] | None = None, *, raise_error: Exception | None = None):
        self._mapping = mapping or {}
        self._raise_error = raise_error
        self.calls: list[tuple[str, str, str]] = []

    def translate(self, text: str, src: str, dst: str = "en") -> str:
        self.calls.append((text, src, dst))
        if self._raise_error:
            raise self._raise_error
        return self._mapping.get(text, text)


class FakeTTS:
    name = "fake"

    def __init__(self, audio: bytes = b"ID3fakemp3", *, raise_error: Exception | None = None):
        self._audio = audio
        self._raise_error = raise_error
        self.calls: list[tuple[str, str]] = []

    def synthesize(self, text: str, language: str = "en") -> bytes:
        lang = normalize_lang(language)
        self.calls.append((text, lang))
        if self._raise_error:
            raise self._raise_error
        return self._audio
