from typing import Any

from app.llm.base import LLMError, T, parse_or_raise


class GeminiProvider:
    name = "gemini"

    def __init__(self, model: str, client: Any = None, api_key: str | None = None):
        self.model = model
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
        self._client = client

    def structured(self, system: str, user: str, schema: type[T], *, timeout_s: float = 20) -> T:
        try:
            resp = self._client.models.generate_content(
                model=self.model,
                contents=user,
                config={
                    "system_instruction": system,
                    "response_mime_type": "application/json",
                    "response_schema": schema,
                    "http_options": {"timeout": int(timeout_s * 1000)},
                },
            )
            raw = resp.text
        except Exception as e:
            raise LLMError(f"gemini call failed: {type(e).__name__}") from e
        return parse_or_raise(raw, schema)
