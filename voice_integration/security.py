"""Authentication, rate limiting, request limits, and persistent draft binding helpers."""
import asyncio
import hashlib
import hmac
import json
import os
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path

from fastapi import Header, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


def hash_session_key(interaction_id: str, complaint_ref: str) -> str:
    """Derive a deterministic, PII-free backend session_id (<= 40 chars) from interaction + complaint ref."""
    raw = f"{interaction_id.strip()}\x00{complaint_ref.strip()}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()[:32]
    return f"srv-{digest}"


def short_log_id(session_key: str) -> str:
    """Short non-reversible correlation tag safe for logs."""
    return hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:8]


def verify_api_key(request: Request, x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
    expected = request.app.state.settings.api_key
    if not expected or len(expected) < 24:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="voice integration API key is not configured",
        )
    if not x_api_key or not hmac.compare_digest(x_api_key.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or missing API key",
        )
    return "authorized"


class SlidingWindowRateLimiter:
    """In-memory per-client sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_s: float) -> None:
        self._max_requests = max_requests
        self._window_s = window_s
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self._window_s
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self._max_requests:
                return False
            q.append(now)
            return True


class SessionLockPool:
    """Per-session async locks so concurrent turns on the same complaint serialize cleanly
    while different calls and different complaint_refs execute in parallel."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    def get(self, session_key: str) -> asyncio.Lock:
        lock = self._locks.get(session_key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[session_key] = lock
        return lock


@dataclass
class DraftBinding:
    session_key: str
    draft_id: str
    created_at: float
    updated_at: float
    submitted: bool = False
    grievance_id: str | None = None
    grievance_status: str | None = None
    protected_case: bool = False
    backend_session: str = ""  # whose draft it is for the backend, if it began in an earlier call
    language: str = "en"


class DraftRegistry:
    """Binding registry between (interaction_id, complaint_ref) hash and backend draft_id.

    Optionally persists ONLY the pointer metadata (no complaint text, no phone numbers,
    no PII, no grievance records) to a git-ignored JSON file so active unfinished drafts
    survive restarts of the voice integration service.
    """

    def __init__(self, store_path: Path | None = None, ttl_s: float = 86_400.0) -> None:
        self._store_path = store_path
        self._ttl_s = ttl_s
        self._by_draft: dict[str, DraftBinding] = {}
        self._by_session: dict[str, DraftBinding] = {}
        self._ambiguous_sessions: set[str] = set()
        self._lock = threading.Lock()
        self._load()

    def _prune_locked(self, now: float) -> bool:
        cutoff = now - self._ttl_s
        stale_keys = [k for k, v in self._by_session.items() if v.updated_at < cutoff]
        for k in stale_keys:
            b = self._by_session.pop(k, None)
            if b is not None:
                self._by_draft.pop(b.draft_id, None)
        return bool(stale_keys)

    def _load(self) -> None:
        if not self._store_path or not self._store_path.exists():
            return
        try:
            raw = json.loads(self._store_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        now = time.time()
        with self._lock:
            for item in raw.values():
                if not isinstance(item, dict):
                    continue
                sk = item.get("session_key")
                did = item.get("draft_id")
                if not isinstance(sk, str) or not isinstance(did, str):
                    continue
                b = DraftBinding(
                    session_key=sk,
                    draft_id=did,
                    created_at=float(item.get("created_at") or now),
                    updated_at=float(item.get("updated_at") or now),
                    submitted=bool(item.get("submitted", False)),
                    grievance_id=item.get("grievance_id"),
                    grievance_status=item.get("grievance_status"),
                    protected_case=bool(item.get("protected_case", False)),
                    backend_session=str(item.get("backend_session") or ""),
                    language=str(item.get("language") or "en"),
                )
                existing = self._by_session.get(sk)
                if existing is not None and existing.draft_id != did and not existing.submitted and not b.submitted:
                    self._ambiguous_sessions.add(sk)
                self._by_draft[did] = b
                self._by_session[sk] = b
            if self._prune_locked(now):
                self._save_locked()

    def _save_locked(self) -> None:
        if not self._store_path:
            return
        try:
            self._store_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {sk: asdict(b) for sk, b in self._by_session.items()}
            tmp = self._store_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, self._store_path)
        except OSError:
            pass

    def is_ambiguous(self, session_key: str) -> bool:
        with self._lock:
            return session_key in self._ambiguous_sessions

    def get_by_session(self, session_key: str) -> DraftBinding | None:
        now = time.time()
        with self._lock:
            if self._prune_locked(now):
                self._save_locked()
            return self._by_session.get(session_key)

    def get_by_draft(self, draft_id: str) -> DraftBinding | None:
        with self._lock:
            return self._by_draft.get(draft_id)

    def move(self, draft_id: str, session_key: str, backend_session: str, language: str | None = None) -> None:
        """Hand a draft to another call, after its citizen was verified there. The earlier call can no longer use it."""
        now = time.time()
        with self._lock:
            old = self._by_draft.get(draft_id)
            if old is not None and self._by_session.get(old.session_key) is old:
                del self._by_session[old.session_key]
            lang = language or (old.language if old else "en")
            new = DraftBinding(session_key=session_key, draft_id=draft_id, created_at=old.created_at if old else now, updated_at=now,
                               backend_session=backend_session, language=lang)
            self._by_draft[draft_id] = self._by_session[session_key] = new
            self._save_locked()

    def bind(self, session_key: str, draft_id: str, language: str | None = None) -> bool:
        """Bind draft_id to session_key. Returns False if draft_id is owned by another session."""
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            existing_draft = self._by_draft.get(draft_id)
            if existing_draft is not None:
                if existing_draft.session_key != session_key:
                    return False
                existing_draft.updated_at = now
                if language:
                    existing_draft.language = language
                self._by_session[session_key] = existing_draft
                self._save_locked()
                return True

            existing_session = self._by_session.get(session_key)
            if existing_session is not None and existing_session.draft_id != draft_id:
                # Never silently replace an existing draft mapping for the same session.
                return False

            binding = DraftBinding(
                session_key=session_key,
                draft_id=draft_id,
                created_at=now,
                updated_at=now,
                language=language or "en",
            )
            self._by_draft[draft_id] = binding
            self._by_session[session_key] = binding
            self._save_locked()
            return True

    def get_for_session(self, session_key: str, draft_id: str) -> tuple[DraftBinding | None, str]:
        """Return (binding, status) where status is 'ok', 'unbound', or 'mismatch'."""
        now = time.time()
        with self._lock:
            if self._prune_locked(now):
                self._save_locked()
            existing = self._by_draft.get(draft_id)
            if existing is None:
                return None, "unbound"
            if existing.session_key != session_key:
                return None, "mismatch"
            return existing, "ok"

    def mark_submitted(
        self,
        session_key: str,
        draft_id: str,
        grievance_id: str,
        grievance_status: str,
        protected_case: bool = False,
    ) -> None:
        now = time.time()
        with self._lock:
            binding = self._by_draft.get(draft_id)
            if binding is None:
                binding = DraftBinding(
                    session_key=session_key,
                    draft_id=draft_id,
                    created_at=now,
                    updated_at=now,
                    submitted=True,
                    grievance_id=grievance_id,
                    grievance_status=grievance_status,
                    protected_case=protected_case,
                )
                self._by_draft[draft_id] = binding
                self._by_session[session_key] = binding
                self._save_locked()
            elif binding.session_key == session_key:
                binding.submitted = True
                binding.grievance_id = grievance_id
                binding.grievance_status = grievance_status
                binding.protected_case = protected_case
                binding.updated_at = now
                self._by_session[session_key] = binding
                self._save_locked()


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject oversized requests before parsing JSON and attach basic security headers."""

    def __init__(self, app, max_bytes: int) -> None:
        super().__init__(app)
        self._max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self._max_bytes:
                    return JSONResponse(status_code=413, content={"detail": "request body too large"})
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "invalid content-length header"})

        body = await request.body()
        if len(body) > self._max_bytes:
            return JSONResponse(status_code=413, content={"detail": "request body too large"})

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response
