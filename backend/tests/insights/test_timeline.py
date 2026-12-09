"""Tests for weekly/daily timeline replay endpoint."""
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus
from app.llm.fake import FakeLLM
from app.main import create_app


def test_timeline_buckets_weekly(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'tl.db'}", hmac_secret="test-tl", llm_provider="fake"),
        seed=True,
        llm=FakeLLM({}),
    )
    with TestClient(app) as c:
        with Session(app.state.engine) as s:
            s.add(Grievance(
                id="NS-700001", domain="district", category_id="C001", department_id="D001",
                description="x", description_redacted="x", language="en", taluka="Loha",
                priority="HIGH", status=GrievanceStatus.ASSIGNED,
                submitted_at=datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc),
                due_at=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
            ))
            s.commit()

        r = c.get("/api/insights/timeline", params={"step": "week"})
        assert r.status_code == 200
        rows = r.json()
        assert len(rows) > 0
        assert any(row["period"] == "2026-W50" and row["by_taluka"].get("Loha", 0) >= 1 for row in rows)
        assert [row["period"] for row in rows] == sorted(row["period"] for row in rows)
