"""Tests for Sevak (LangGraph citizen assistant): safety, PII, masked tokens, domain grounding, rate/length limits."""
import json

import pytest
from sqlmodel import Session, select

from app.agents.sevak import MAX_MESSAGE_CHARS, SevakThrottle
from app.config import Settings
from app.core.policy.shield import apply_shield
from app.db.models import EmergencyAlert, Grievance, GrievanceStatus, LedgerEntry
from app.ledger.chain import verify
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import SevakReplyLLM
from app.main import create_app
from tests.api.test_closure_flow import PHONE, add
from tests.auth import ANON, staff_client


def _make_app(tmp_path, llm=None):
    return create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'sevak.db'}", hmac_secret="test-secret-key-sevak", llm_provider="fake"),
        seed=True, llm=llm,
    )


def test_faq_and_catalog_use_active_domain_demo_data_and_never_write_ledger(tmp_path):
    llm = FakeLLM({
        SevakReplyLLM: [
            SevakReplyLLM(intent="catalog", reply="Water Supply takes Water Supply (demo data), SLA 3 days.", confidence=0.9, reasoning_summary="catalog"),
            SevakReplyLLM(intent="complaint", reply="I can help you register this pothole complaint.", confidence=0.92, reasoning_summary="complaint"),
        ]
    })
    app = _make_app(tmp_path, llm)
    with staff_client(app) as c:
        r1 = c.post("/api/sevak/chat", headers=ANON, json={
            "session_id": "sess-a", "message": "What is the SLA for water supply? Call 9876543210", "language": "en",
        })
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["demo_data"] is True and "demo data" in b1["reply"]
        # PII must be redacted BEFORE reaching the LLM and demo contacts never leaked
        assert "9876543210" not in llm.calls[0]["user"] and "[PHONE]" in llm.calls[0]["user"]
        assert "example.invalid" not in llm.calls[0]["system"] and "MOCK-WEBHOOK" not in llm.calls[0]["system"]

        # Complaint intent offers Register action with carried redacted text, creating NO grievance or draft
        r2 = c.post("/api/sevak/chat", headers=ANON, json={
            "session_id": "sess-a", "message": "Big pothole near Loha stand, phone 9876543210", "language": "hi",
        })
        b2 = r2.json()
        assert "register" in b2["actions"] and "[PHONE]" in (b2["carry_text"] or "")
        assert "9876543210" not in (b2["carry_text"] or "")
        with Session(app.state.engine) as s:
            assert s.exec(select(Grievance)).all() == []
            assert s.exec(select(LedgerEntry)).all() == []  # NO ledger entry for FAQ/complaint handoff


def test_danger_to_life_shows_108_112_alerts_by_itself_and_hashes_session(tmp_path):
    app = _make_app(tmp_path, FakeLLM())
    with staff_client(app) as c:
        r = c.post("/api/sevak/chat", headers=ANON, json={
            "session_id": "raw-citizen-session-123", "message": "मुझे सीने में दर्द हो रहा है", "language": "hi",
        })
        assert r.status_code == 200
        b = r.json()
        assert b["emergency"] is True
        assert set(b["actions"]) >= {"sos", "call_108", "call_112"}
        with Session(app.state.engine) as s:
            assert s.exec(select(EmergencyAlert)).all() == [] and "नहीं भेजी जा सकी" in b["reply"]  # no mail service here, and it says so
            entries = [json.loads(e.record_json) for e in s.exec(select(LedgerEntry)).all()]
            assert [e["tool"] for e in entries] == ["emergency_alert", "sevak_emergency"] and entries[0]["decision"] == "ALERT_OFF"
            assert all(e["record_id"].startswith("session:") and "raw-citizen-session-123" not in e["record_id"] for e in entries)
            assert verify(s).ok


def test_status_lookup_respects_track_rules_and_requires_masked_token_for_sensitive_or_uncat(tmp_path):
    app = _make_app(tmp_path, FakeLLM())
    with staff_client(app) as c:
        add(app, gid="NS-000001", sensitive=False)
        domain = app.state.domain
        sens_cat = next(cat for cat in domain.categories.values() if cat.sensitive)
        shield = apply_shield("sensitive complaint", sens_cat, domain)
        add(app, gid="NS-000002", sensitive=True, token_hash=shield.token_hash)
        # Sensitive case with NO shield token (e.g. uncategorised or missing token)
        add(app, gid="NS-000003", sensitive=True, token_hash=None)
        with Session(app.state.engine) as s:
            g_uncat = s.get(Grievance, "NS-000003")
            g_uncat.sensitive = False
            g_uncat.category_id = None
            s.add(g_uncat)
            s.commit()

        # Standard case works directly without revealing PII or officer score
        pub = c.post("/api/sevak/chat", headers=ANON, json={
            "session_id": "s1", "message": "Status of NS-000001", "language": "en",
        }).json()
        assert pub["status_card"]["grievance_id"] == "NS-000001"
        assert "not a guaranteed resolution date" in pub["reply"]

        # Sensitive without token -> withheld completely
        need = c.post("/api/sevak/chat", headers=ANON, json={
            "session_id": "s1", "message": "Check NS-000002", "language": "en",
        }).json()
        assert need["needs_token"] is True and need["status_card"] is None

        # Wrong token -> rejected, nothing revealed
        bad = c.post("/api/sevak/chat", headers=ANON, json={
            "session_id": "s1", "message": "Check NS-000002", "grievance_id": "NS-000002", "case_token": "wrong-token", "language": "en",
        }).json()
        assert bad["needs_token"] is True and bad["token_invalid"] is True and bad["status_card"] is None

        # Valid token -> shows status card while keeping text/officer hidden and never logging token
        ok = c.post("/api/sevak/chat", headers=ANON, json={
            "session_id": "s1", "message": "Check NS-000002", "grievance_id": "NS-000002", "case_token": shield.token, "language": "en",
        }).json()
        assert ok["needs_token"] is False and ok["status_card"]["grievance_id"] == "NS-000002"
        assert "potholes" not in json.dumps(ok)

        # Uncategorised without token -> says status cannot be shown in chat
        uncat = c.post("/api/sevak/chat", headers=ANON, json={
            "session_id": "s1", "message": "Status NS-000003", "language": "mr",
        }).json()
        assert uncat["status_restricted"] is True and uncat["needs_token"] is False and uncat["status_card"] is None

        with Session(app.state.engine) as s:
            raw_ledger = "\n".join(e.record_json for e in s.exec(select(LedgerEntry)).all())
            assert shield.token not in raw_ledger
            assert verify(s).ok


def test_llm_down_returns_fixed_menu_and_logs_fallback(tmp_path):
    app = _make_app(tmp_path, FakeLLM(raise_error=LLMError("provider down")))
    with staff_client(app) as c:
        r = c.post("/api/sevak/chat", headers=ANON, json={"session_id": "s-down", "message": "Hello", "language": "en"})
        assert r.status_code == 200
        b = r.json()
        assert b["fallback"] is True and set(b["actions"]) >= {"register", "track", "sos"}
        with Session(app.state.engine) as s:
            entry = json.loads(s.exec(select(LedgerEntry)).one().record_json)
            assert entry["tool"] == "sevak_fallback" and entry["policy_rule"] == "RULE-12"
            assert "s-down" not in entry["record_id"]


def test_message_length_and_rate_limits(tmp_path):
    app = _make_app(tmp_path, FakeLLM({
        SevakReplyLLM: [SevakReplyLLM(intent="help", reply="Use Register.", confidence=0.9)]
    }))
    app.state.sevak_throttle = SevakThrottle(session_limit=2, global_limit=10, window_s=60.0)
    with staff_client(app) as c:
        too_long = c.post("/api/sevak/chat", headers=ANON, json={
            "session_id": "rl", "message": "x" * (MAX_MESSAGE_CHARS + 1), "language": "en",
        })
        assert too_long.status_code == 422
        assert c.post("/api/sevak/chat", headers=ANON, json={"session_id": "rl", "message": "hi", "language": "en"}).status_code == 200
        assert c.post("/api/sevak/chat", headers=ANON, json={"session_id": "rl", "message": "hi2", "language": "en"}).status_code == 200
        limited = c.post("/api/sevak/chat", headers=ANON, json={"session_id": "rl", "message": "hi3", "language": "en"})
        assert limited.status_code == 429


@pytest.mark.parametrize("lang", ["en", "mr", "hi"])
def test_what_goes_with_every_question_is_short_and_complete(lang):
    from app.agents.sevak import _domain_catalog_prompt
    from app.config import REPO_ROOT
    from app.domain.loader import load_domain

    domain = load_domain("district", REPO_ROOT)
    text = _domain_catalog_prompt(domain, lang)
    assert all(f"- {i}: " in text for i in (*domain.categories, *domain.departments))
    assert "C001" in text and f"{domain.categories['C001'].sla_days} days" in text
    assert text.count("Himayatnagar") < 3 and len(text) < (7500 if lang == "en" else 9500)
