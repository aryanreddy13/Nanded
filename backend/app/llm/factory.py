from app.config import Settings
from app.llm.base import LLMProvider


def get_llm(settings: Settings) -> LLMProvider:
    provider = settings.llm_provider.lower()
    if provider == "openai":
        from app.llm.openai_provider import OpenAIProvider

        return OpenAIProvider(model=settings.llm_model, api_key=settings.openai_api_key)
    if provider == "gemini":
        from app.llm.gemini import GeminiProvider

        return GeminiProvider(model=settings.llm_model, api_key=settings.gemini_api_key)
    if provider == "groq":
        from app.llm.groq_provider import GroqProvider

        return GroqProvider(model=settings.llm_model, api_key=settings.groq_api_key)
    if provider == "fake":
        from app.llm.fake import FakeLLM

        return FakeLLM()
    raise ValueError(f"unknown LLM_PROVIDER {settings.llm_provider!r}")
