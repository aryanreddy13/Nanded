"""Translation providers. Default: `translate` library; optional LLM translator."""
from app.voice.base import VoiceError
from app.voice.languages import normalize_lang, provider_code


class LibTranslator:
    """Uses the `translate` package (MyMemory/external endpoint)."""

    name = "lib"

    def translate(self, text: str, src: str, dst: str = "en") -> str:
        s, d = normalize_lang(src), normalize_lang(dst)
        if s == d or not text.strip():
            return text
        try:
            from translate import Translator as PyTranslator
        except ImportError as e:
            raise VoiceError("translate package not installed") from e
        try:
            out = PyTranslator(from_lang=provider_code(s, "translate"), to_lang=provider_code(d, "translate")).translate(text)
            return str(out).strip()
        except Exception as e:
            raise VoiceError(f"translation failed: {type(e).__name__}") from e


class LLMTranslator:
    """Translates using the configured LLMProvider (for offline/self-hosted or unified LLM setups)."""

    name = "llm"

    def __init__(self, llm):
        self.llm = llm

    def translate(self, text: str, src: str, dst: str = "en") -> str:
        from app.llm.base import LLMError
        from app.llm.schemas import ReplyDraftLLM

        s, d = normalize_lang(src), normalize_lang(dst)
        if s == d or not text.strip():
            return text
        try:
            out = self.llm.structured(
                f"Translate faithfully from {s} to {d}. Keep placeholders like [PHONE] unchanged.",
                text,
                ReplyDraftLLM,
            )
            return out.text.strip()
        except LLMError as e:
            raise VoiceError(f"LLM translation failed: {e}") from e
