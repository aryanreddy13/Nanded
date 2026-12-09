from app.config import Settings
from app.llm.base import LLMProvider


DEFAULT_MODEL = {"openai": "gpt-5.4-mini", "gemini": "gemini-2.5-flash", "groq": "llama-3.3-70b-versatile"}
_FAMILY = {"openai": ("gpt-", "o1", "o3", "o4"), "gemini": ("gemini-",)}


def model_for(provider: str, model: str) -> str:
    """Use the provider's default when LLM_MODEL plainly belongs to another provider (e.g. after switching)."""
    prefixes = _FAMILY.get(provider)
    if prefixes and not model.lower().startswith(prefixes):
        return DEFAULT_MODEL[provider]
    return model or DEFAULT_MODEL.get(provider, model)


def get_llm(settings: Settings) -> LLMProvider:
    provider = settings.llm_provider.lower()
    model = model_for(provider, settings.llm_model)
    if provider == "openai":
        from app.llm.openai_provider import OpenAIProvider

        return OpenAIProvider(model=model, api_key=settings.openai_api_key)
    if provider == "gemini":
        from app.llm.gemini import GeminiProvider

        return GeminiProvider(model=model, api_key=settings.gemini_api_key)
    if provider == "groq":
        from app.llm.groq_provider import GroqProvider

        return GroqProvider(model=model, api_key=settings.groq_api_key)
    if provider == "fake":
        from app.llm.fake import FakeLLM

        return FakeLLM()
    raise ValueError(f"unknown LLM_PROVIDER {settings.llm_provider!r}")
