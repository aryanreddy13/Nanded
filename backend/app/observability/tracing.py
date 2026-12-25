"""One Langfuse span per agent node, masked before anything leaves the process (RULE-6).

No keys configured -> every span is a no-op. A payload the mask drops -> no span at all.
"""
import logging
import threading
from contextlib import contextmanager, nullcontext
from functools import lru_cache
from typing import Any

from app.config import get_settings
from app.privacy.mask import DROPPED, langfuse_mask

log = logging.getLogger(__name__)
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


def _public_traces() -> bool:
    return bool(get_settings().langfuse_public_traces)


def _trace_id(client, trace_key: str) -> str:
    return client.create_trace_id(seed=f"nyaya-grievance:{trace_key}")


def trace_url(trace_key: str) -> str | None:
    client = get_langfuse()
    if client is None:
        return None
    try:
        return client.get_trace_url(trace_id=_trace_id(client, trace_key))
    except Exception as e:  # tracing never breaks a request
        log.warning("no trace link (%s)", type(e).__name__)
        return None


def _trace_attrs(trace_key: str | None):
    """Name the grievance's trace; harmless no-op if the SDK lacks propagate_attributes."""
    if not trace_key:
        return nullcontext()
    try:
        from langfuse import propagate_attributes

        return propagate_attributes(trace_name=f"grievance {trace_key}")
    except Exception:
        return nullcontext()


@contextmanager
def span(name: str, *, input: dict, metadata: dict | None = None, trace_key: str | None = None):
    """trace_key (the grievance id) groups every span of that grievance into ONE trace via a
    deterministic trace id. LANGFUSE_PUBLIC_TRACES=true marks those traces public (demo links);
    content is masked either way."""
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
    kw = {"name": name, "as_type": "span", "input": masked_input, "metadata": masked_meta}
    if trace_key:
        kw["trace_context"] = {"trace_id": _trace_id(client, trace_key)}
    with _trace_attrs(trace_key), client.start_as_current_observation(**kw) as inner:
        if trace_key and _public_traces():
            client.set_current_trace_as_public()
        yield _MaskedSpan(inner)
