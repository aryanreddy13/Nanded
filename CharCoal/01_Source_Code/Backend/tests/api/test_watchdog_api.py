"""Task 2.5: watchdog tick endpoint and background scheduler."""
import time
from datetime import timedelta

from sqlmodel import Session, select

from app.config import Settings
from app.db.models import Alert, Grievance, GrievanceStatus
from app.llm.fake import FakeLLM
from app.main import create_app
from tests.auth import ANON, auth, staff_client

U = auth()


def _app(tmp_path, **kw):
    s = Settings(database_url=f"sqlite:///{tmp_path / 'w.db'}", hmac_secret="t", llm_provider="fake", **kw)
    return create_app(s, seed=True, llm=FakeLLM({}))


def _assigned(app):
    cat = next(c for c in app.state.domain.categories.values() if not c.sensitive and c.sla_days == 5)
    officer = next(o for o in app.state.domain.officers.values()
                   if o.department_id == cat.responsible_department_id and o.level == 1 and "Loha" in o.jurisdiction_talukas)
    now = app.state.clock.now()
    with Session(app.state.engine) as s:
        s.add(Grievance(id="NS-000001", domain="district", category_id=cat.category_id,
                        department_id=cat.responsible_department_id, officer_id=officer.officer_id, description="x",
                        description_redacted="x", language="en", taluka="Loha", priority="CRITICAL",
                        status=GrievanceStatus.ASSIGNED, submitted_at=now, due_at=now + timedelta(days=5)))
        s.commit()


def test_tick_requires_user(tmp_path):
    with staff_client(_app(tmp_path)) as c:
        assert c.post("/api/admin/watchdog/tick", headers=ANON).status_code == 401
        r = c.post("/api/admin/watchdog/tick", headers=U)
        assert r.status_code == 200 and r.json()["reminders"] == 0
        human = [e["record"] for e in c.get("/api/audit-logs").json() if e["record"]["actor"] == "HUMAN"]
        assert human[-1]["decision"] == "WATCHDOG_TICK"


def test_time_travel_only_in_demo_mode(tmp_path):
    with staff_client(_app(tmp_path)) as c:
        assert c.post("/api/admin/watchdog/tick", json={"advance_hours": 72}, headers=U).status_code == 403


def test_demo_advance_fires_reminder(tmp_path):
    app = _app(tmp_path, demo_mode=True)
    with staff_client(app) as c:
        _assigned(app)
        r = c.post("/api/admin/watchdog/tick", json={"advance_hours": 24 * 2.6}, headers=U)
        assert r.status_code == 200 and r.json()["reminders"] == 1, r.text
        assert r.json()["clock"] > r.json()["clock_before"]


def test_background_watchdog_runs_when_enabled(tmp_path):
    app = _app(tmp_path, watchdog_enabled=True, watchdog_interval_s=0.2, demo_mode=True)
    with staff_client(app) as c:
        _assigned(app)
        app.state.clock.advance(timedelta(days=4.8))
        deadline = time.time() + 10
        while time.time() < deadline:
            with Session(app.state.engine) as s:
                if s.exec(select(Alert).where(Alert.kind == "escalation")).first():
                    break
            time.sleep(0.2)
        else:
            raise AssertionError("background watchdog never ticked")
