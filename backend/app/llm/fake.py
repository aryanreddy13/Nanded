"""Deterministic provider for tests and offline demos. Records every call it receives."""
from collections.abc import Callable
from typing import Any

from app.llm.base import LLMError, T


class FakeLLM:
    name = "fake"

    def __init__(self, responses: dict[type, list | Callable] | None = None, raise_error: Exception | None = None,
                 model: str = "fake-1"):
        self.model = model
        self._responses: dict[type, Any] = {k: (list(v) if isinstance(v, list) else v) for k, v in (responses or {}).items()}
        self._raise = raise_error
        self.calls: list[dict] = []

    def structured(self, system: str, user: str, schema: type[T], *, timeout_s: float = 20) -> T:
        self.calls.append({"system": system, "user": user, "schema": schema.__name__})
        if self._raise is not None:
            raise self._raise
        source = self._responses.get(schema)
        if source is None:
            raise LLMError(f"no scripted response for {schema.__name__}")
        if callable(source):
            return source(system, user)
        if not source:
            raise LLMError(f"scripted responses for {schema.__name__} exhausted")
        return source.pop(0) if len(source) > 1 else source[0]
