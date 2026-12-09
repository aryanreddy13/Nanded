from typing import Any

from app.llm.openai_provider import OpenAIProvider


class GroqProvider(OpenAIProvider):
    """Groq exposes an OpenAI-compatible API; same contract, different base URL."""

    name = "groq"

    def __init__(self, model: str, client: Any = None, api_key: str | None = None, **kw):
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1", max_retries=0)
        super().__init__(model=model, client=client, **kw)
