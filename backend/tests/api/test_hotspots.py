"""Tests for GIS hotspot map endpoint (H3 cells, centroids only, sensitive excluded below taluka)."""
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus
from app.llm.fake import FakeLLM
from app.main import create_app


def test_hotspots_exclude_sensitive_cells_below_taluka(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'hs.db'}", hmac_secret="test-hs", llm_provider="fake"),
        seed=True,
        llm=FakeLLM({}),
    )
    now = datetime.now(timezone.utc)
    with TestClient(app) as c:
        with Session(app.state.engine) as s:
            s.add(Grievance(
                id="NS-900001", domain="district", category_id="C001", department_id="D001",
                description="raw", description_redacted="pothole", language="en",
                taluka="Loha", locality="Loha Town", lat=18.9001, lon=77.1001,
                priority="HIGH", status=GrievanceStatus.ASSIGNED, sensitive=False,
                submitted_at=now, due_at=now,
            ))
            s.add(Grievance(
                id="NS-900002", domain="district", category_id="C017", department_id="D018",
                description="raw sens", description_redacted="safety", language="en",
                taluka="Nanded", locality="Vazirabad", lat=19.1601, lon=77.3101,
                priority="CRITICAL", status=GrievanceStatus.HUMAN_REVIEW, sensitive=True,
                submitted_at=now, due_at=now,
            ))
            s.commit()

        r = c.get("/api/insights/hotspots", params={"res": 7})
        assert r.status_code == 200
        body = r.json()
        assert len(body["cells"]) == 1
        cell = body["cells"][0]
        assert cell["taluka"] == "Loha"
        assert cell["count"] == 1
        assert cell["open_count"] == 1
        assert cell["priority"] == "HIGH"
        assert len(cell["boundary"]) >= 6
        # Exact citizen coordinates 18.9001/77.1001 must not be echoed as raw GPS; center is H3/centroid
        assert cell["center"] != [18.9001, 77.1001]
        # Sensitive case appears only at taluka summary level, never as a sub-taluka cell
        assert any(t["taluka"] == "Nanded" and t["sensitive_count"] == 1 for t in body["taluka_summary"])
