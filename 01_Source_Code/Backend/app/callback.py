"""Call Me Now: Sarvam's Instant Outbound API has the voice agent ring the citizen's own phone.

Each call costs money and rings somebody's phone. So a call is written down before it is asked for, an answer that does
not say whether the call was placed counts as placed, and nothing is ever tried again by itself. Numbers are kept only
as HMAC (RULE-6); neither they nor the key nor Sarvam's error texts are logged."""
import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

log = logging.getLogger("nyaya.callback")

URL = "https://apps.sarvam.ai/api"
DAY = 86_400
COOLDOWN_S = 300  # between two calls to one phone
ACTIVE_S = 900  # how long a call without a known end counts as going on
RETRY_S = 30  # after a call that was certainly not placed
LOOKUP_S = 20  # Sarvam keeps its list of attempts for a minute
CALLS_PER_PHONE, CALLS_IN_ALL = 3, 30  # a day
NOT_PLACED = ("refused", "unreachable")
_ID, _NUMBER = re.compile(r"[A-Za-z0-9._-]{1,200}"), re.compile(r"\+91\d{10}")


class CallbackRefused(Exception):
    """`reason`: off | active | cooldown | limit | store | refused | unreachable | uncertain."""

    def __init__(self, reason: str, retry_after_s: int | None = None, sarvam_status: int | None = None):
        super().__init__(reason)
        self.reason, self.retry_after_s, self.sarvam_status = reason, retry_after_s, sarvam_status


class CallbackService:
    def __init__(self, config_path: Path | None, store_path: Path, transport: httpx.BaseTransport | None = None,
                 clock: Callable[[], float] = time.time):
        self.config_path, self.store_path, self.clock = config_path, store_path, clock
        self._client = httpx.Client(transport=transport, trust_env=False, timeout=httpx.Timeout(20.0, connect=5.0))
        self._lock = threading.Lock()

    # The private file is read each time, so a change needs no restart.
    def _file(self) -> dict:
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8-sig")) if self.config_path else {}
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _config(self) -> dict | None:
        c = self._file()
        ids = all(isinstance(c.get(k), str) and _ID.fullmatch(c[k]) for k in ("orgId", "workspaceId", "appId", "apiKey", "connectionId"))
        number = isinstance(c.get("agentPhoneNumber"), str) and _NUMBER.fullmatch(c["agentPhoneNumber"])
        return c if c.get("outboundEnabled") is True and ids and number and type(c.get("appVersion")) is int else None

    def info(self) -> dict:
        c = self._file()
        number = c.get("whatsappNumber")
        ready = c.get("whatsappEnabled") is True and isinstance(number, str) and re.fullmatch(r"\+\d{8,15}", number)
        return {"enabled": self._config() is not None, "whatsapp": number if ready else None}

    def _load(self) -> list[dict]:
        if not self.store_path.exists():
            return []
        rows = json.loads(self.store_path.read_text(encoding="utf-8"))
        return [r for r in rows if self.clock() - r["at"] < DAY]

    def _save(self, rows: list[dict]) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.store_path.with_name(self.store_path.name + ".tmp")
        tmp.write_text(json.dumps(rows), encoding="utf-8")
        os.replace(tmp, self.store_path)

    def _set(self, row: dict, **fields) -> None:
        with self._lock:
            rows = self._load()
            for r in rows:
                if r["who"] == row["who"] and r["at"] == row["at"]:
                    r.update(fields)
            self._save(rows)
        row.update(fields)

    def request(self, who: str, phone: str) -> dict:
        """Ring `phone`, ten digits that the caller has proved to be theirs; `who` is their HMAC identity."""
        c = self._config()
        if c is None:
            raise CallbackRefused("off")
        try:
            self._refresh(who)
            row = self._reserve(who)
        except (OSError, ValueError, KeyError, TypeError) as e:  # what cannot be remembered cannot be limited
            log.error("callback store not usable: %s", type(e).__name__)
            raise CallbackRefused("store") from e
        state, attempt, status = self._place(c, phone)
        log.info("callback %s sarvam_status=%s", state, status)
        try:
            self._set(row, state=state, attempt_id=attempt)
        except (OSError, ValueError) as e:  # the reservation stands, so no second call follows
            log.error("callback store not usable: %s", type(e).__name__)
        if state != "requested":
            raise CallbackRefused(state, RETRY_S if state in NOT_PLACED else COOLDOWN_S, status)
        return self._shown(row)

    def _reserve(self, who: str) -> dict:
        with self._lock:
            rows, now = self._load(), self.clock()
            mine = [r for r in rows if r["who"] == who]
            if mine:
                last = mine[-1]
                age, placed = now - last["at"], last["state"] not in NOT_PLACED
                if placed and not last.get("outcome") and age < ACTIVE_S:
                    raise CallbackRefused("active", max(1, round((COOLDOWN_S if age < COOLDOWN_S else ACTIVE_S) - age)))
                wait = (COOLDOWN_S if placed else RETRY_S) - age
                if wait > 0:
                    raise CallbackRefused("cooldown", max(1, round(wait)))
            for calls, most in ((mine, CALLS_PER_PHONE), (rows, CALLS_IN_ALL)):
                counted = [r for r in calls if r["state"] not in NOT_PLACED]
                if len(counted) >= most:
                    raise CallbackRefused("limit", max(1, round(counted[0]["at"] + DAY - now)))
            row = {"who": who, "at": now, "state": "requesting", "attempt_id": None}
            self._save([*rows, row])
            return row

    def _place(self, c: dict, phone: str) -> tuple[str, str | None, int | None]:
        body = {"app_config": {"app_id": c["appId"], "app_version": c["appVersion"],
                               "connection_config": {"connection_id": c["connectionId"], "agent_phone_number": c["agentPhoneNumber"]}},
                "user_config": {"user_phone_number": f"+91{phone}"}}
        try:
            r = self._client.post(f"{URL}/outbounds/v1/orgs/{c['orgId']}/workspaces/{c['workspaceId']}/outbounds",
                                  json=body, headers={"X-API-Key": c["apiKey"]})
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return "unreachable", None, None
        except httpx.HTTPError:
            return "uncertain", None, None
        if 400 <= r.status_code < 500:
            return "refused", None, r.status_code
        try:
            attempt = r.json().get("attempt_id") if r.is_success else None
        except (ValueError, AttributeError):
            attempt = None
        return ("requested", attempt, r.status_code) if isinstance(attempt, str) and _ID.fullmatch(attempt) else ("uncertain", None, r.status_code)

    def _refresh(self, who: str) -> dict | None:
        """The citizen's latest call, with what Sarvam says came of it."""
        with self._lock:
            row = next((r for r in reversed(self._load()) if r["who"] == who), None)
        c, now = self._config(), self.clock()
        if not row or not c or row["state"] != "requested" or row.get("outcome") or now - row.get("looked", 0) < LOOKUP_S:
            return row
        since = datetime.fromtimestamp(row["at"], UTC) - timedelta(minutes=5)
        try:
            r = self._client.get(f"{URL}/analytics/v1/{c['orgId']}/{c['workspaceId']}/{c['appId']}/attempts", headers={"X-API-Key": c["apiKey"]},
                                 params={"start_datetime": since.isoformat(), "end_datetime": datetime.fromtimestamp(now + 60, UTC).isoformat(), "limit": 5,
                                         "filter_conditions": json.dumps([{"field": "attempt_id", "operator": "equals", "value": row["attempt_id"]}])})
            found = next((i for i in r.json().get("items", []) if i.get("attempt_id") == row["attempt_id"]), {}) if r.is_success else {}
        except (httpx.HTTPError, ValueError, AttributeError):
            found = {}
        status = found.get("connectivity_status")
        # A connected call is over only once Sarvam gives its end.
        over = status in ("no_answer", "busy", "failed") or (status == "connected" and bool(found.get("end_datetime")))
        self._set(row, looked=now, **({"seen": status} if status == "connected" else {}),
                  **({"outcome": "completed" if status == "connected" else status} if over else {}))
        return row

    def _shown(self, row: dict) -> dict:
        left = (RETRY_S if row["state"] in NOT_PLACED else COOLDOWN_S) - (self.clock() - row["at"])
        return {"state": row.get("outcome") or row.get("seen") or row["state"], "attempt_id": row["attempt_id"], "retry_after_s": max(0, round(left))}

    def latest(self, who: str) -> dict:
        try:
            row = self._refresh(who)
        except (OSError, ValueError, KeyError, TypeError):
            row = None
        return self._shown(row) if row else {"state": "none"}
