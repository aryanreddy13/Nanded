"""Signature check, who is answered, repeats, limits. Nothing here logs or keeps a phone number."""
import hashlib
import hmac
import re
import time
from collections import OrderedDict, deque

from starlette.responses import JSONResponse


def sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def signature_ok(body: bytes, header: str | None, secret: str) -> bool:
    """Constant-time check of X-OpenWA-Signature. Without a secret on our side nothing is accepted."""
    return bool(secret and header) and hmac.compare_digest(sign(body, secret).encode(), header.strip().encode())


def hash_chat_id(chat_id: str, secret: str = "") -> str:
    """One-way SHA-256 of a chat. Keyed: phone numbers are few enough that a plain hash could be undone by trying them all."""
    return hmac.new(b"wa-chat-v1:" + secret.encode(), chat_id.strip().encode(), hashlib.sha256).hexdigest()


def should_ignore_message(msg: dict) -> bool:
    """Own messages, groups, channels, broadcasts and status posts are never answered. Anything unclear is ignored too."""
    chat = msg.get("chatId") or msg.get("from")
    if not isinstance(chat, str) or not chat or msg.get("fromMe") is not False:
        return True
    if msg.get("isGroup") or msg.get("isStatusBroadcast") or msg.get("hdCopyOf"):
        return True
    if msg.get("kind") not in (None, "individual"):
        return True
    return not chat.endswith(("@c.us", "@s.whatsapp.net", "@lid"))


def _indian(digits: str) -> str | None:
    """The last 10 digits of an Indian number; None for anything else."""
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if len(digits) == 10 and digits[0] in "6789" else None


def parse_allowed_numbers(raw: str | None) -> frozenset[str]:
    """Fail-closed: "none", "*", "all" and anything that is not an Indian mobile number allow nobody."""
    found = (_indian(re.sub(r"\D", "", part)) for part in re.split(r"[,;\n]", raw or "") if not re.search(r"[A-Za-z*]", part))
    return frozenset(n for n in found if n)


def sender_number(msg: dict) -> str | None:
    """The sender's 10 digits. A privacy id (@lid) names nobody, so there only the number OpenWA worked out counts."""
    phone = msg.get("senderPhone")
    if not phone:
        who = msg.get("from") or msg.get("chatId") or ""
        phone = who.split("@")[0].split(":")[0] if isinstance(who, str) and who.endswith(("@c.us", "@s.whatsapp.net")) else ""
    digits = re.sub(r"\D", "", str(phone))
    # WhatsApp always gives the country code: ten digits alone would be a number of another country
    return _indian(digits) if len(digits) == 12 else None


def is_sender_allowed(msg: dict, allowed: frozenset[str]) -> bool:
    number = sender_number(msg)
    return number is not None and number in allowed


class IdempotencyCache:
    """Remembers the last keys for a while; `seen` is True from the second time on."""

    def __init__(self, max_items: int = 5000, ttl_s: float = 86_400.0) -> None:
        self._max, self._ttl, self._at = max_items, ttl_s, OrderedDict()

    def seen(self, *keys: str | None) -> bool:
        now = time.monotonic()
        while self._at and next(iter(self._at.values())) < now - self._ttl:
            self._at.popitem(last=False)
        hashed = [hashlib.sha256(k.encode()).hexdigest() for k in keys if k]  # a message id contains the number
        again = any(k in self._at for k in hashed)
        for k in hashed:
            self._at.setdefault(k, now)
        while len(self._at) > self._max:
            self._at.popitem(last=False)
        return again


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_s: float = 60.0, max_keys: int = 5000) -> None:
        self._max, self._window, self._keys = max_requests, window_s, max_keys
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        hits = self._hits.setdefault(key, deque())
        self._hits.move_to_end(key)
        while len(self._hits) > self._keys:
            self._hits.popitem(last=False)
        while hits and hits[0] <= now - self._window:
            hits.popleft()
        if len(hits) >= self._max:
            return False
        hits.append(now)
        return True


class BodySizeLimitMiddleware:
    """Refuses a large body while it arrives, whatever its Content-Length says."""

    def __init__(self, app, max_bytes: int) -> None:
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        body, more = bytearray(), True
        while more:
            part = await receive()
            if part["type"] == "http.disconnect":
                return
            body += part.get("body", b"")
            more = part.get("more_body", False)
            if len(body) > self.max_bytes:
                return await JSONResponse({"detail": "request body too large"}, status_code=413)(scope, receive, send)
        given = False

        async def replay():
            nonlocal given
            if given:
                return await receive()
            given = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
