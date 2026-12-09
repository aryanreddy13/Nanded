import time
from typing import Any

from app.llm.base import LLMError, T, parse_or_raise, retry_after_seconds, retryable_429


class OpenAIProvider:
    name = "openai"

    def __init__(self, model: str, client: Any = None, api_key: str | None = None, max_retries: int = 4,
                 base_delay: float = 2.0, max_delay: float = 30.0, sleep=None):
        self.model = model
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, max_retries=0)  # we own the 429 policy (free tiers rate-limit)
        self._client = client
        self.max_retries, self.base_delay, self.max_delay = max_retries, base_delay, max_delay
        self._sleep = sleep or time.sleep

    def _create(self, **kw):
        for attempt in range(self.max_retries + 1):
            try:
                return self._client.chat.completions.create(**kw)
            except Exception as e:
                if not retryable_429(e) or attempt == self.max_retries:
                    raise
                wait = retry_after_seconds(e)
                self._sleep(min(self.max_delay, wait if wait is not None else self.base_delay * 2 ** attempt))

    def structured(self, system: str, user: str, schema: type[T], *, timeout_s: float = 20) -> T:
        try:
            resp = self._create(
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
