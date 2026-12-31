"""The conversation. Everything about complaints is decided by the existing backend, over HTTP; here is only the menu."""
import asyncio
import base64
import binascii
import io
import logging
import math
import re
import shutil
import subprocess
import wave
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable
from urllib.parse import urlsplit

import httpx

from whatsapp_integration import messages as m
from whatsapp_integration.config import WhatsAppSettings
from whatsapp_integration.messages import plain, tell
from whatsapp_integration.openwa_client import OpenWAClient, OpenWAError
from whatsapp_integration.security import hash_chat_id, sender_number
from whatsapp_integration.session_store import ChatState, SessionStore

log = logging.getLogger("nyaya.whatsapp")  # steps and status codes only
Say = Callable[[str], Awaitable[None]]

_CASE = re.compile(r"ns[\s\-–]*0*(\d{1,6})", re.IGNORECASE)
_IST = timezone(timedelta(hours=5, minutes=30))
MAX_VOICE_S, MAX_CODE_TRIES = 120, 5


class BackendError(Exception):
    def __init__(self, status: int | None = None, detail=None) -> None:
        super().__init__(f"backend: {status or 'not reachable'}")
        self.status, self.detail = status, detail if isinstance(detail, dict) else {}


def backend_language(lang: str) -> str:
    """The backend knows en, hi and mr. Hinglish goes as English, which keeps the answers in Roman letters."""
    return "en" if lang == "hinglish" else lang


def to_wav(audio: bytes) -> bytes | None:
    """16 kHz mono WAV through ffmpeg's pipes: a recording never touches the disk."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not audio:
        return None
    try:
        done = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "quiet", "-i", "pipe:0", "-t", str(MAX_VOICE_S), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
                              input=audio, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode or len(done.stdout) < 3200:  # shorter than a tenth of a second
        return None
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(done.stdout)
    return out.getvalue()


def _public_link(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return "" if host in ("", "localhost", "0.0.0.0", "::1") or host.startswith("127.") else url.rstrip("/")


class Flow:
    def __init__(self, cfg: WhatsAppSettings, backend: httpx.AsyncClient, openwa: OpenWAClient, store: SessionStore) -> None:
        self.cfg, self.backend, self.openwa, self.store = cfg, backend, openwa, store
        self.portal = _public_link(cfg.wa_portal_url)

    async def _ask(self, method: str, path: str, **kw) -> dict:
        try:
            r = await self.backend.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise BackendError() from e
        try:
            body = r.json()
        except ValueError:
            body = {}
        if not r.is_success:
            raise BackendError(r.status_code, body.get("detail") if isinstance(body, dict) else None)
        return body

    # ---- one message ----

    async def handle(self, msg: dict, say: Say) -> None:
        chat = hash_chat_id(msg.get("chatId") or msg["from"], self.cfg.openwa_webhook_secret)
        st = self.store.get(chat)
        kind = msg.get("type")
        words = str(msg.get("body") or "").strip() if kind in ("text", "image") else ""  # a location's body is a picture
        if not st.lang_chosen and st.step == "menu" and (guess := m.guess_language(words)):
            st.lang = guess
        urgent = st.step != "token" and m.is_urgent(words)
        try:
            if urgent:  # first of all, before anything that can take time or fail
                await say(tell(st.lang, "emergency"))
            if kind == "text":
                await self._text(chat, st, msg, words, urgent, say)
            elif kind == "location":
                await self._location(chat, st, msg, say)
            elif kind in ("voice", "audio"):
                await self._voice(chat, st, msg, say)
            elif kind == "image":
                await self._photo(chat, st, msg, words, urgent, say)
            else:
                await say(tell(st.lang, "kind_bad"))
        except BackendError as e:
            log.warning("whatsapp step=%s kind=%s backend_status=%s", st.step, kind, e.status)
            await say(self._problem(st, e))
        finally:
            self.store.save(chat)

    def _problem(self, st: ChatState, e: BackendError) -> str:
        if e.status == 429:
            return tell(st.lang, "slow")
        if e.status == 422:
            return tell(st.lang, "too_long")
        if e.status in (404, 409) and st.step == "register":
            st.new_complaint()
            return tell(st.lang, "start_again")
        return tell(st.lang, "down")

    async def _text(self, chat: str, st: ChatState, msg: dict, text: str, urgent: bool, say: Say) -> None:
        w = plain(text)
        if not w:
            return await say(tell(st.lang, "menu" if st.step == "menu" else "send_words"))
        if w in m.CANCEL or (w in ("0", "०") and not st.asking):
            left = bool(st.draft_id)
            st.to_menu()
            self.store.drop_place(chat)
            return await say((tell(st.lang, "cancelled") + "\n\n" if left else "") + tell(st.lang, "menu"))
        if case := _CASE.fullmatch(w):
            return await self._track(st, f"NS-{int(case[1]):06d}", say)
        if w in m.LANGUAGES and not st.asking:
            return await self._language(st, m.LANGUAGES[w], say)
        if st.step == "language":
            if w in m.LANGUAGE_NUMBERS:
                return await self._language(st, m.LANGUAGE_NUMBERS[w], say)
            return await say(m.LANGUAGE_MENU)
        if st.step == "token":
            return await self._code(st, text, say)
        if st.step == "register":
            return await self._register(chat, st, msg, text, w, urgent, say)
        if w in m.HELLO:
            st.to_menu()
            return await say(tell(st.lang, "menu"))
        if st.step == "track":
            if w.isdecimal() and len(w) <= 6:
                return await self._track(st, f"NS-{int(w):06d}", say)
            if not urgent:
                return await say(tell(st.lang, "track"))
        if st.step == "sevak" or urgent:
            return await self._sevak(chat, st, text, urgent, say)
        if w in m.REGISTER:
            st.new_complaint()
            await say(tell(st.lang, "register"))
        elif w in m.TRACK:
            st.step = "track"
            await say(tell(st.lang, "track"))
        elif w in m.SEVAK:
            st.step = "sevak"
            await say(tell(st.lang, "sevak"))
        elif w in m.LANGUAGE:
            st.step = "language"
            await say(tell(st.lang, "language") + "\n" + m.LANGUAGE_MENU)
        else:
            await say(tell(st.lang, "not_understood") + "\n\n" + tell(st.lang, "menu"))

    async def _language(self, st: ChatState, lang, say: Say) -> None:
        st.lang, st.lang_chosen = lang, True
        if st.step == "register":  # a complaint under way goes on, in the new language
            return await say(tell(lang, "language_set") + "\n\n" + tell(lang, "confirm" if st.ready else "send_words"))
        st.to_menu()
        await say(tell(lang, "language_set") + "\n\n" + tell(lang, "menu"))

    # ---- 1: a complaint ----

    async def _register(self, chat: str, st: ChatState, msg: dict, text: str, w: str, urgent: bool, say: Say) -> None:
        options = self.store.options(chat)
        if w.isdecimal() and options and 1 <= int(w) <= len(options):
            text = options[int(w) - 1]
        elif w in m.WAIT:
            return await say(tell(st.lang, "waiting"))
        elif w in m.WRONG and st.draft_id and not st.asking:
            text = "wrong category"
        elif st.ready and w in m.YES:
            return await self._file(st, msg, say)
        elif st.ready and w in m.NO:
            return await say(tell(st.lang, "not_filed"))
        elif st.draft_id and w in m.YES:
            text = "yes"
        elif st.draft_id and w in m.NO:
            text = "no"
        elif not st.asking and (w.isdecimal() or w in m.HELLO or (not st.draft_id and w in m.YES | m.NO | m.REGISTER)):
            return await say(tell(st.lang, "send_words"))
        await self._draft(chat, st, say, text=text, urgent=urgent)

    async def _draft(self, chat: str, st: ChatState, say: Say, text: str = "", audio: bytes | None = None, place: tuple[float, float] | None = None, urgent: bool = False) -> None:
        held = place or self.store.place(chat)
        body = {"session_id": f"wa-{st.ref}", "language": backend_language(st.lang)}
        if st.draft_id:
            body["draft_id"] = st.draft_id
        if held:
            body["lat"], body["lon"] = held
        if audio is not None:
            out = await self._ask("POST", "/api/intake/draft", data={k: str(v) for k, v in body.items()}, files={"audio": ("voice.wav", audio, "audio/wav")})
        else:
            out = await self._ask("POST", "/api/intake/draft", json={**body, "text": text})
        if out.get("review_hint") == "stt_unavailable" or not out.get("draft_id"):
            return await say(tell(st.lang, "voice_bad"))
        self.store.drop_place(chat)
        st.draft_id = out["draft_id"]
        if not st.lang_chosen and out.get("language") in ("hi", "mr"):
            st.lang = out["language"]
        await say(self._show(chat, st, out, urgent, held is not None))

    def _show(self, chat: str, st: ChatState, out: dict, urgent: bool, placed: bool) -> str:
        """What is understood so far, and the next question or the request for a YES."""
        lang, parts = st.lang, []
        found = out.get("location") or {}
        lost = bool(out.get("allow_unverified_location") and not found.get("taluka"))
        st.ready, st.asking = bool(out.get("ready_to_confirm")) or lost, bool(out.get("asking"))
        if out.get("transcript"):
            parts.append(tell(lang, "heard", out["transcript"]))
        if out.get("emergency") and not urgent:
            parts.append(tell(lang, "emergency"))
        if (out.get("help") or {}).get("state") == "sent":
            parts.append(tell(lang, "alerted"))
        choices: list[tuple[str, str]] = []
        if st.ready:
            category = (out.get("category_suggestion") or {}).get("label")
            where = ", ".join(x for x in (found.get("locality"), found.get("taluka") or out.get("detected_place")) if x)
            rows = [(k, v) for k, v in (("f_category", category), ("f_place", where), ("f_words", out.get("description"))) if v]
            parts.append("\n".join([tell(lang, "summary"), *(f"{tell(lang, k)}: {v}" for k, v in rows)]))
            parts += [tell(lang, k) for k, on in (("private", out.get("shield")), ("place_unsure", lost)) if on]
            parts.append(tell(lang, "confirm"))
        else:
            missing = next((x for x in out.get("missing_details") or [] if x in ("description", "taluka", "category")), None)
            own = lang == "hinglish" and missing and not st.asking and not out.get("category_guess")
            parts.append(tell(lang, f"ask_{missing}") if own else out.get("reply_text") or tell(lang, "send_words"))
            if st.asking:
                asked = next((q for q in out.get("questions") or [] if q.get("id") == out["asking"]), {})
                choices = [(o["value"], o["label"].get(backend_language(lang), o["value"])) for o in asked.get("options") or []]
            else:
                choices = [(o["category_id"], o["label"]) for o in (out.get("category_options") or [])[:9]]
            if choices:
                parts.append("\n".join([tell(lang, "choose"), *(f"{n}. {label}" for n, (_, label) in enumerate(choices, 1))]))
        self.store.offer(chat, [value for value, _ in choices])
        return "\n\n".join(parts)

    async def _file(self, st: ChatState, msg: dict, say: Say) -> None:
        body = {"draft_id": st.draft_id, "confirm": True, "allow_unverified_location": True, "idempotency_key": f"wa-{st.ref}"}
        if number := sender_number(msg):  # the backend keeps only its keyed hash, and nothing at all for a confidential case
            body["phone"] = number
        try:
            out = await self._ask("POST", "/api/grievances", json=body)
        except BackendError as e:
            if e.status is None or e.status >= 500:  # it may have been filed: the same key makes a second YES safe
                return await say(tell(st.lang, "again_yes"))
            if e.status == 409 and e.detail.get("grievance_id"):
                out = {"grievance_id": e.detail["grievance_id"]}
            else:
                raise
        gid = str(out["grievance_id"])
        parts = [tell(st.lang, "already" if out.get("resubmission") else "filed", gid), tell(st.lang, "filed_next")]
        if self.portal:
            parts.append(f"{self.portal}/track")
        st.to_menu()
        await say("\n\n".join(parts))
        if out.get("case_token"):  # on its own, so that it can be deleted on its own
            await say(tell(st.lang, "code", str(out["case_token"])))

    async def _location(self, chat: str, st: ChatState, msg: dict, say: Say) -> None:
        spot = msg.get("location") or {}
        lat, lon = spot.get("latitude"), spot.get("longitude")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in (lat, lon)) or abs(lat) > 90 or abs(lon) > 180:
            return await say(tell(st.lang, "place_bad"))
        if st.step == "register" and st.draft_id:
            return await self._draft(chat, st, say, place=(lat, lon))
        self.store.hold_place(chat, lat, lon)
        await say(tell(st.lang, "place_held" if st.step == "register" else "place_menu"))

    async def _media(self, msg: dict) -> bytes | None:
        media = msg.get("media") or {}
        if media.get("data"):
            try:
                return base64.b64decode(media["data"], validate=True)
            except (binascii.Error, ValueError):
                return None
        if not media.get("omitted") or not msg.get("id"):
            return None
        try:
            return await self.openwa.media(self.cfg.openwa_session_id, msg.get("chatId") or msg["from"], msg["id"])
        except OpenWAError:
            return None

    async def _voice(self, chat: str, st: ChatState, msg: dict, say: Say) -> None:
        if st.step != "register":  # somebody who speaks may not read the menu; nothing is filed without a YES
            st.new_complaint()
        audio = await self._media(msg)
        wav = await asyncio.to_thread(to_wav, audio) if audio else None
        if wav is None:
            return await say(tell(st.lang, "voice_bad"))
        await self._draft(chat, st, say, audio=wav)

    async def _photo(self, chat: str, st: ChatState, msg: dict, caption: str, urgent: bool, say: Say) -> None:
        if st.step != "register":
            st.new_complaint()
        photo = await self._media(msg)
        if not photo:
            return await say(tell(st.lang, "photo_bad"))
        body = {"session_id": f"wa-{st.ref}", "language": backend_language(st.lang), **({"draft_id": st.draft_id} if st.draft_id else {})}
        try:
            out = await self._ask("POST", "/api/intake/photo", data=body, files={"photo": ("photo.jpg", photo, "image/jpeg")})
        except BackendError as e:
            if e.status in (413, 422):
                return await say(tell(st.lang, "photo_bad"))
            raise
        note = tell(st.lang, "photo_ok")
        if out.get("status") in ("suggested", "matches") and out.get("message"):
            note += "\n" + out["message"]
        elif not caption and not st.ready:
            note += "\n" + tell(st.lang, "send_words")
        await say(note)
        if caption:
            await self._draft(chat, st, say, text=caption, urgent=urgent)

    # ---- 2: tracking ----

    async def _track(self, st: ChatState, gid: str, say: Say) -> None:
        if st.step != "register":  # a look at another case does not end a complaint under way
            st.to_menu()
        try:
            g = await self._ask("GET", f"/api/grievances/{gid}")
        except BackendError as e:
            if e.status != 404:
                raise
            return await say(tell(st.lang, "not_found", gid))
        if g.get("sensitive") or g.get("needs_code") or not g.get("category_id"):
            if st.step == "register":
                return await say(tell(st.lang, "finish_first", gid))
            st.step, st.grievance_id = "token", gid
            return await say(tell(st.lang, "ask_code", gid))
        rows = [f"*{gid}*", f"{tell(st.lang, 'f_status')}: {m.status(st.lang, str(g.get('status')))}"]
        name = g.get("department_name")
        name = name.get(backend_language(st.lang)) if isinstance(name, dict) else name
        if name:
            rows.append(f"{tell(st.lang, 'f_department')}: {name}")
        if g.get("taluka"):
            rows.append(f"{tell(st.lang, 'f_place')}: {g['taluka']}")
        if g.get("due_at") and g.get("status") != "CLOSED":
            due = datetime.fromisoformat(str(g["due_at"]).replace("Z", "+00:00"))
            due = due if due.tzinfo else due.replace(tzinfo=timezone.utc)
            rows.append(f"{tell(st.lang, 'f_due')}: {due.astimezone(_IST):%d-%m-%Y}")
        if g.get("status") == "PROVISIONALLY_CLOSED":
            rows.append(tell(st.lang, "closing"))
        await say("\n".join(rows))

    async def _code(self, st: ChatState, code: str, say: Say) -> None:
        """The code goes in its own field, never in the message, so that no AI and no log can see it."""
        out = {"needs_token": True}
        if len(code) <= 100:
            out = await self._ask("POST", "/api/sevak/chat", json={
                "session_id": f"wa-track-{st.grievance_id}", "message": f"Status of {st.grievance_id}", "language": backend_language(st.lang),
                "grievance_id": st.grievance_id, "case_token": code})
        if not out.get("needs_token"):
            st.to_menu()
            return await say(out["reply"])
        st.tries += 1
        if st.tries >= MAX_CODE_TRIES:
            st.to_menu()
            return await say(tell(st.lang, "code_stop"))
        await say(tell(st.lang, "code_wrong"))

    # ---- 3: the helper ----

    async def _sevak(self, chat: str, st: ChatState, text: str, urgent: bool, say: Say) -> None:
        """An urgent message goes here from any step: the backend decides whether the services are alerted, as on the website."""
        out = await self._ask("POST", "/api/sevak/chat", json={"session_id": f"wa-{chat[:32]}", "message": text[:500], "language": backend_language(st.lang)})
        if st.step != "sevak" and not out.get("emergency"):
            return await say(tell(st.lang, "menu"))
        if out.get("needs_token") and out.get("grievance_id"):
            st.to_menu()
            st.step, st.grievance_id = "token", str(out["grievance_id"])
            return await say(tell(st.lang, "ask_code", st.grievance_id))
        await say(out["reply"] + ("\n\n" + tell(st.lang, "to_register") if out.get("intent") == "complaint" else ""))
