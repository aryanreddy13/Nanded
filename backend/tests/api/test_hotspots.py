"""Tests for GIS hotspot map endpoint (H3 cells, centroids only, sensitive excluded below taluka)."""
from datetime import datetime, timezone

from sqlmodel import Session

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus
from app.llm.fake import FakeLLM
from app.main import create_app
from tests.auth import staff_client


def test_hotspots_exclude_sensitive_cells_below_taluka(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'hs.db'}", hmac_secret="test-hs", llm_provider="fake"),
        seed=True,
        llm=FakeLLM({}),
    )
    now = datetime.now(timezone.utc)
    with staff_client(app) as c:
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


def test_a_case_outside_the_district_is_on_the_map_and_an_unknown_place_is_listed(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'hs2.db'}", hmac_secret="t", llm_provider="fake"),
                     seed=True, llm=FakeLLM({}))
    now = datetime.now(timezone.utc)
    with staff_client(app) as c:
        with Session(app.state.engine) as s:
            for i, (taluka, sensitive) in enumerate([("Andheri", False), ("Mumbai City", True), ("Nowhere", False)]):
                s.add(Grievance(id=f"NS-90001{i}", domain="district", category_id="C001", department_id="D001",
                                description="raw", description_redacted="pothole", language="en", taluka=taluka, priority="LOW",
                                status=GrievanceStatus.HUMAN_REVIEW, sensitive=sensitive, submitted_at=now, due_at=now))
            s.commit()
        body = c.get("/api/insights/hotspots").json()
    [cell] = body["cells"]
    assert cell["taluka"] == "Andheri" and abs(cell["center"][0] - 19.12) < 0.1 and abs(cell["center"][1] - 72.85) < 0.1
    at = {t["taluka"]: t for t in body["taluka_summary"]}
    assert at["Mumbai City"]["center"] and at["Mumbai City"]["sensitive_count"] == 1
    assert at["Nowhere"]["center"] is None and at["Nowhere"]["open_count"] == 1


def test_every_taluka_of_the_state_has_a_position(tmp_path):
    from app.config import Settings as S
    from app.domain.loader import load_domain

    places = load_domain("district", S().repo_root).places
    assert len(places) > 350 and all(15.5 < p.lat < 22.2 and 72.5 < p.lon < 81 for p in places)
