"""Extension 05: Redis temporary memory layer with a strict 24-hour TTL.

Redis temporarily stores unfinished grievance drafts, dynamic intake answers, pending citizen
interactions, temporary officer work-in-progress, and reminder coordination markers.

Non-negotiable rules:
- Every temporary record carries a strict TTL (default 86,400 s = 24 hours).
- TTL is refreshed on active update or resume.
- Ownership is ALWAYS validated before get, update, or delete.
- Redis is NEVER the source of truth for official grievances, evidence, audit history, or deadlines.
- If Redis is unavailable, writes raise TempStateUnavailable (never claim saved when write failed!).
- Losing or expiring Redis data never closes, rejects, or resolves a grievance.
"""
import json
import logging
import secrets
import threading
import time
from typing import Any

log = logging.getLogger("nyaya.temp_state")
DEFAULT_TTL_S = 24 * 60 * 60  # 24 hours
PREFIX = "nyaya:tmp"


class TempStateUnavailable(RuntimeError):
    """Raised when the temporary store cannot persist or read state."""


class TempStateForbidden(PermissionError):
    """Raised when a caller attempts to access another user's temporary record."""


def new_temp_id() -> str:
    """Unpredictable URL-safe identifier for a temporary draft/interaction."""
    return secrets.token_urlsafe(18)


def _key(scope: str, item_id: str) -> str:
    return f"{PREFIX}:{scope}:{item_id}"


class MemoryTempStore:
    """In-process TTL store used when REDIS_URL is unset or in hermetic unit tests."""
    kind = "memory"

    def __init__(self, ttl_s: int = DEFAULT_TTL_S, clock=time.monotonic) -> None:
        self.ttl_s = int(ttl_s)
        self._clock = clock
        self._data: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()
        self.available = True

    def _check_up(self) -> None:
        if not self.available:
            raise TempStateUnavailable("temporary state store is unavailable")

    def _prune(self, key: str) -> None:
        item = self._data.get(key)
        if item is not None and self._clock() >= item[1]:
            self._data.pop(key, None)

    def put(self, scope: str, item_id: str, owner_id: str, payload: dict[str, Any], ttl_s: int | None = None) -> dict[str, Any]:
        self._check_up()
        ttl = int(ttl_s if ttl_s is not None else self.ttl_s)
        k = _key(scope, item_id)
        with self._lock:
            self._prune(k)
            existing = self._data.get(k)
            if existing is not None:
                rec = json.loads(existing[0])
                if rec.get("owner_id") != owner_id:
                    raise TempStateForbidden("not authorised to modify this temporary record")
            record = {
                "owner_id": owner_id,
                "payload": payload,
                "updated_at": time.time(),
                "ttl_s": ttl,
            }
            self._data[k] = (json.dumps(record, default=str), self._clock() + ttl)
        return {"expires_in_s": ttl, "updated_at": record["updated_at"]}

    def get(self, scope: str, item_id: str, owner_id: str, refresh_ttl: bool = True) -> dict[str, Any] | None:
        self._check_up()
        k = _key(scope, item_id)
        with self._lock:
            self._prune(k)
            item = self._data.get(k)
            if item is None:
                return None
            raw, exp = item
            rec = json.loads(raw)
            if rec.get("owner_id") != owner_id:
                raise TempStateForbidden("not authorised to access this temporary record")
            ttl = int(rec.get("ttl_s") or self.ttl_s)
            if refresh_ttl:
                self._data[k] = (raw, self._clock() + ttl)
                remaining = ttl
            else:
                remaining = max(0, int(exp - self._clock()))
        return {"payload": rec.get("payload", {}), "expires_in_s": remaining, "updated_at": rec.get("updated_at")}

    def delete(self, scope: str, item_id: str, owner_id: str) -> bool:
        self._check_up()
        k = _key(scope, item_id)
        with self._lock:
            self._prune(k)
            item = self._data.get(k)
            if item is None:
                return False
            rec = json.loads(item[0])
            if rec.get("owner_id") != owner_id:
                raise TempStateForbidden("not authorised to delete this temporary record")
            self._data.pop(k, None)
            return True

    def clear(self) -> None:
        """Simulate Redis restart / flush (official DB records remain intact)."""
        with self._lock:
            self._data.clear()

    def close(self) -> None:
        pass


class RedisTempStore:
    """Redis-backed temporary state store with strict 24-hour TTL."""
    kind = "redis"

    def __init__(self, url: str, ttl_s: int = DEFAULT_TTL_S) -> None:
        import redis

        self.ttl_s = int(ttl_s)
        self._error = redis.RedisError
        self.client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2.0, socket_connect_timeout=1.0)

    def put(self, scope: str, item_id: str, owner_id: str, payload: dict[str, Any], ttl_s: int | None = None) -> dict[str, Any]:
        ttl = int(ttl_s if ttl_s is not None else self.ttl_s)
        k = _key(scope, item_id)
        try:
            raw = self.client.get(k)
            if raw:
                rec = json.loads(raw)
                if rec.get("owner_id") != owner_id:
                    raise TempStateForbidden("not authorised to modify this temporary record")
            record = {
                "owner_id": owner_id,
                "payload": payload,
                "updated_at": time.time(),
                "ttl_s": ttl,
            }
            self.client.set(k, json.dumps(record, default=str), ex=ttl)
            return {"expires_in_s": ttl, "updated_at": record["updated_at"]}
        except TempStateForbidden:
            raise
        except self._error as e:
            log.warning("temp state write failed (%s)", type(e).__name__)
            raise TempStateUnavailable("temporary state store is unavailable") from e

    def get(self, scope: str, item_id: str, owner_id: str, refresh_ttl: bool = True) -> dict[str, Any] | None:
        k = _key(scope, item_id)
        try:
            raw = self.client.get(k)
            if not raw:
                return None
            rec = json.loads(raw)
            if rec.get("owner_id") != owner_id:
                raise TempStateForbidden("not authorised to access this temporary record")
            ttl = int(rec.get("ttl_s") or self.ttl_s)
            if refresh_ttl:
                self.client.expire(k, ttl)
                remaining = ttl
            else:
                remaining = max(0, int(self.client.ttl(k)))
            return {"payload": rec.get("payload", {}), "expires_in_s": remaining, "updated_at": rec.get("updated_at")}
        except TempStateForbidden:
            raise
        except (self._error, ValueError, TypeError) as e:
            log.warning("temp state read failed (%s)", type(e).__name__)
            raise TempStateUnavailable("temporary state store is unavailable") from e

    def delete(self, scope: str, item_id: str, owner_id: str) -> bool:
        k = _key(scope, item_id)
        try:
            raw = self.client.get(k)
            if not raw:
                return False
            rec = json.loads(raw)
            if rec.get("owner_id") != owner_id:
                raise TempStateForbidden("not authorised to delete this temporary record")
            return bool(self.client.delete(k))
        except TempStateForbidden:
            raise
        except self._error as e:
            log.warning("temp state delete failed (%s)", type(e).__name__)
            raise TempStateUnavailable("temporary state store is unavailable") from e

    def clear(self) -> None:
        """Delete only nyaya:tmp:* keys (never touches permanent DB)."""
        try:
            keys = list(self.client.scan_iter(match=f"{PREFIX}:*"))
            if keys:
                self.client.delete(*keys)
        except self._error as e:
            log.warning("temp state clear failed (%s)", type(e).__name__)

    def close(self) -> None:
        try:
            self.client.close()
        except Exception:
            pass


def get_temp_store(url: str | None, ttl_s: int = DEFAULT_TTL_S):
    if (url or "").strip():
        try:
            return RedisTempStore(url.strip(), ttl_s=ttl_s)
        except Exception as e:
            log.warning("falling back to memory temp store (%s)", type(e).__name__)
    return MemoryTempStore(ttl_s=ttl_s)
