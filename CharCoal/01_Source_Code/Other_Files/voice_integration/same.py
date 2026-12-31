"""A case about the same problem is read out before a complaint is submitted, and the caller answers "same", "I need help" or
"different". The backend finds the case and understands the answer; here is only where the conversation stands.

Kept in memory and without a phone number. When it is lost, or the backend does not answer, the complaint is registered as usual."""
import re
import time
import unicodedata

import httpx

from voice_integration.recovery import caller_number
from voice_integration.schemas import Registered, SameCase, VoiceDraftOut

KEEP_S = 6 * 3600


def number_in(words: str) -> str | None:
    """A mobile number that the caller says, however it is grouped."""
    digits = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in words)
    return next((n for x in re.findall(r"[+\d][\d\s-]{8,18}\d", digits) if (n := caller_number(x))), None)


class SameProblem:
    def __init__(self) -> None:
        self._open: dict[str, dict] = {}  # draft -> the question that waits for an answer, or {"apart"} once it is settled

    def apart(self, draft_id: str) -> bool:
        return bool(self._open.get(draft_id, {}).get("apart"))

    async def _post(self, client: httpx.AsyncClient, path: str, body: dict) -> dict | None:
        try:
            r = await client.post(path, json=body)
            return r.json() if r.status_code in (200, 201) else None
        except (httpx.HTTPError, ValueError):
            return None

    async def ask(self, client: httpx.AsyncClient, session_id: str, out: VoiceDraftOut, language: str, user: str | None) -> VoiceDraftOut:
        """The draft is complete: read out a case that may be the same. Once for each complaint, and never in an emergency."""
        now = time.time()
        self._open = {k: v for k, v in self._open.items() if v["at"] > now - KEEP_S}
        if not out.ready_to_confirm or out.emergency or out.protected_case or out.draft_id in self._open:
            return out
        found = await self._post(client, "/api/intake/same", {"session_id": session_id, "draft_id": out.draft_id, "language": language, "phone": caller_number(user)})
        if not found or not (m := found.get("match")):
            return out
        self._open[out.draft_id] = {"at": now, "match": m, "draft": out, "tries": 0, "number": False}
        return self._question(out, m, f"{m['text']} {m['say']}")

    def _question(self, out: VoiceDraftOut, m: dict, words: str) -> VoiceDraftOut:
        return out.model_copy(update={"ready_to_confirm": False, "follow_up": words, "reply_text": words, "same_case": SameCase(grievance_id=m["grievance_id"], people=m["people"])})

    async def answer(self, client: httpx.AsyncClient, session_id: str, draft_id: str, words: str, language: str, user: str | None) -> VoiceDraftOut | None:
        """What the caller said to the question. None: no question is open, or the words are part of the complaint."""
        q = self._open.get(draft_id)
        if not q or q.get("apart"):
            return None
        m, out, number = q["match"], q["draft"], caller_number(user) or number_in(words)
        heard = await self._post(client, "/api/intake/same", {"session_id": session_id, "draft_id": draft_id, "language": language, "phone": number, "answer": words}) or {}
        choice, m = heard.get("choice"), heard.get("match") or m
        if q["number"] and number and choice is None:
            choice = "same"
        if choice == "same" and not number:
            q["number"] = True
            return self._question(out, m, m["ask_number"])
        if choice in ("same", "help"):
            body = {"phone": number, "language": language, "session_id": session_id, "draft_id": draft_id, "text": words if choice == "help" else ""}
            if done := await self._post(client, f"/api/grievances/{m['grievance_id']}/{'join' if choice == 'same' else 'help'}", body):
                self._open.pop(draft_id, None)
                return out.model_copy(update={"ready_to_confirm": False, "follow_up": None, "reply_text": done["text"], "emergency": choice == "help",
                                              "registered": Registered(grievance_id=done["grievance_id"], status=str(done["status"]), joined=choice == "same")})
            choice = "different"  # it cannot be joined any more: what they said is registered on its own
        if choice is None and q["tries"] == 0:
            q["tries"] = 1
            return self._question(out, m, m["say"])
        self._open[draft_id] = {"at": q["at"], "apart": True}
        return out if choice == "different" else None
