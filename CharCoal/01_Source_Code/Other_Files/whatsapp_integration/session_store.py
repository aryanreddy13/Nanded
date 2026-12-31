"""Where each chat is in the menu. On disk: the hash of the chat, the language, the step and pointers to the backend's draft.
Never a number, a word of a complaint, a place or a private code (RULE-6). A held location lives in memory only."""
import json
import os
import re
import secrets
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Literal, get_args

Lang = Literal["en", "hi", "mr", "hinglish"]
Step = Literal["menu", "register", "track", "token", "sevak", "language"]
_HASH = re.compile(r"[0-9a-f]{64}")


@dataclass
class ChatState:
    lang: Lang = "en"
    lang_chosen: bool = False
    step: Step = "menu"
    ref: str = ""  # a random name for this complaint at the backend
    draft_id: str = ""
    ready: bool = False  # everything is known: only the citizen's YES is missing
    asking: bool = False  # an extra question of the policy is open: digits are its answer, not the menu
    grievance_id: str = ""  # whose private code is awaited
    tries: int = 0
    updated_at: float = field(default_factory=time.time)

    def to_menu(self) -> None:
        self.step, self.ref, self.draft_id, self.ready, self.asking, self.grievance_id, self.tries = "menu", "", "", False, False, "", 0

    def new_complaint(self) -> None:
        self.to_menu()
        self.step, self.ref = "register", secrets.token_hex(12)


def _read(raw) -> ChatState | None:
    if not isinstance(raw, dict):
        return None
    types = {"lang_chosen": bool, "ready": bool, "asking": bool, "tries": int, "updated_at": (int, float)}
    if any(not isinstance(raw.get(f.name), types.get(f.name, str)) for f in fields(ChatState)):
        return None
    if raw["lang"] not in get_args(Lang) or raw["step"] not in get_args(Step):
        return None
    return ChatState(**{f.name: raw[f.name] for f in fields(ChatState)})


class SessionStore:
    def __init__(self, path: Path | None, ttl_s: float = 86_400.0, location_ttl_s: float = 600.0, max_chats: int = 5000) -> None:
        self._path, self._ttl, self._loc_ttl, self._max = path, ttl_s, location_ttl_s, max_chats
        self._chats: dict[str, ChatState] = {}
        self._places: dict[str, tuple[float, float, float]] = {}  # memory only
        self._options: dict[str, list[str]] = {}  # memory only: what the digits stood for in the last answer
        if path and path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = {}
            for key, value in (raw.items() if isinstance(raw, dict) else ()):
                if _HASH.fullmatch(key) and (state := _read(value)):
                    self._chats[key] = state
        self._prune()

    def _prune(self) -> None:
        now = time.time()
        self._chats = {k: v for k, v in self._chats.items() if v.updated_at > now - self._ttl}
        for key in sorted(self._chats, key=lambda k: self._chats[k].updated_at)[:max(0, len(self._chats) - self._max)]:
            del self._chats[key]
        self._places = {k: v for k, v in self._places.items() if v[2] > time.monotonic()}
        self._options = {k: v for k, v in self._options.items() if k in self._chats}

    def get(self, chat: str) -> ChatState:
        if not _HASH.fullmatch(chat):
            raise ValueError("a chat is kept by its hash only")
        self._prune()
        return self._chats.setdefault(chat, ChatState())

    def save(self, chat: str) -> None:
        self._chats[chat].updated_at = time.time()
        if not self._path:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps({k: asdict(v) for k, v in self._chats.items()}), encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, self._path)

    def hold_place(self, chat: str, lat: float, lon: float) -> None:
        self._places[chat] = (lat, lon, time.monotonic() + self._loc_ttl)

    def place(self, chat: str) -> tuple[float, float] | None:
        held = self._places.get(chat)
        return held[:2] if held and held[2] > time.monotonic() else None

    def drop_place(self, chat: str) -> None:
        self._places.pop(chat, None)

    def offer(self, chat: str, options: list[str]) -> None:
        self._options[chat] = options

    def options(self, chat: str) -> list[str]:
        return self._options.get(chat, [])
