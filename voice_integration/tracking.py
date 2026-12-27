"""Voice-only status lookup for Nyaya Setu. Uses the existing public status API."""
import asyncio
import hashlib
import hmac
import logging
import re
import time
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, field_validator

_LANG = {"en": 0, "hi": 1, "mr": 2}
_TEXT = {
    "SUBMITTED": ("Your complaint has been received.",
                  "आपकी शिकायत मिल गई है।", "तुमची तक्रार मिळाली आहे."),
    "ASSIGNED": ("Your complaint has been assigned to an officer.",
                 "आपकी शिकायत एक अधिकारी को सौंपी गई है।", "तुमची तक्रार एका अधिकाऱ्याकडे सोपवली आहे."),
    "IN_PROGRESS": ("Work on your complaint is in progress.",
                    "आपकी शिकायत पर काम चल रहा है।", "तुमच्या तक्रारीवर काम सुरू आहे."),
    "PROVISIONALLY_CLOSED": ("Your complaint is marked as temporarily closed. Final closure is pending.",
                             "आपकी शिकायत अस्थायी रूप से बंद है। अंतिम पुष्टि अभी बाकी है।",
                             "तुमची तक्रार तात्पुरती बंद केली आहे. अंतिम पुष्टी बाकी आहे."),
    "CLOSED": ("Your complaint is marked as closed.",
               "रिकॉर्ड में आपकी शिकायत बंद दिखाई गई है।", "नोंदीनुसार तुमची तक्रार बंद आहे."),
    "REOPENED": ("Your complaint has been reopened.",
                 "आपकी शिकायत दोबारा खोली गई है।", "तुमची तक्रार पुन्हा उघडली आहे."),
    "HUMAN_REVIEW": ("Your complaint is waiting for staff review.",
                     "आपकी शिकायत कर्मचारियों की समीक्षा के लिए भेजी गई है।",
                     "तुमची तक्रार कर्मचाऱ्यांकडे तपासणीसाठी पाठवली आहे."),
    "unavailable": ("I can't provide a status for that number by voice. Please check the number or use Track Complaint.",
                    "इस नंबर की स्थिति कॉल पर उपलब्ध नहीं है। नंबर जाँच लें या वेबसाइट पर शिकायत की स्थिति देखें।",
                    "या क्रमांकाची स्थिती कॉलवर उपलब्ध नाही. क्रमांक तपासा किंवा वेबसाइटवर तक्रारीची स्थिती पहा."),
    "invalid_id": ("Please repeat the full complaint number one digit at a time, including zeros.",
                   "कृपया पूरा शिकायत नंबर शून्य सहित एक-एक अंक करके दोहराएँ।",
                   "कृपया शून्यांसह संपूर्ण तक्रार क्रमांक एकेक अंक सांगून पुन्हा द्या."),
}
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


class TrackInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    interaction_id: str = Field(min_length=1, max_length=256)
    grievance_id: str = Field(max_length=64)
    language: Literal["en", "hi", "mr"]
    confirmed: StrictBool

    @field_validator("confirmed", mode="before")
    @classmethod
    def _coerce_exact_bool_string(cls, v):
        if isinstance(v, str):
            norm = v.strip().lower()
            if norm == "true":
                return True
            if norm == "false":
                return False
        return v


_LOG = logging.getLogger("uvicorn.error")
_REASONS = {"bool_type", "string_type", "string_too_short", "string_too_long",
            "literal_error", "missing", "extra_forbidden", "json_invalid",
            "model_type", "model_attributes_type", "dict_type"}
_TYPES = {str:"str", int:"int", bool:"bool", float:"float", bytes:"bytes",
          dict:"object", list:"array", type(None):"null"}


def _diagnose(stage, errors):
    # Never log raw locations, unknown keys, inputs, exception text or headers.
    tags = []
    for item in errors[:8]:
        loc = item.get("loc", ())
        field = next((part for part in loc if part in
                      ("interaction_id", "grievance_id", "language", "confirmed")), None)
        reason = item.get("type")
        reason = reason if reason in _REASONS else "other"
        if field is None:
            field = "extra" if reason == "extra_forbidden" else (
                loc[0] if loc and loc[0] in ("query","body","header","path","cookie") else "body")
        kind = "absent" if reason == "missing" else _TYPES.get(type(item.get("input")), "other")
        tags.append(f"{field}:{reason}:{kind}")
    _LOG.warning("voice_track_422 stage=%s issues=%s", stage, ",".join(tags))


class _TrackRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def checked(request: Request):
            try:
                return await original(request)
            except RequestValidationError as exc:
                _diagnose("dependency", exc.errors())
                raise HTTPException(422, "Invalid tracking request") from None
        return checked


def _canonical(raw: str) -> str | None:
    value = raw.translate(_DIGITS).replace(" ", "")
    match = re.fullmatch(r"(?:[Nn][Ss]-?)?([0-9]{6,12})", value)
    if not match:
        return None
    digits = match[1]
    if not int(digits) or (len(digits) > 6 and digits.startswith("0")):
        return None
    return "NS-" + digits


def make_tracking_router(*, backend_base_url: str, api_key: str,
                         transport: httpx.AsyncBaseTransport | None = None) -> APIRouter:
    """Register once per app. Use the existing server-side voice key and trusted backend origin."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("Voice key required")
    url = httpx.URL(backend_base_url)
    if (url.scheme not in ("https", "http") or not url.host or url.userinfo
            or url.query or url.fragment or url.path != "/"):
        raise ValueError("Expected a backend origin without a path or credentials")
    router = APIRouter(route_class=_TrackRoute)
    # The adapter's existing global rate limits must also cover this route.
    windows: dict[bytes, tuple[float, int]] = {}
    lock = asyncio.Lock()

    async def limit(interaction: str) -> None:
        key = hashlib.sha256(interaction.encode()).digest()
        async with lock:
            now = time.monotonic()
            while windows and next(iter(windows.values()))[0] <= now:
                del windows[next(iter(windows))]
            expires, count = windows.get(key, (now + 300, 0))
            if count >= 5 or (not count and len(windows) >= 4096):
                raise HTTPException(429, "Lookup limit reached")
            windows[key] = (expires, count + 1)

    @router.post("/voice/track", include_in_schema=False)
    async def track(request: Request):
        keys = request.headers.getlist("x-api-key")
        if len(keys) != 1 or not hmac.compare_digest(keys[0].encode(), api_key.encode()):
            raise HTTPException(401, "Unauthorized")
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > 16384:
                raise HTTPException(413, "Request too large")
            body.extend(part)
        try:
            query = TrackInput.model_validate_json(bytes(body))
        except ValidationError as exc:
            _diagnose("body", exc.errors(include_url=False, include_context=False))
            raise HTTPException(422, "Invalid tracking request") from None
        if not query.confirmed:
            _LOG.warning("voice_track_422 stage=confirmation issues=confirmed:not_confirmed:bool")
            raise HTTPException(422, "Confirm the number first")
        await limit(query.interaction_id)

        def reply(outcome: str, status: str | None = None):
            return JSONResponse({"outcome": outcome, "status": status,
                                 "reply_text": _TEXT[status or outcome][_LANG[query.language]]},
                                headers={"Cache-Control": "no-store"})

        gid = _canonical(query.grievance_id)
        if not gid:
            return reply("invalid_id")
        try:
            async with httpx.AsyncClient(transport=transport, trust_env=False,
                                         follow_redirects=False, timeout=httpx.Timeout(6, connect=2)) as client:
                result = await client.get(url.join("/api/grievances/" + gid))
            if result.status_code in (403, 404):
                return reply("unavailable")
            if result.status_code != 200:
                raise HTTPException(502, "Status service unavailable")
            row = result.json()
        except httpx.TimeoutException:
            raise HTTPException(504, "Status service timed out") from None
        except (httpx.HTTPError, ValueError, RecursionError):
            raise HTTPException(502, "Status service unavailable") from None
        if not isinstance(row, dict) or row.get("grievance_id") != gid:
            raise HTTPException(502, "Invalid status response")
        category = row.get("category_id")
        if (row.get("sensitive") is not False or not isinstance(category, str)
                or not category.strip() or row.get("protected_case", False) is not False):
            return reply("unavailable")
        status = row.get("status")
        if not isinstance(status, str) or not status.isupper() or status not in _TEXT:
            raise HTTPException(502, "Unknown status")
        return reply("found", status)

    return router
