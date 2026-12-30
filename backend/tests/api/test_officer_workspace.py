"""Tests for Officer Workspace: backend department isolation and /api/officers/me/overview."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.auth import make_token, set_password
from app.config import Settings
from app.db.models import DepartmentTask, Grievance, GrievanceStatus, TaskStatus
from app.llm.fake import FakeLLM
from app.main import create_app


def _hdr(app, officer_id: str) -> dict[str, str]:
    tok = make_token(officer_id, app.state.domain.name, app.state.settings.hmac_secret)
    return {"Authorization": f"Bearer {tok}"}


def test_department_isolation_and_overview(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'ws.db'}", hmac_secret="test-ws-secret-long-123", llm_provider="fake")
    app = create_app(settings, seed=True, llm=FakeLLM({}))
    with TestClient(app) as c:
        now = datetime.now(timezone.utc)
        with Session(app.state.engine) as s:
            set_password(s, "district", "D002-O2", "Demo@123")
            set_password(s, "district", "D005-O2", "Demo@123")
            # D002 Water case
            s.add(Grievance(
                id="NS-W001", domain="district", category_id="C003", department_id="D002", officer_id="D002-O2",
                description="Water leak", description_redacted="Water leak", language="en", taluka="Loha",
                priority="HIGH", status=GrievanceStatus.ASSIGNED, submitted_at=now, due_at=now + timedelta(days=3),
            ))
            # D005 Electricity case (unrelated to D002)
            s.add(Grievance(
                id="NS-E001", domain="district", category_id="C009", department_id="D005", officer_id="D005-O2",
                description="Streetlight off", description_redacted="Streetlight off", language="en", taluka="Loha",
                priority="MEDIUM", status=GrievanceStatus.ASSIGNED, submitted_at=now, due_at=now + timedelta(days=5),
            ))
            # D001 PWD case SHARED with D002 via DepartmentTask
            s.add(Grievance(
                id="NS-S001", domain="district", category_id="C001", department_id="D001", officer_id="D001-O2",
                description="Road dug near pipe", description_redacted="Road dug near pipe", language="en", taluka="Loha",
                priority="HIGH", status=GrievanceStatus.IN_PROGRESS, submitted_at=now, due_at=now + timedelta(days=4),
            ))
            s.add(DepartmentTask(
                id="NS-S001-T1", grievance_id="NS-S001", number=1, category_id="C003",
                department_id="D002", officer_id="D002-O2", description="Check pipe valve",
                mandatory=True, primary=False, status=TaskStatus.READY.value,
                created_by="D001-O1", created_at=now, due_at=now + timedelta(days=2),
            ))
            s.commit()

        # Water Supply L1 sees NS-W001 and shared NS-S001, NOT unrelated NS-E001
        w_ids = {r["grievance_id"] for r in c.get("/api/grievances", headers=_hdr(app, "D002-O2")).json()}
        assert "NS-W001" in w_ids
        assert "NS-S001" in w_ids
        assert "NS-E001" not in w_ids

        # Electricity L1 sees NS-E001, NOT NS-W001 or NS-S001
        e_ids = {r["grievance_id"] for r in c.get("/api/grievances", headers=_hdr(app, "D005-O2")).json()}
        assert "NS-E001" in e_ids
        assert "NS-W001" not in e_ids
        assert "NS-S001" not in e_ids

        # Supervisor sees all
        sup_ids = {r["grievance_id"] for r in c.get("/api/grievances", headers=_hdr(app, "D001-O1")).json()}
        assert {"NS-W001", "NS-E001", "NS-S001"}.issubset(sup_ids)

        # Overview returns personalized profile + real counts
        ov = c.get("/api/officers/me/overview", headers=_hdr(app, "D002-O2"))
        assert ov.status_code == 200
        body = ov.json()
        assert body["officer"]["department_id"] == "D002"
        assert body["counts"]["assigned_grievances"] == 2
        assert body["counts"]["pending_tasks"] == 1
        assert any(item["grievance_id"] == "NS-W001" for item in body["priority_queue"])
