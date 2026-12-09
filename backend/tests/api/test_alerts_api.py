"""Task 2.7: alerts list/acknowledge and bottlenecks endpoints."""
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import Settings
from app.db.models import Alert
from app.llm.fake import FakeLLM
from app.main import create_app

U = {"X-User-Id": "supervisor-1"}


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}", hmac_secret="t", llm_provider="fake"),
                     seed=True, llm=FakeLLM({}))
    with TestClient(app) as c:
        with Session(app.state.engine) as s:
            s.add(Alert(kind="escalation", grievance_id="NS-000001", tier="High", message="escalated"))
            s.add(Alert(kind="pattern", grievance_id="NS-000002", tier="Critical", message="pattern"))
            s.commit()
        yield c


def test_list_filter_and_acknowledge(ctx):
    c = ctx
    assert len(c.get("/api/alerts").json()) == 2
    esc = c.get("/api/alerts?kind=escalation").json()
    assert [a["kind"] for a in esc] == ["escalation"] and esc[0]["acknowledged_by"] is None
    assert c.post(f"/api/alerts/{esc[0]['id']}/ack").status_code == 400  # needs X-User-Id
    r = c.post(f"/api/alerts/{esc[0]['id']}/ack", headers=U)
    assert r.status_code == 200 and r.json()["acknowledged_by"] == "supervisor-1"
    assert [a["kind"] for a in c.get("/api/alerts?open=true").json()] == ["pattern"]
    assert c.post(f"/api/alerts/{esc[0]['id']}/ack", headers=U).status_code == 409
    human = [e["record"] for e in c.get("/api/audit-logs").json() if e["record"]["actor"] == "HUMAN"]
    assert human[-1]["decision"] == "ALERT_ACK"


def test_bottlenecks_endpoint(ctx):
    rows = ctx.get("/api/insights/bottlenecks?window_days=3650").json()
    assert rows and {"department_id", "taluka", "arrivals_per_day", "resolved_per_day", "load", "label"} <= set(rows[0])
