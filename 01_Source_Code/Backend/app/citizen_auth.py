"""Citizen login: a phone number proved by a one-time code (Twilio Verify).

Twilio makes the code, texts it and says whether the code typed in is the same one; the code never passes through here
except on its way to that check. A right code is answered with a short-lived token of our own that holds only the HMAC
of the number (RULE-6): the number itself is never stored, logged or sent back."""
import base64
import hashlib
import hmac
import json
import logging
import threading
import time
from collections import defaultdict

import httpx

from app.config import Settings
from app.privacy.identity import hmac_identity

log = logging.getLogger("nyaya.citizen_login")

URL = "https://verify.twilio.com/v2/Services"
TOKEN_TTL_S = 8 * 3600
HOUR = 3600.0
# Each code costs money and rings somebody's phone, so sending is limited here as well as at Twilio.
SEND_GAP_S, SENDS_PER_PHONE, SENDS_PER_CLIENT, SENDS_IN_ALL = 30.0, 5, 15, 100
TRIES_PER_PHONE = 10


class CodeProblem(Exception):
    """`kind`: unverified (trial account, number not on its list) | limit | expired | setup | down."""

    def __init__(self, kind: str, code: int | None = None):
        super().__init__(kind)
        self.kind, self.code = kind, code


class TwilioVerify:
    def __init__(self, account: str, token: str, service: str, transport: httpx.BaseTransport | None = None):
        self.base = f"{URL}/{service}"
        self.client = httpx.Client(auth=(account, token), timeout=10.0, transport=transport)

    def _post(self, path: str, data: dict[str, str]) -> dict:
        try:
            r = self.client.post(f"{self.base}/{path}", data=data)
            body = r.json()
        except (httpx.HTTPError, ValueError) as e:
            log.error("login code service not reachable: %s", type(e).__name__)
            raise CodeProblem("down") from e
        if r.is_success:
            return body
        code = body.get("code") if isinstance(body, dict) else None
        log.error("login code service refused: status=%s code=%s", r.status_code, code)  # never the message: it can hold the number
        if path == "VerificationCheck" and r.status_code == 404:  # used, too many wrong tries, or older than 10 minutes
            raise CodeProblem("expired", code)
        raise CodeProblem("unverified" if code == 21608 else "limit" if r.status_code == 429 else "down" if r.status_code >= 500 else "setup", code)

    def send(self, phone: str) -> None:
        self._post("Verifications", {"To": f"+91{phone}", "Channel": "sms"})

    def matches(self, phone: str, code: str) -> bool:
        """Whether this is the code that was sent. Twilio decides; anything but "approved" is a no."""
        return self._post("VerificationCheck", {"To": f"+91{phone}", "Code": code}).get("status") == "approved"


def get_verifier(settings: Settings) -> TwilioVerify | None:
    keys = (settings.twilio_account_sid, settings.twilio_auth_token, settings.twilio_verify_service_sid)
    return TwilioVerify(*keys) if all(keys) else None


class CodeLimits:
    """Counts codes sent and codes tried in the last hour (in memory, per process; numbers only as HMAC)."""

    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        self._hits[key] = [t for t in self._hits[key] if now - t < HOUR]
        return self._hits[key]

    def may_send(self, phone_id: str, client: str) -> bool:
        now = time.monotonic()
        with self._lock:
            self._hits = defaultdict(list, {k: v for k, v in self._hits.items() if v and now - v[-1] < HOUR})
            mine, theirs, everyone = (self._recent(k, now) for k in (f"send:{phone_id}", f"client:{client}", "all"))
            if (mine and now - mine[-1] < SEND_GAP_S) or len(mine) >= SENDS_PER_PHONE or len(theirs) >= SENDS_PER_CLIENT \
                    or len(everyone) >= SENDS_IN_ALL:
                return False
            for hits in (mine, theirs, everyone):
                hits.append(now)
            return True

    def may_try(self, phone_id: str) -> bool:
        now = time.monotonic()
        with self._lock:
            tries = self._recent(f"try:{phone_id}", now)
            if len(tries) >= TRIES_PER_PHONE:
                return False
            tries.append(now)
            return True


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(body: str, secret: str) -> str:
    raw = hmac.new(secret.encode(), b"citizen-token-v1:" + body.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def make_citizen_token(phone: str, secret: str, now: float | None = None) -> tuple[str, int]:
    exp = int((time.time() if now is None else now) + TOKEN_TTL_S)
    body = base64.urlsafe_b64encode(json.dumps({"cit": hmac_identity(phone, secret), "exp": exp}).encode()).decode().rstrip("=")
    return f"{body}.{_sign(body, secret)}", exp


def read_citizen_token(token: str, secret: str) -> str | None:
    """The HMAC identity in a genuine, unexpired citizen token; else None."""
    body, _, sig = token.partition(".")
    if not hmac.compare_digest(sig.encode(), _sign(body, secret).encode()):
        return None
    claims = json.loads(_unb64(body))
    return claims["cit"] if claims["exp"] > time.time() else None


PASS_TTL_S = 30 * 60


def make_closing_pass(gid: str, secret: str, now: float | None = None) -> str:
    """What a right code earns before a case is closed or refused: a pass for this one case, for half an hour. It says that
    a phone was verified and nothing about whose it is; the citizen's own proof is asked for beside it."""
    body = f"{gid}.{int((time.time() if now is None else now) + PASS_TTL_S)}"
    return f"{body}.{_sign('closing:' + body, secret)}"


def closing_pass_ok(token: str | None, gid: str, secret: str) -> bool:
    body, _, sig = (token or "").rpartition(".")
    if not hmac.compare_digest(sig.encode(), _sign("closing:" + body, secret).encode()):
        return False
    case, _, exp = body.rpartition(".")
    return case == gid and int(exp) > time.time()
