"""Tests & Scenarios A-E for Extension 05: Temporary State Management Using Redis (24-Hour TTL)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus, SubmissionIdempotency, VerificationCycle
from app.db.session import get_engine, init_db
from app.llm.fake import FakeLLM
from app.llm.schemas import IntakeDraftLLM
from app.main import create_app
from app.temp_state import DEFAULT_TTL_S, MemoryTempStore, TempStateForbidden, TempStateUnavailable


def _fake_llm():
    def respond(system, user):
        return IntakeDraftLLM(
            category_id="C003", description="Water leakage near bus stand", taluka="Loha",
            locality="Loha Town", urgency="high", language="en", confidence=0.92,
            summary_en="Water leakage", sentiment="calm",
        )
    return FakeLLM({IntakeDraftLLM: respond})


def test_temp_store_24h_ttl_refresh_expiry_and_ownership():
    now = [1000.0]
    store = MemoryTempStore(ttl_s=DEFAULT_TTL_S, clock=lambda: now[0])
    assert store.ttl_s == 86_400

    # Save draft with 24h TTL
    meta = store.put("draft", "d-1", "anon:sess-1", {"description": "Water leak"})
    assert meta["expires_in_s"] == 86_400

    # Unauthorised user blocked
    try:
        store.get("draft", "d-1", "anon:sess-2")
        raise AssertionError("expected TempStateForbidden")
    except TempStateForbidden:
        pass

    # Resume within 24h refreshes TTL
    now[0] += 20 * 3600
    rec = store.get("draft", "d-1", "anon:sess-1", refresh_ttl=True)
    assert rec is not None and rec["payload"]["description"] == "Water leak"
    assert rec["expires_in_s"] == 86_400

    # After 24h of inactivity, automatically expires
    now[0] += 24 * 3600 + 1
    assert store.get("draft", "d-1", "anon:sess-1") is None


def test_redis_unavailable_raises_and_never_claims_saved(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'e5.db'}", hmac_secret="test-secret-ext05-long", llm_provider="fake")
    app = create_app(settings, seed=True, llm=_fake_llm())
    with TestClient(app) as c:
        app.state.temp_state.available = False
        r = c.put(
            "/api/temp/drafts/d-down",
            headers={"X-Session-Id": "session-12345"},
            json={"payload": {"description": "Pothole"}},
        )
        assert r.status_code == 503
        assert "saved" not in r.json().get("detail", "").lower() or "could not save" in r.json().get("detail", "").lower()


def test_api_save_resume_owner_isolation_and_lost_response_idempotent_retry(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'e5_api.db'}", hmac_secret="test-secret-ext05-api-long", llm_provider="fake")
    app = create_app(settings, seed=True, llm=_fake_llm())
    with TestClient(app) as c:
        # Scenario A: Save draft, leave midway, resume within 24h
        d = c.post("/api/intake/draft", json={"session_id": "sess-alpha", "text": "Water leakage near Loha bus stand"}).json()
        draft_id = d["draft_id"]
        idem_key = "idem-water-001"
        r_save = c.put(
            f"/api/temp/drafts/{draft_id}",
            headers={"X-Session-Id": "sess-alpha"},
            json={"payload": {"category_id": "C003", "taluka": "Loha", "answers": {}}, "idempotency_key": idem_key},
        )
        assert r_save.status_code == 200
        assert r_save.json()["status"] == "saved"
        assert r_save.json()["expires_in_s"] == 86_400

        # Ownership check: another session cannot access the draft
        r_other = c.get(f"/api/temp/drafts/{draft_id}", headers={"X-Session-Id": "sess-intruder"})
        assert r_other.status_code == 403

        # Scenario B: Resume draft (returns preserved payload & policy version)
        r_res = c.get(f"/api/temp/drafts/{draft_id}", headers={"X-Session-Id": "sess-alpha"})
        assert r_res.status_code == 200
        assert r_res.json()["status"] == "draft"
        assert r_res.json()["payload"]["category_id"] == "C003"
        assert "newly_required_fields" in r_res.json()

        # Scenario C: Submit grievance, simulate lost response, retry with same idempotency_key
        sub1 = c.post("/api/grievances", json={"draft_id": draft_id, "confirm": True, "idempotency_key": idem_key})
        assert sub1.status_code == 201
        gid1 = sub1.json()["grievance_id"]

        sub2 = c.post("/api/grievances", json={"draft_id": draft_id, "confirm": True, "idempotency_key": idem_key})
        assert sub2.status_code == 200
        assert sub2.json()["grievance_id"] == gid1
        assert sub2.json()["idempotent"] is True

        # Redis draft was cleaned up after DB persistence succeeded
        r_after = c.get(f"/api/temp/drafts/{draft_id}", headers={"X-Session-Id": "sess-alpha"})
        assert r_after.status_code == 200
        assert r_after.json()["status"] == "submitted"
        assert r_after.json()["grievance_id"] == gid1

        # Exactly one Grievance & one SubmissionIdempotency row exist
        with Session(app.state.engine) as s:
            assert len(list(s.exec(select(Grievance)))) == 1
            assert len(list(s.exec(select(SubmissionIdempotency)))) == 1


def test_redis_restart_preserves_primary_db_grievances_and_pending_verifications(tmp_path):
    engine = get_engine(Settings(database_url=f"sqlite:///{tmp_path / 'e5_restart.db'}", hmac_secret="test-secret-ext05-r"))
    init_db(engine)
    store = MemoryTempStore(ttl_s=86_400)
    store.put("draft", "temp-1", "anon:s1", {"text": "unfinished"})
    store.put("remind", "NS-000001:reminder", "system", {"sent": 1})

    now = datetime(2026, 12, 30, 6, 0, tzinfo=timezone.utc)
    with Session(engine) as s:
        s.add(Grievance(
            id="NS-000001", domain="district", category_id="C003", department_id="D002",
            description="Water leak", description_redacted="Water leak", language="en", taluka="Loha",
            priority="HIGH", status=GrievanceStatus.PROVISIONALLY_CLOSED, submitted_at=now, due_at=now + timedelta(days=3),
        ))
        s.add(VerificationCycle(
            grievance_id="NS-000001", number=1, state="AWAITING_CITIZEN_CONFIRMATION",
            opened_at=now, asked_at=now, reminders_sent=1,
        ))
        s.commit()

    # Simulate Redis flush / restart
    store.clear()
    assert store.get("draft", "temp-1", "anon:s1") is None

    # Primary DB still preserves official grievance & pending verification requirement
    with Session(engine) as s:
        g = s.get(Grievance, "NS-000001")
        cyc = s.exec(select(VerificationCycle).where(VerificationCycle.grievance_id == "NS-000001")).first()
        assert g is not None and g.status == GrievanceStatus.PROVISIONALLY_CLOSED
        assert cyc is not None and cyc.state == "AWAITING_CITIZEN_CONFIRMATION" and cyc.reminders_sent == 1
    engine.dispose()


def test_concurrent_retries_with_same_idempotency_key_create_one_grievance(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'e5_conc.db'}", hmac_secret="test-secret-ext05-conc", llm_provider="fake")
    app = create_app(settings, seed=True, llm=_fake_llm())
    with TestClient(app) as c:
        d = c.post("/api/intake/draft", json={"session_id": "sess-conc", "text": "Water leakage near Loha bus stand"}).json()
        draft_id = d["draft_id"]

        def send_once(_):
            return c.post("/api/grievances", json={"draft_id": draft_id, "confirm": True, "idempotency_key": "idem-conc-999"})

        with ThreadPoolExecutor(max_workers=4) as ex:
            results = list(ex.map(send_once, range(4)))
        ids = {r.json()["grievance_id"] for r in results if r.status_code in (200, 201)}
        assert len(ids) == 1
        with Session(app.state.engine) as s:
            assert len(list(s.exec(select(Grievance)))) == 1
