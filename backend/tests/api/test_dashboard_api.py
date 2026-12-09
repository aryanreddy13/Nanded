from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus
from app.llm.fake import FakeLLM
from app.main import create_app

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'd.db'}", hmac_secret="t", llm_provider="fake"),
                     seed=True, llm=FakeLLM({}))
    with TestClient(app) as c:
        yield c, app


def test_audit_head(ctx):
    c, _ = ctx
    empty = c.get("/api/audit-logs/head").json()
    assert empty["seq"] == 0 and len(empty["hash"]) == 64 and empty["date"]
    c.post("/api/admin/config/switch", params={"domain": "district"}, headers={"X-User-Id": "a"})
    head = c.get("/api/audit-logs/head").json()
    assert head["seq"] == 1 and head["hash"] == c.get("/api/audit-logs").json()[-1]["hash"]


def test_workload_counts_open_cases(ctx):
    c, app = ctx
    officer = next(iter(app.state.domain.officers.values()))
    with Session(app.state.engine) as s:
        for i, st in enumerate([GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.CLOSED]):
            s.add(Grievance(id=f"NS-{i:06d}", domain="district", category_id="C001", department_id=officer.department_id,
                            officer_id=officer.officer_id, description="x", description_redacted="x", language="en",
                            taluka="Loha", priority="HIGH", status=st, submitted_at=NOW, due_at=NOW + timedelta(days=1)))
        s.commit()
    rows = {r["officer_id"]: r for r in c.get("/api/officers/workload").json()}
    assert len(rows) == len(app.state.domain.officers)
    assert rows[officer.officer_id]["open"] == 2 and rows[officer.officer_id]["max_load"] == officer.max_load
    assert "name" in rows[officer.officer_id]


def test_queue_lists_grievances_with_policy_reason(ctx):
    c, app = ctx
    with Session(app.state.engine) as s:
        s.add(Grievance(id="NS-000009", domain="district", category_id="C001", department_id="D001", description="x 9876543210",
                        description_redacted="x [PHONE]", language="en", taluka="Loha", priority="HIGH",
                        status=GrievanceStatus.HUMAN_REVIEW, submitted_at=NOW, due_at=NOW + timedelta(days=1)))
        s.commit()
    rows = c.get("/api/grievances").json()
    assert rows[0]["grievance_id"] == "NS-000009" and "9876543210" not in str(rows)
    assert {"priority", "status", "summary_en", "sentiment", "policy_reason", "confidence"} <= set(rows[0])
    assert rows[0]["confidence"]["label"] == "recommendation"


def test_cors_allows_vite_dev(ctx):
    c, _ = ctx
    r = c.options("/api/categories", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
