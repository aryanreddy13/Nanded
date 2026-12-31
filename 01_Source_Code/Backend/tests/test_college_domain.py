"""Tests for the college domain config and live domain switch."""

from app.config import REPO_ROOT, Settings
from app.domain.loader import load_domain
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM, IntakeDraftLLM
from app.main import create_app
from tests.auth import auth, staff_client


def test_college_loads_same_schema():
    d = load_domain("college", REPO_ROOT)
    assert d.name == "college"
    assert d.location_levels == ["campus", "block", "floor"]
    assert len(d.categories) >= 15
    assert len(d.departments) == 12
    assert set(d.officers) == set(d.departments) | {"SUPERVISOR"}
    assert len(d.localities) >= 6
    sensitive_subs = {c.subcategory.lower() for c in d.categories.values() if c.sensitive}
    assert any("ragging" in s for s in sensitive_subs)
    assert any("harassment" in s or "icc" in s for s in sensitive_subs)
    assert any("mental" in s for s in sensitive_subs)
    assert any("discrimination" in s for s in sensitive_subs)
    assert all(not c.auto_resolution_allowed for c in d.categories.values() if c.sensitive)
    assert all(not dep.is_real_contact for dep in d.departments.values())


def test_pipeline_runs_unchanged_on_college(tmp_path):
    llm = FakeLLM({
        IntakeDraftLLM: [
            IntakeDraftLLM(
                category_id="C109",
                description="Senior students ragging freshers in North Hostel",
                taluka="North Hostel",
                language="en",
                confidence=0.95,
                summary_en="Ragging reported in North Hostel",
                english_text="Senior students ragging freshers in North Hostel",
                sentiment="distressed",
            ),
            IntakeDraftLLM(
                category_id="C102",
                description="Unhygienic food in South Hostel mess",
                taluka="South Hostel",
                language="en",
                confidence=0.92,
                summary_en="Unhygienic food in South Hostel mess",
                english_text="Unhygienic food in South Hostel mess",
                sentiment="frustrated",
            ),
        ],
        AuditLLM: [
            AuditLLM(
                category_id="C102",
                department_id="D102",
                priority="HIGH",
                sensitive=False,
                confidence=0.95,
                reasoning_summary="mess hygiene issue",
            )
        ],
    })
    app = create_app(
        Settings(
            domain="college",
            database_url=f"sqlite:///{tmp_path / 'col.db'}",
            hmac_secret="test-college",
            llm_provider="fake",
            demo_mode=True,
        ),
        seed=True,
        llm=llm,
    )
    with staff_client(app) as c:
        assert c.get("/health").json()["domain"] == "college"

        # Sensitive ragging case -> Shield, straight to the protected department, AI close refused (RULE-1)
        d1 = c.post("/api/intake/draft", json={"session_id": "s1", "text": "ragging in North Hostel", "language": "en"}).json()
        assert d1["shield"] is True
        g1 = c.post("/api/grievances", json={"draft_id": d1["draft_id"], "confirm": True}).json()
        assert g1["status"] == "ASSIGNED"
        assert g1.get("case_token")
        refusal = c.post(
            f"/api/review/{g1['grievance_id']}/ai-suggest",
            json={"action": "close", "reasoning_summary": "resolved", "confidence": 0.99},
        )
        assert refusal.status_code == 403 and refusal.json()["detail"]["rule_id"] == "RULE-1"

        # Routine mess complaint -> ASSIGNED
        d2 = c.post("/api/intake/draft", json={"session_id": "s2", "text": "bad food in South Hostel mess", "language": "en"}).json()
        assert d2["shield"] is False
        g2 = c.post("/api/grievances", json={"draft_id": d2["draft_id"], "confirm": True}).json()
        assert g2["status"] == "ASSIGNED"


def test_switch_roundtrip(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'sw.db'}", hmac_secret="test-sw", llm_provider="fake"),
        seed=True,
        llm=FakeLLM({}),
    )
    with staff_client(app) as c:
        assert c.get("/health").json()["domain"] == "district"
        r1 = c.post("/api/admin/config/switch", params={"domain": "college"})
        assert r1.status_code == 200
        assert r1.json()["domain"] == "college"
        assert c.get("/health").json()["domain"] == "college"
        cats = c.get("/api/categories").json()
        assert any(cat["category_id"] == "C109" for cat in cats)

        r2 = c.post("/api/admin/config/switch", params={"domain": "district"},
                    headers=auth("SUPERVISOR", "test-sw", "college"))
        assert r2.status_code == 200
        assert c.get("/health").json()["domain"] == "district"
        assert len(c.get("/api/categories").json()) == 30
