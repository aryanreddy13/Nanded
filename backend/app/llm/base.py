"""LLM provider interface. Every LLM output is a validated Pydantic object; any failure is LLMError,
which callers turn into human review (RULE-12), never into an automatic action."""
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Provider unavailable, timed out, refused, or returned output that fails the schema."""


class LLMProvider(Protocol):
    name: str
    model: str

    def structured(self, system: str, user: str, schema: type[T], *, timeout_s: float = 20) -> T: ...


def parse_or_raise(raw: str | None, schema: type[T]) -> T:
    if not raw:
        raise LLMError("empty response")
    try:
        return schema.model_validate_json(raw)
    except ValidationError as e:
        raise LLMError(f"schema validation failed: {e.error_count()} error(s)") from e


class UnavailableLLM:
    """Used when no provider can be built (missing key, bad config): every call fails, so every
    decision falls back to human review (RULE-12)."""

    name = "unavailable"

    def __init__(self, reason: str = "no LLM configured"):
        self.model = "none"
        self.reason = reason

    def structured(self, system: str, user: str, schema: type[T], *, timeout_s: float = 20) -> T:
        raise LLMError(self.reason)
