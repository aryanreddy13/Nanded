"""Langfuse `mask` hook: redact every payload, strip GPS and raw media, and fail closed (RULE-6).

If redaction raises, or anything detectable survives it, the whole payload becomes DROPPED.
"""
import dataclasses
import json
import math
from typing import Any

from pydantic import BaseModel

from app.privacy.redact import contains_pii, redact

DROPPED = "[REDACTED_PAYLOAD_DROPPED]"
_STRIP_KEYS = {"lat", "lon", "lng", "latitude", "longitude", "gps", "coordinates",
               "attachment", "attachments", "audio", "image", "images", "file", "files", "raw_prompt", "prompt_raw",
               "phone", "citizen_phone"}


def _clean(value: Any) -> Any:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        value = dataclasses.asdict(value)
    elif isinstance(value, (set, frozenset)):
        value = list(value)
    if isinstance(value, str):
        return redact(value).text
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items() if str(k).lower() not in _STRIP_KEYS}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, (bytes, bytearray)):
        return None
    return value


def langfuse_mask(*, data: Any, **_: Any) -> Any:
    try:
        cleaned = _clean(data)
        if contains_pii(json.dumps(cleaned, ensure_ascii=False, default=str)):
            return DROPPED
        return cleaned
    except Exception:
        return DROPPED


def coarsen_location(lat: float, lon: float, domain) -> str:
    """Reduce exact GPS to the nearest known taluka (public dashboards never see coordinates)."""
    best, best_d = "UNKNOWN", math.inf
    for loc in domain.localities:
        d = (loc.lat - lat) ** 2 + (loc.lon - lon) ** 2
        if d < best_d:
            best, best_d = loc.taluka, d
    return best
