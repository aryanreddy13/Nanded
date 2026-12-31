import threading
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

from app.db import models  # noqa: F401  (registers tables)
from app.ledger.chain import GENESIS, append, head, verify
from app.ledger.records import AIRecord, HumanRecord


def _ai(i: int) -> AIRecord:
    return AIRecord(
        actor="AI_SYSTEM",
        model="fake-1",
        confidence=0.9,
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        reasoning_summary=f"routed case {i}",
        tool="router",
        record_id=f"NS-{i:06d}",
        policy_rule=None,
        decision="ROUTE",
    )


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_empty_chain_verifies(session):
    r = verify(session)
    assert r.ok and r.checked == 0 and r.first_broken_seq is None
    assert head(session) == GENESIS == "0" * 64


def test_append_and_verify_ok(session):
    for i in range(5):
        append(session, _ai(i))
    r = verify(session)
    assert r.ok and r.checked == 5
    assert head(session) != GENESIS


def test_tamper_detected_at_first_broken(session):
    for i in range(5):
        append(session, _ai(i))
    session.exec(text("UPDATE ledgerentry SET record_json = replace(record_json, 'ROUTE', 'CLOSE') WHERE seq = 3"))
    session.commit()
    r = verify(session)
    assert not r.ok and r.first_broken_seq == 3


def test_delete_detected(session):
    for i in range(5):
        append(session, _ai(i))
    session.exec(text("DELETE FROM ledgerentry WHERE seq = 2"))
    session.commit()
    r = verify(session)
    assert not r.ok and r.first_broken_seq == 3


def test_ai_record_requires_fields():
    with pytest.raises(ValidationError):
        AIRecord(
            actor="AI_SYSTEM",
            confidence=0.9,
            timestamp=datetime.now(timezone.utc),
            reasoning_summary="x",
            tool="router",
            record_id="NS-1",
            policy_rule=None,
            decision="ROUTE",
        )


def test_human_requires_user_id():
    with pytest.raises(ValidationError):
        HumanRecord(
            actor="HUMAN",
            user_id="",
            timestamp=datetime.now(timezone.utc),
            tool="review",
            record_id="NS-1",
            decision="APPROVE",
        )


def test_reasoning_summary_is_redacted(session, monkeypatch):
    import app.ledger.chain as chain

    monkeypatch.setattr(chain, "_redactor", lambda s: s.replace("9876543210", "[PHONE]"))
    rec = _ai(1).model_copy(update={"reasoning_summary": "citizen 9876543210 called"})
    entry = append(session, rec)
    assert "9876543210" not in entry.record_json
    assert "[PHONE]" in entry.record_json


def test_concurrent_appends_keep_chain_valid(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'ledger.db'}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    errors: list[Exception] = []

    def worker(offset: int) -> None:
        try:
            for i in range(5):
                with Session(engine) as s:
                    append(s, _ai(offset * 10 + i))
        except Exception as e:  # pragma: no cover - surfaced by the assert below
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    with Session(engine) as s:
        r = verify(s)
    assert r.ok and r.checked == 20


def test_append_retries_on_seq_conflict(session, monkeypatch):
    import app.ledger.chain as chain

    append(session, _ai(1))
    real_last = chain._last
    calls = {"n": 0}

    def stale_last(s):
        calls["n"] += 1
        return None if calls["n"] == 1 else real_last(s)  # first read is stale (another writer won)

    monkeypatch.setattr(chain, "_last", stale_last)
    entry = append(session, _ai(2))
    assert entry.seq == 2
    r = verify(session)
    assert r.ok and r.checked == 2


def test_append_refuses_a_conflict_that_is_not_a_seq_clash(tmp_path):
    """A pending row that violates its own key (written meanwhile by another session) must not be silently dropped
    while the ledger still records the action."""
    from sqlalchemy.exc import IntegrityError

    from app.db.models import CheckpointFired

    engine = create_engine(f"sqlite:///{tmp_path / 'l.db'}")
    SQLModel.metadata.create_all(engine)
    at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with Session(engine) as other:
        other.add(CheckpointFired(grievance_id="NS-000001", checkpoint="remind", fired_at=at))
        other.commit()
    with Session(engine) as s:
        s.add(CheckpointFired(grievance_id="NS-000001", checkpoint="remind", fired_at=at))
        with s.no_autoflush, pytest.raises(IntegrityError):  # conflict surfaces at commit, inside the retry loop
            append(s, _ai(1))
        s.rollback()
        assert head(s) == GENESIS
