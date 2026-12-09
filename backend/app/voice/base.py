"""Voice pipeline interfaces (STT -> translate -> TTS) and shared types."""
from typing import Literal, Protocol

from pydantic import BaseModel

LangCode = Literal["mr", "hi", "en"]


class VoiceError(Exception):
    """Raised when a voice provider fails or is unavailable (triggers RULE-12 text fallback)."""


class Transcript(BaseModel):
    text: str
    language: LangCode = "en"
    confidence: float = 0.0


class SpeechToText(Protocol):
    name: str

    def transcribe(self, audio: bytes, language: str | None = None) -> Transcript: ...


class Translator(Protocol):
    name: str

    def translate(self, text: str, src: str, dst: str = "en") -> str: ...


class TextToSpeech(Protocol):
    name: str

    def synthesize(self, text: str, language: str = "en") -> bytes: ...
