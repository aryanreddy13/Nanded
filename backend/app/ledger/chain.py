"""Hash-chained audit ledger: hash_i = sha256(canonical_json(record_i) + hash_{i-1}).

Appends are serialised with a process lock; `seq` is the primary key, so a concurrent writer in
another process fails on insert rather than forking the chain.
"""
import hashlib
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.db.models import LedgerEntry
from app.ledger.records import AIRecord, HumanRecord

GENESIS = "0" * 64
_lock = threading.Lock()
_MAX_ATTEMPTS = 5
_redactor: Callable[[str], str] = lambda s: s  # noqa: E731  replaced at startup by privacy.redact


def set_redactor(fn: Callable[[str], str]) -> None:
    global _redactor
    _redactor = fn


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _hash(record_json: str, prev_hash: str) -> str:
    return hashlib.sha256((record_json + prev_hash).encode("utf-8")).hexdigest()


@dataclass
class VerifyResult:
    ok: bool
    checked: int
    first_broken_seq: int | None


def _last(session: Session) -> LedgerEntry | None:
    return session.exec(select(LedgerEntry).order_by(LedgerEntry.seq.desc()).limit(1)).first()


def append(session: Session, record: AIRecord | HumanRecord) -> LedgerEntry:
    data = record.model_dump(mode="json")
    for key in ("reasoning_summary", "note"):
        if data.get(key):
            data[key] = _redactor(data[key])  # RULE-6: no PII in the ledger either
    record_json = canonical_json(data)
    with _lock:
        for attempt in range(_MAX_ATTEMPTS):
            last = _last(session)
            prev = last.hash if last else GENESIS
            entry = LedgerEntry(
                seq=(last.seq + 1) if last else 1,
                record_json=record_json,
                prev_hash=prev,
                hash=_hash(record_json, prev),
            )
            session.add(entry)
            try:
                # Commits the caller's pending changes too: the action and its ledger entry land together.
                session.commit()
            except IntegrityError:
                session.rollback()
                now_last = _last(session)
                if (now_last.seq if now_last else 0) < entry.seq:
                    # Not a seq clash: one of the caller's own rows conflicted and the rollback dropped the action.
                    # Never record the action without it.
                    raise
                # Another process took this seq; re-read the head and chain onto it.
                if attempt == _MAX_ATTEMPTS - 1:
                    raise
                continue
            session.refresh(entry)
            return entry
    raise RuntimeError("unreachable")


def verify(session: Session) -> VerifyResult:
    prev = GENESIS
    checked = 0
    for entry in session.exec(select(LedgerEntry).order_by(LedgerEntry.seq)):
        checked += 1
        if entry.prev_hash != prev or _hash(entry.record_json, entry.prev_hash) != entry.hash:
            return VerifyResult(ok=False, checked=checked, first_broken_seq=entry.seq)
        prev = entry.hash
    return VerifyResult(ok=True, checked=checked, first_broken_seq=None)


def head(session: Session) -> str:
    last = _last(session)
    return last.hash if last else GENESIS
