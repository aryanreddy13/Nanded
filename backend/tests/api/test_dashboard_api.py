from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus
from app.llm.fake import FakeLLM
from app.main import create_app
from tests.auth import auth, staff_client

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'd.db'}", hmac_secret="t", llm_provider="fake"),
                     seed=True, llm=FakeLLM({}))
    with staff_client(app) as c:
        yield c, app


def test_audit_head(ctx):
    c, _ = ctx
    empty = c.get("/api/audit-logs/head").json()
    assert empty["seq"] == 0 and len(empty["hash"]) == 64 and empty["date"]
    c.post("/api/admin/config/switch", params={"domain": "district"}, headers=auth())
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
    assert rows["D001-O1"]["department_name"] == "Public Works Department"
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


def test_queue_shows_risk_group_and_open_alerts(client):
    import json
    from datetime import datetime, timedelta, timezone

    from sqlmodel import Session

    from app.db.models import Alert, Grievance, ReviewItem

    now = datetime.now(timezone.utc)
    with Session(client.app.state.engine) as s:
        for n in (1, 2):
            s.add(Grievance(id=f"NS-00000{n}", domain="district", category_id="C001", department_id="D001", description="x",
                            description_redacted="x", language="en", taluka="Loha", priority="LOW", p_miss=0.62, sentiment="angry",
                            incident_id="INC-00001" if n == 1 else None, submitted_at=now, due_at=now + timedelta(days=5)))
        s.add(ReviewItem(kind="dup", grievance_id="NS-000002", related_id="NS-000001", reason="r", payload_json=json.dumps({})))
        s.add(Alert(kind="recurrence", grievance_id="NS-000002", message="m"))
        s.add(Alert(kind="reminder", grievance_id="NS-000002", message="m", acknowledged_by="D001-O1"))
        s.commit()
    rows = {r["grievance_id"]: r for r in client.get("/api/grievances").json()}
    assert rows["NS-000001"]["incident_id"] == "INC-00001"
    two = rows["NS-000002"]
    assert two["delay"] == {"p_miss": 0.62, "label": "recommendation"}
    assert two["possible_duplicates"] == ["NS-000001"] and two["open_alerts"] == ["recurrence"]


def test_officer_sees_how_similar_cases_were_solved(client):
    from datetime import datetime, timedelta, timezone

    from sqlmodel import Session

    from app.db.models import Grievance
    from tests.auth import ANON

    now = datetime.now(timezone.utc)
    sens = next(c for c in client.app.state.domain.categories.values() if c.sensitive)
    with Session(client.app.state.engine) as s:
        for n, cid, hidden in ((1, "C001", False), (2, sens.category_id, True)):
            s.add(Grievance(id=f"NS-00000{n}", domain="district", category_id=cid, department_id="D001", description="x",
                            description_redacted="big potholes on the road", language="en", taluka="Loha", priority="LOW",
                            sensitive=hidden, submitted_at=now, due_at=now + timedelta(days=5)))
        s.commit()
    assert client.get("/api/grievances/NS-000001/precedents", headers=ANON).status_code == 401
    rows = client.get("/api/grievances/NS-000001/precedents").json()
    assert 1 <= len(rows) <= 5 and rows[0]["similarity"] >= rows[-1]["similarity"]
    assert {"complaint", "resolution", "outcome", "resolution_days", "citizen_feedback", "label"} <= set(rows[0])
    assert client.get("/api/grievances/NS-000002/precedents").json()  # supervisors see confidential cases too
    assert client.get("/api/grievances/NS-000002/precedents", headers=auth("D001-O2")).json() == []


def test_trace_link_is_empty_without_langfuse(client):
    from datetime import datetime, timezone

    from sqlmodel import Session

    from app.db.models import Grievance

    now = datetime.now(timezone.utc)
    with Session(client.app.state.engine) as s:
        s.add(Grievance(id="NS-000001", domain="district", category_id="C001", description="x", description_redacted="x",
                        language="en", taluka="Loha", priority="LOW", submitted_at=now, due_at=now))
        s.commit()
    assert client.get("/api/grievances/NS-000001/trace").json() == {"url": None}
