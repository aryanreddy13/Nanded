"""One Langfuse span per agent node, masked before anything leaves the process (RULE-6).

No keys configured -> every span is a no-op. A payload the mask drops -> no span at all.
"""
import threading
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from app.config import get_settings
from app.privacy.mask import DROPPED, langfuse_mask

_dropped = 0
_dropped_lock = threading.Lock()


def dropped_count() -> int:
    return _dropped


def _count_drop() -> None:
    global _dropped
    with _dropped_lock:
        _dropped += 1


@lru_cache
def get_langfuse():
    s = get_settings()
    if not (s.langfuse_public_key and s.langfuse_secret_key):
        return None
    from langfuse import Langfuse

    return Langfuse(
        public_key=s.langfuse_public_key,
        secret_key=s.langfuse_secret_key,
        host=s.langfuse_host,
        mask=langfuse_mask,
        mask_otel_spans=mask_otel_spans,
    )


_GPS_HINTS = ("lat", "lon", "lng", "latitude", "longitude", "gps")


def mask_otel_spans(*, params):
    """Second layer for raw OpenTelemetry attributes (e.g. third-party LLM instrumentation).

    Every string attribute is redacted; GPS-like keys are deleted. Raising here makes Langfuse drop
    the whole export batch, which is the fail-closed behaviour we want (RULE-6).
    """
    from langfuse.types import MaskOtelSpansResult, OtelSpanPatch

    patches = {}
    for identifier, span_data in params.spans.items():
        updates, deletes = {}, []
        for key, value in span_data.attributes.items():
            last = key.lower().rsplit(".", 1)[-1]
            if last in _GPS_HINTS:
                deletes.append(key)
                continue
            if isinstance(value, str):
                cleaned = langfuse_mask(data=value)
                if cleaned != value:
                    updates[key] = cleaned
        if updates or deletes:
            patches[identifier] = OtelSpanPatch(set_attributes=updates, delete_attributes=tuple(deletes))
    return MaskOtelSpansResult(span_patches=patches)


class _NoopSpan:
    def update(self, **_: Any) -> None:
        return None


class _MaskedSpan:
    def __init__(self, inner):
        self._inner = inner

    def update(self, **kw: Any) -> None:
        masked = {k: (langfuse_mask(data=v) if k in ("output", "metadata", "input") else v) for k, v in kw.items()}
        self._inner.update(**masked)


@contextmanager
def span(name: str, *, input: dict, metadata: dict | None = None):
    client = get_langfuse()
    if client is None:
        yield _NoopSpan()
        return
    masked_input = langfuse_mask(data=input)
    masked_meta = langfuse_mask(data=metadata or {})
    if masked_input == DROPPED or masked_meta == DROPPED:
        _count_drop()
        yield _NoopSpan()
        return
    with client.start_as_current_observation(name=name, as_type="span", input=masked_input, metadata=masked_meta) as inner:
        yield _MaskedSpan(inner)
