"""The supervisor moves a case to another department; the watchdog then starts afresh for that department."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import CheckpointFired, Grievance, GrievanceStatus
from app.llm.fake import FakeLLM
from app.main import create_app
from tests.auth import auth, staff_client

U = auth()
NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
TO = {"department_id": "D002", "category_id": "C003"}


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'r.db'}", hmac_secret="t", llm_provider="fake"), seed=True, llm=FakeLLM({}))
    with staff_client(app) as c, Session(app.state.engine) as s:
        s.add(Grievance(id="NS-000001", domain="district", category_id="C001", department_id="D001", officer_id="D001", description="x", description_redacted="x", language="en",
                        taluka="Loha", priority="MEDIUM", status=GrievanceStatus.IN_PROGRESS, submitted_at=NOW, due_at=NOW + timedelta(days=5)))
        s.add_all(CheckpointFired(grievance_id="NS-000001", checkpoint=k, fired_at=NOW) for k in ("remind", "workload", "escalate"))
        s.commit()
        yield c, app


def _g(app):
    with Session(app.state.engine) as s:
        return s.get(Grievance, "NS-000001"), {c.checkpoint for c in s.exec(select(CheckpointFired))}


def test_without_a_department_nothing_moves(ctx):
    c, app = ctx
    assert c.patch("/api/grievances/NS-000001/assign", json={}, headers=U).status_code == 422 and _g(app)[0].officer_id == "D001"


def test_a_department_cannot_do_it_itself(ctx):
    c, app = ctx
    r = c.patch("/api/grievances/NS-000001/assign", json={**TO, "approved_by": "SUPERVISOR"}, headers=auth("D001"))
    assert r.status_code == 403 and _g(app)[0].officer_id == "D001"


def test_the_new_department_gets_its_own_reminders_but_an_escalation_stays(ctx):
    c, app = ctx
    r = c.patch("/api/grievances/NS-000001/assign", json=TO, headers=U)
    assert r.status_code == 200, r.text
    g, fired = _g(app)
    assert g.officer_id == "D002" and g.status == GrievanceStatus.ASSIGNED and fired == {"escalate"}
    human = [e["record"] for e in c.get("/api/audit-logs").json() if e["record"]["actor"] == "HUMAN"]
    assert human[-1]["user_id"] == "SUPERVISOR" and "D002" in human[-1]["note"]
