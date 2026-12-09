from typing import Any

from app.llm.base import LLMError, T, parse_or_raise


class OpenAIProvider:
    name = "openai"

    def __init__(self, model: str, client: Any = None, api_key: str | None = None):
        self.model = model
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, max_retries=1)
        self._client = client

    def structured(self, system: str, user: str, schema: type[T], *, timeout_s: float = 20) -> T:
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema(), "strict": False},
                },
                timeout=timeout_s,
            )
            message = resp.choices[0].message
            if getattr(message, "refusal", None):
                raise LLMError("model refused")
            raw = message.content
        except LLMError:
            raise
        except Exception as e:  # network, quota (429), timeout, auth: all become human review upstream
            raise LLMError(f"openai call failed: {type(e).__name__}") from e
        return parse_or_raise(raw, schema)
