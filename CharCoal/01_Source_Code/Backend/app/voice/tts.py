"""Text-to-speech providers. Default: gTTS (Google TTS endpoint)."""
import io

from app.voice.base import VoiceError
from app.voice.languages import normalize_lang, provider_code


class GTTSProvider:
    """Generates MP3 audio via gTTS (sends text to Google TTS)."""

    name = "gtts"

    def synthesize(self, text: str, language: str = "en") -> bytes:
        if not text.strip():
            raise VoiceError("empty text for TTS")
        try:
            from gtts import gTTS
        except ImportError as e:
            raise VoiceError("gTTS not installed") from e
        tts_lang = provider_code(normalize_lang(language), "tts")
        buf = io.BytesIO()
        try:
            gTTS(text=text, lang=tts_lang).write_to_fp(buf)
        except Exception as e:
            raise VoiceError(f"gTTS failed: {type(e).__name__}") from e
        return buf.getvalue()
