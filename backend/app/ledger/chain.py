"""Hash-chained audit ledger: hash_i = sha256(canonical_json(record_i) + hash_{i-1}).

Appends are serialised with a process lock; `seq` is the primary key, so a concurrent writer in
another process fails on insert rather than forking the chain.
"""
import hashlib
import json
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError, OperationalError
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


def take_database(session: Session) -> None:
    """Be the one who writes, before asking for the ledger's lock. Two actions that took the two locks in different
    order would wait for each other until one of them gives up. Changes nothing."""
    session.connection().execute(update(LedgerEntry).where(LedgerEntry.seq == -1).values(prev_hash=""))


def append(session: Session, record: AIRecord | HumanRecord) -> LedgerEntry:
    data = record.model_dump(mode="json")
    for key in ("reasoning_summary", "note"):
        if data.get(key):
            data[key] = _redactor(data[key])  # RULE-6: no PII in the ledger either
    record_json = canonical_json(data)
    take_database(session)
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


@contextmanager
def batch(session: Session, timeout_s: float = 15.0):
    """Add records to the chain without committing, so that many actions and their records land in one transaction.

    The caller commits inside the block. The process lock is held throughout. `append` takes the database first and the
    process lock second; so a caller who enters without the database may only wait briefly for it, and then has to
    leave the block and start again, as `in_one` does."""
    if not _lock.acquire(timeout=timeout_s):
        raise TimeoutError("the audit ledger is busy")
    head: list[LedgerEntry | None] = []

    def add(record: AIRecord | HumanRecord) -> None:
        if not head:
            head.append(_last(session))
        data = record.model_dump(mode="json")
        for key in ("reasoning_summary", "note"):
            if data.get(key):
                data[key] = _redactor(data[key])
        text, last = canonical_json(data), head[0]
        prev = last.hash if last else GENESIS
        head[0] = LedgerEntry(seq=last.seq + 1 if last else 1, record_json=text, prev_hash=prev, hash=_hash(text, prev))
        session.add(head[0])

    try:
        yield add
    finally:
        _lock.release()


def in_one(session: Session, work: Callable, tries: int = 40):
    """Run `work(record)` and commit: all its changes and audit records together, or none of them. Changes the session
    holds already are dropped. While another process is writing it waits without the ledger's lock, and starts again."""
    for attempt in range(tries):
        session.rollback()
        try:
            with batch(session) as record:
                conn = session.connection()
                quick = conn.dialect.name == "sqlite"
                own = conn.connection.driver_connection
                if quick:
                    conn.exec_driver_sql("PRAGMA busy_timeout=250")
                try:
                    out = work(record)
                    session.flush()
                finally:
                    if quick:  # while the connection is still this session's: afterwards the pool may close it or give it away
                        own.execute("PRAGMA busy_timeout=10000").close()
                session.commit()
                return out
        except OperationalError as e:
            session.rollback()
            if "locked" not in str(e).lower() or attempt == tries - 1:
                raise
            time.sleep(0.05)
        except BaseException:
            session.rollback()
            raise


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
