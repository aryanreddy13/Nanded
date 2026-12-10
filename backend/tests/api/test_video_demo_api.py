"""Tests for presentational graph/FCAW showcase APIs and DEMO_MODE reset guard."""
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus
from app.main import create_app


def test_graph_and_fcaw_endpoints_enforce_privacy_and_labels(tmp_path):
    s = Settings(database_url=f"sqlite:///{tmp_path / 'v.db'}", hmac_secret="t", llm_provider="fake", demo_mode=False)
    app = create_app(s, seed=True)
    with TestClient(app) as c:
        now = datetime.now(timezone.utc)
        with Session(app.state.engine) as db:
            db.add(Grievance(
                id="NS-000101", domain="district", category_id="C008", department_id="D003",
                officer_id="D003-O3", description="Drain D-04 blocked in Lahan",
                description_redacted="Drain D-04 blocked in Lahan", english_text="Drain D-04 blocked in Lahan",
                language="en", taluka="Ardhapur", locality="Lahan", priority="HIGH",
                status=GrievanceStatus.ASSIGNED, sensitive=False,
                signals_json=json.dumps({"asset": "Drain D-04 (Lahan)", "auditor_agreement": 0.9, "precedent_agreement": 0.8}),
                submitted_at=now - timedelta(days=1), due_at=now + timedelta(days=1),
            ))
            db.add(Grievance(
                id="NS-000102", domain="district", category_id="C017", department_id="D017",
                officer_id="D017-O2", description="SECRET harassment detail should not leak",
                description_redacted="SECRET harassment detail should not leak", english_text="harassment near bus stand",
                language="en", taluka="Nanded", locality="CIDCO", priority="CRITICAL",
                status=GrievanceStatus.HUMAN_REVIEW, sensitive=True,
                submitted_at=now - timedelta(hours=2), due_at=now + timedelta(hours=22),
            ))
            db.commit()

        g_res = c.get("/api/insights/graph")
        assert g_res.status_code == 200
        g_body = g_res.json()
        assert "SECRET harassment detail" not in g_res.text
        sens_node = next(n for n in g_body["nodes"] if n["id"] == "NS-000102")
        assert sens_node["sensitive"] is True and sens_node["label"] == ""
        assert any(n["kind"] == "asset" and n["label"] == "Drain D-04 (Lahan)" for n in g_body["nodes"])

        ov = c.get("/api/admin/fcaw/overview")
        assert ov.status_code == 200
        ov_body = ov.json()
        assert ov_body["label"] == "recommendation"
        assert set(ov_body["functions"]) == {
            "duplicate", "priority", "delay_risk", "closure_risk", "routing_confidence", "root_cause"
        }
        assert len(ov_body["calibration_metrics"]) >= 3

        case = c.get("/api/admin/fcaw/case/NS-000101?profile=calibrated")
        assert case.status_code == 200
        case_body = case.json()
        assert case_body["label"] == "recommendation"
        assert "officer_reliability" not in case.text
        assert case_body["withheld_signals"] == 0
        assert "severity" in case_body["signals_cache"]

        # DEMO_MODE=false blocks /api/admin/demo/reset
        reset_res = c.post("/api/admin/demo/reset?clip=1", headers={"X-User-Id": "D001-O1"})
        assert reset_res.status_code == 403


def test_video_seed_and_demo_reset_when_demo_mode_enabled(tmp_path):
    s = Settings(database_url=f"sqlite:///{tmp_path / 'vd.db'}", hmac_secret="t", llm_provider="fake", demo_mode=True)
    app = create_app(s, seed=True)
    with TestClient(app) as c:
        h = c.get("/health").json()
        assert h["demo_mode"] is True

        res = c.post("/api/admin/demo/reset?clip=3", headers={"X-User-Id": "D001-O1"})
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["top_root_cause"] == "Drain D-04 (Lahan)"
        assert body["ledger_valid"] is True
        assert body["grievances"] >= 60

        # Duplicate pair in Lahan computes live pairwise duplicate FCAW on Decision Core endpoint
        dup_en = body["clip_cases"]["dup_en"]
        fc = c.get(f"/api/admin/fcaw/case/{dup_en}").json()
        assert fc["duplicate_partner"] == body["clip_cases"]["dup_hi"]
        assert fc["functions"]["duplicate"]["score"] is not None

        # Silent zones flags Naigaon
        sz = c.get("/api/insights/silent-zones").json()
        assert any(r["flagged"] and r["taluka"] == "Naigaon" for r in sz)

        # Audit verify passes
        assert c.get("/api/audit-logs/verify").json()["ok"] is True

        # Alerts cadence exposes mock-only RULE-9 tiers from domain config
        cad = c.get("/api/alerts/cadence").json()
        assert cad["mock_only"] is True and [t["tier"] for t in cad["tiers"]] == ["Critical", "High", "Medium", "Low"]

        # Clip 4 case exposes checkpoints, reminder outbox, and alert history
        r4 = c.post("/api/admin/demo/reset?clip=4", headers={"X-User-Id": "D001-O1"}).json()
        sla_id = r4["clip_cases"]["sla_74"]
        detail = c.get(f"/api/grievances/{sla_id}").json()
        assert [cp["kind"] for cp in detail["checkpoints"]] == ["remind", "workload", "escalate"]
        assert detail["reminders_sent"] == 1
        assert len(detail["notifications"]) >= 1
        assert len(detail["alerts"]) >= 1

        # Clip 5 prepares low-risk routine case ASSIGNED for live closure + suspicious closure open with dispute option
        r5 = c.post("/api/admin/demo/reset?clip=5", headers={"X-User-Id": "D001-O1"}).json()
        low_detail = c.get(f"/api/grievances/{r5['clip_cases']['close_low']}").json()
        sus_detail = c.get(f"/api/grievances/{r5['clip_cases']['close_suspicious']}").json()
        assert low_detail["status"] == "ASSIGNED" and low_detail["officer_id"] == "D001-O2"
        assert sus_detail["status"] == "IN_PROGRESS" and sus_detail["pending_closure_review"] is True

        # Switching to college domain then resetting demo returns cleanly to district without error
        sw = c.post("/api/admin/config/switch?domain=college", headers={"X-User-Id": "D001-O1"})
        assert sw.status_code == 200 and sw.json()["domain"] == "college"
        r8 = c.post("/api/admin/demo/reset?clip=8", headers={"X-User-Id": "D001-O1"})
        assert r8.status_code == 200 and c.get("/health").json()["domain"] == "district"
