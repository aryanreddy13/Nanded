"""Login of the departments and the supervisor: salted scrypt password hashes and short-lived HMAC-signed tokens (stdlib only).

A token carries only the officer ID and domain. Name and role are always read from the active accounts, so removing
a department or changing a level takes effect at once."""
import base64
import hashlib
import hmac
import json
import os
import threading
import time

from sqlmodel import Session

from app.db.models import OfficerCredential

TOKEN_TTL_S = 8 * 3600
MIN_PASSWORD = 8
MAX_FAILURES = 5
LOCKOUT_S = 300
_N, _R, _P = 2**14, 8, 1


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return f"{_b64(salt)}${_b64(hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P))}"


def verify_password(password: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    return hmac.compare_digest(hashlib.scrypt(password.encode(), salt=_unb64(salt), n=_N, r=_R, p=_P), _unb64(digest))


_NO_ACCOUNT = hash_password(os.urandom(16).hex())  # compared for unknown officers, so timing does not reveal them


def set_password(session: Session, domain: str, officer_id: str, password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password must be at least {MIN_PASSWORD} characters")
    session.merge(OfficerCredential(domain=domain, officer_id=officer_id, password_hash=hash_password(password)))


def check_password(session: Session, domain: str, officer_id: str, password: str) -> bool:
    row = session.get(OfficerCredential, (domain, officer_id))
    return verify_password(password, row.password_hash if row else _NO_ACCOUNT) and row is not None


def _sign(body: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), b"officer-token-v1:" + body.encode(), hashlib.sha256).digest())


def make_token(officer_id: str, domain: str, secret: str, now: float | None = None) -> str:
    exp = int((time.time() if now is None else now) + TOKEN_TTL_S)
    body = _b64(json.dumps({"sub": officer_id, "dom": domain, "exp": exp}).encode())
    return f"{body}.{_sign(body, secret)}"


def read_token(token: str, secret: str) -> dict | None:
    """The claims of a genuine, unexpired token; else None."""
    body, _, sig = token.partition(".")
    if not hmac.compare_digest(sig.encode(), _sign(body, secret).encode()):
        return None
    claims = json.loads(_unb64(body))
    return claims if claims["exp"] > time.time() else None


class LoginThrottle:
    """Blocks a client's logins to one account for a while after repeated failures (in memory, per process)."""

    def __init__(self) -> None:
        self._failures: dict[tuple[str, str], list[float]] = {}
        self._lock = threading.Lock()

    def blocked(self, key: tuple[str, str]) -> bool:
        cutoff = time.monotonic() - LOCKOUT_S
        with self._lock:
            self._failures = {k: v for k, v in self._failures.items() if v[-1] > cutoff}
            return len(self._failures.get(key, [])) >= MAX_FAILURES

    def failed(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._failures.setdefault(key, []).append(time.monotonic())

    def succeeded(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._failures.pop(key, None)
