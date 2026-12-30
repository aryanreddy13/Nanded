"""Tests for the LangGraph notification subgraph & single-lock dispatcher."""
import json
from datetime import datetime, timedelta, timezone
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.agents.deps import Deps
from app.agents.graph import run_pipeline
from app.agents.nodes.intake import DraftOut, Location
from app.config import REPO_ROOT, Settings
from app.core.auditor import ConformalCalibrator
from app.core.fcaw.profiles import load_profiles
from app.core.models.embeddings import HashEmbedder
from app.db.models import Grievance, GrievanceStatus, LedgerEntry, OutboxMessage
from app.db.seed import seed_domain
from app.domain.loader import load_domain
from app.jobs.clock import FakeClock
from app.jobs.scheduler import tick_once
from app.ledger.chain import verify
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, ClosureConsistencyLLM, IntakeDraftLLM
from app.main import create_app
from app.notify.channels import UnsafeRecipient
from app.notify.graph import CONFIDENTIAL, MAX_ATTEMPTS, NotifyDispatcher
from tests.agents.test_graph import DOMAIN, NOW, PLAIN, PROFILES, SENS, TIERS, StubMemory, audit_ok, make_grievance
from tests.api.test_closure_flow import GOOD, PHONE, PNG, add
from tests.auth import ANON, auth, staff_client


def _fake_llm():
    return FakeLLM({
        IntakeDraftLLM: [
            IntakeDraftLLM(
                category_id="C001", description="potholes", taluka="Loha", language="hi",
                confidence=0.95, urgency="medium", summary_en="potholes",
                english_text="Big potholes on the road", sentiment="calm",
            )
        ],
        AuditLLM: [
            AuditLLM(
                category_id="C001", department_id="D001", priority="HIGH",
                sensitive=False, confidence=0.97, reasoning_summary="road",
            )
        ],
        ClosureConsistencyLLM: [GOOD],
    })


class RecordingMockChannel:
    mock = True

    def __init__(self, *, fail_times: int = 0, always_fail: bool = False, delay_s: float = 0.0):
        self.fail_times = fail_times
        self.always_fail = always_fail
        self.delay_s = delay_s
        self.calls: list[dict] = []
        self._lock = threading.Lock()

    def deliver(self, payload: dict) -> None:
        if self.delay_s:
            time.sleep(self.delay_s)
        with self._lock:
            idx = len(self.calls)
            self.calls.append(payload)
        if self.always_fail or idx < self.fail_times:
            raise RuntimeError(f"simulated error #{idx + 1}")


class RealChannelWithPlaceholderCheck:
    mock = False

    def __init__(self):
        self.calls: list[dict] = []

    def deliver(self, payload: dict) -> None:
        self.calls.append(payload)


def _seed_grievance(session: Session, gid: str = "NS-000001", *, sensitive: bool = False, category_id: str | None = "C001"):
    now = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
    g = Grievance(
        id=gid, domain="district", category_id=category_id, department_id="D001",
        description="Raw secret text", description_redacted="Redacted text",
        english_text="English text", summary_en="Summary",
        language="en", taluka="Loha", priority="MEDIUM",
        sensitive=sensitive, status=GrievanceStatus.ASSIGNED,
        submitted_at=now, due_at=now + timedelta(days=5),
    )
    session.add(g)
    session.commit()


def test_graph_keeps_row_channel_marks_mock_delivered_and_logs_ledger():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    domain = load_domain("district", REPO_ROOT)
    with Session(engine) as s:
        seed_domain(s, domain)
        _seed_grievance(s, "NS-000001")
        s.add_all([
            OutboxMessage(channel="whatsapp", recipient_ref="citizen:1", template="citizen_registered",
                          body_redacted="Registered NS-000001", grievance_id="NS-000001", tier="Medium"),
            OutboxMessage(channel="email", recipient_ref="officer:D001-O1", template="assigned",
                          body_redacted="Assigned NS-000001", grievance_id="NS-000001", tier="High"),
            OutboxMessage(channel="webhook", recipient_ref="MOCK-WEBHOOK-D001", template="work_order",
                          body_redacted='{"event":"WORK_ORDER"}', grievance_id="NS-000001", tier="Critical"),
        ])
        s.commit()

    spy = {ch: RecordingMockChannel() for ch in ("whatsapp", "email", "webhook")}
    stats = NotifyDispatcher(engine, channels=spy).dispatch_once("NS-000001")
    assert stats == {"pending": 3, "sent": 3, "failed": 0}

    with Session(engine) as s:
        rows = s.exec(select(OutboxMessage).order_by(OutboxMessage.id)).all()
        assert len(rows) == 3  # no extra messages created
        assert [(r.channel, r.recipient_ref, r.delivered, r.failed, r.attempts) for r in rows] == [
            ("whatsapp", "citizen:1", True, False, 1),
            ("email", "officer:D001-O1", True, False, 1),
            ("webhook", "MOCK-WEBHOOK-D001", True, False, 1),
        ]
        assert all(r.delivered_at is not None and r.last_error is None for r in rows)
        entries = [json.loads(e.record_json) for e in s.exec(select(LedgerEntry).order_by(LedgerEntry.seq)).all()]
        nd_entries = [e for e in entries if e.get("tool") == "notify_dispatch"]
        assert len(nd_entries) == 3
        assert all(e["actor"] == "AI_SYSTEM" and e["policy_rule"] == "RULE-9" and e["decision"] == "DELIVERED" for e in nd_entries)
        assert verify(s).ok


def test_graph_redacts_pii_and_suppresses_confidential_bodies():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    domain = load_domain("district", REPO_ROOT)
    with Session(engine) as s:
        seed_domain(s, domain)
        _seed_grievance(s, "NS-PUB", sensitive=False, category_id="C001")
        _seed_grievance(s, "NS-SENS", sensitive=True, category_id="C001")
        _seed_grievance(s, "NS-UNCAT", sensitive=False, category_id=None)
        s.add_all([
            OutboxMessage(channel="whatsapp", recipient_ref="citizen:1", template="t",
                          body_redacted="Call 9876543210 on NS-PUB", grievance_id="NS-PUB", tier="Low"),
            OutboxMessage(channel="webhook", recipient_ref="MOCK-WEBHOOK-D017", template="t",
                          body_redacted="Secret harassment details", grievance_id="NS-SENS", tier="High"),
            OutboxMessage(channel="webhook", recipient_ref="MOCK-WEBHOOK-D001", template="t",
                          body_redacted="Uncategorised secret", grievance_id="NS-UNCAT", tier="Low"),
        ])
        s.commit()

    wa, wh = RecordingMockChannel(), RecordingMockChannel()
    NotifyDispatcher(engine, channels={"whatsapp": wa, "webhook": wh}).dispatch_once()
    assert "9876543210" not in wa.calls[0]["body_redacted"]
    assert "[PHONE]" in wa.calls[0]["body_redacted"]
    assert [c["body_redacted"] for c in wh.calls] == [CONFIDENTIAL, CONFIDENTIAL]


def test_graph_refuses_placeholder_on_non_mock_channel():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(OutboxMessage(channel="email", recipient_ref="pwd.nanded@example.invalid", template="reminder",
                            body_redacted="SLA reminder", grievance_id="NS-000001", tier="High"))
        s.commit()

    real = RealChannelWithPlaceholderCheck()
    stats = NotifyDispatcher(engine, channels={"email": real}).dispatch_once()
    assert real.calls == []
    assert stats == {"pending": 1, "sent": 0, "failed": 1}

    with Session(engine) as s:
        row = s.exec(select(OutboxMessage)).one()
        assert row.delivered is False and row.failed is True and row.attempts == MAX_ATTEMPTS
        assert "UnsafeRecipient" in (row.last_error or "")


def test_graph_retries_up_to_3_attempts_and_surfaces_failure_to_officer(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'r.db'}", hmac_secret="t", llm_provider="fake"),
        seed=True, llm=_fake_llm(),
    )
    with staff_client(app) as c:
        # Stop background worker before submit so deterministic test channels handle every row.
        app.state.notify_dispatcher.stop()
        d = c.post("/api/intake/draft", json={"session_id": "s", "text": "लोहा में सड़क पर गड्ढे हैं", "language": "hi"}).json()
        gid = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": PHONE}).json()["grievance_id"]

        flaky_wa = RecordingMockChannel(fail_times=2)  # fails 1 & 2, succeeds on 3rd attempt
        dead_wh = RecordingMockChannel(always_fail=True)  # fails all 3 attempts
        d2 = NotifyDispatcher(app.state.engine, channels={"whatsapp": flaky_wa, "webhook": dead_wh})
        stats = d2.dispatch_once(gid)
        assert stats["sent"] >= 1 and stats["failed"] >= 1
        wa_registered_calls = [c for c in flaky_wa.calls if c["template"] == "citizen_registered"]
        assert len(wa_registered_calls) == 3  # failed attempts 1 & 2, succeeded on 3rd
        assert len(dead_wh.calls) == 3

        assert c.get(f"/api/grievances/{gid}/messages", headers=ANON).status_code == 401
        rows = c.get(f"/api/grievances/{gid}/messages").json()
        wa_msg = next(r for r in rows if r["channel"] == "whatsapp" and r["template"] == "citizen_registered")
        wh_msg = next(r for r in rows if r["channel"] == "webhook")
        assert wa_msg["delivered"] is True and wa_msg["failed"] is False and wa_msg["attempts"] == 3
        assert wh_msg["delivered"] is False and wh_msg["failed"] is True and wh_msg["attempts"] == 3
        assert "simulated error" in (wh_msg["last_error"] or "")


def test_concurrent_dispatch_serialized_single_send(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'concurrent.db'}")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        for i in range(4):
            s.add(OutboxMessage(channel="whatsapp", recipient_ref=f"citizen:{i}", template="citizen_registered",
                                body_redacted=f"msg {i}", grievance_id=f"NS-{i:06d}", tier="Low"))
        s.commit()

    slow = RecordingMockChannel(delay_s=0.02)
    dispatcher = NotifyDispatcher(engine, channels={"whatsapp": slow})
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: dispatcher.dispatch_once(), range(6)))

    assert len(slow.calls) == 4  # single lock prevents duplicate sends across concurrent callers
    assert sum(r["sent"] for r in results) == 4


def test_slow_notification_does_not_block_citizen_requests(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'nb.db'}", hmac_secret="t", llm_provider="fake"),
        seed=True, llm=_fake_llm(),
    )
    with staff_client(app) as c:
        app.state.notify_dispatcher.stop()
        slow = RecordingMockChannel(delay_s=0.8)
        app.state.notify_dispatcher = NotifyDispatcher(
            app.state.engine, channels={"whatsapp": slow, "webhook": slow, "email": slow}
        ).start()
        try:
            d = c.post("/api/intake/draft", json={"session_id": "s", "text": "लोहा में सड़क पर गड्ढे हैं", "language": "hi"}).json()
            t0 = time.monotonic()
            res = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": PHONE})
            elapsed = time.monotonic() - t0
            assert res.status_code == 201
            assert elapsed < 0.5
        finally:
            app.state.notify_dispatcher.stop()


@pytest.mark.parametrize("sensitive", [False, True])
def test_supervisor_graph_triggers_notify_on_standard_and_policy_guard(sensitive):
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed_domain(s, DOMAIN)
        cat = SENS if sensitive else PLAIN
        llm = FakeLLM({AuditLLM: [audit_ok(cat)]})
        triggered: list[str | None] = []

        class SpyDispatcher:
            def trigger(self, grievance_id=None):
                triggered.append(grievance_id)

        g = make_grievance(s, cat)
        deps = Deps(
            session=s, domain=DOMAIN, llm=llm, case_memory=StubMemory(),
            calibrator=ConformalCalibrator(), profiles=PROFILES, tiers=TIERS,
            now=lambda: NOW, notify_dispatcher=SpyDispatcher(),
        )
        run_pipeline(deps, g.id)
        assert g.id in triggered


def test_connected_to_watchdog_closure_dispute_and_emergency_stays_direct(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'e2e.db'}", hmac_secret="t", llm_provider="fake"),
        seed=True, llm=_fake_llm(),
    )
    with staff_client(app) as c:
        # Emergency SOS stays direct: sends immediately without OutboxMessage dependency
        sos = c.post("/api/emergency/sos", json={"session_id": "sos-1", "lat": 19.16, "lon": 77.31})
        assert sos.status_code == 200
        with Session(app.state.engine) as s:
            assert s.exec(select(OutboxMessage)).all() == []

        # Submit -> Assign (approve review if held) -> Watchdog tick -> Closure -> Dispute
        d = c.post("/api/intake/draft", json={"session_id": "s", "text": "लोहा में सड़क पर गड्ढे हैं", "language": "hi"}).json()
        body = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True, "phone": PHONE}).json()
        gid = body["grievance_id"]
        if body["status"] == "HUMAN_REVIEW":
            item = next(i for i in c.get("/api/review-queue").json() if i["grievance_id"] == gid)
            c.post(f"/api/review/{item['id']}/decision", json={"decision": "approve", "officer_id": "D001-O1"}).raise_for_status()
        with Session(app.state.engine) as s:
            g = s.get(Grievance, gid)
            officer = g.officer_id or "D001-O1"
        loc = next(l for l in app.state.domain.localities if l.taluka == "Loha")
        app.state.notify_dispatcher.dispatch_once(gid)

        # Advance fake clock past SLA so watchdog produces alerts/outbox rows & dispatches them
        clock = FakeClock(datetime.now(timezone.utc))
        app.state.clock = clock
        clock.advance(timedelta(days=10))
        tick_once(app)
        with Session(app.state.engine) as s:
            rem = s.exec(select(OutboxMessage).where(OutboxMessage.grievance_id == gid,
                                                      OutboxMessage.template.in_(["sla_reminder", "citizen_handed_up"]))).all()
            assert rem and all(m.delivered for m in rem)
            officer = s.get(Grievance, gid).officer_id  # the deadline was missed: the case went one level up

        c.post(f"/api/grievances/{gid}/closure-report", headers=auth(officer),
               files=[("files", ("a.png", PNG, "image/png"))],
               data={"officer_id": officer, "action_text": "Filled potholes with asphalt", "lat": loc.lat, "lon": loc.lon}).raise_for_status()
        with Session(app.state.engine) as s:
            g = s.get(Grievance, gid)
            assert g.status == GrievanceStatus.PROVISIONALLY_CLOSED
        c.post(f"/api/grievances/{gid}/dispute", json={"phone": PHONE, "reason": "Still broken"}, headers=ANON).raise_for_status()
        app.state.notify_dispatcher.dispatch_once(gid)

        rows = c.get(f"/api/grievances/{gid}/messages").json()
        assert len(rows) >= 4
        assert all(r["delivered"] is True and r["failed"] is False for r in rows)


def test_a_long_write_by_another_server_does_not_lose_the_result(tmp_path):
    """Delivered, but the database stayed locked past the wait: unrecorded, the message would be sent again later."""
    engine = create_engine(f"sqlite:///{(tmp_path / 'x.db').as_posix()}", connect_args={"check_same_thread": False, "timeout": 0.1})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(OutboxMessage(channel="email", recipient_ref="officer:a", template="t", body_redacted="x", tier="Low"))
        s.commit()
    other = engine.connect()

    class OtherServerWrites(RecordingMockChannel):
        def deliver(self, message):
            super().deliver(message)
            other.exec_driver_sql("BEGIN IMMEDIATE")
            threading.Timer(0.5, other.rollback).start()

    channel = OtherServerWrites()
    assert NotifyDispatcher(engine, channels={"email": channel}).dispatch_once()["sent"] == 1
    with Session(engine) as s:
        assert s.exec(select(OutboxMessage)).one().delivered
        assert verify(s).ok
    assert len(channel.calls) == 1
    other.close()
    engine.dispose()
