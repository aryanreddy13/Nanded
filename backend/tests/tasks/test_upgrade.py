"""Databases from before department tasks, and cases that never get any."""
import sqlite3

from sqlmodel import Session, select

from app.db.session import get_engine, init_db
from app.config import Settings
from app.db.models import DepartmentTask, Grievance
from app.main import create_app
from app.llm.fake import FakeLLM
from tests.auth import staff_client
from tests.rules.helpers import add_case, case
from tests.tasks.helpers import GID, burst, ok, plan

NEW_TABLES = ("departmenttask", "taskdependency", "tasktransfer", "taskevent", "taskrequest")


def test_an_older_database_gets_the_tables_and_keeps_every_record(tmp_path):
    path = tmp_path / "old.db"
    settings = Settings(database_url=f"sqlite:///{path}", hmac_secret="t", llm_provider="fake")
    app = create_app(settings, seed=True, llm=FakeLLM({}))
    with staff_client(app):
        burst(app)
    with sqlite3.connect(path) as db:
        for t in NEW_TABLES:
            db.execute(f"DROP TABLE {t}")
        old = {t: db.execute(f'SELECT * FROM "{t}"').fetchall() for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'")}
    app = create_app(settings, seed=False, llm=FakeLLM({}))
    with staff_client(app) as c:
        with sqlite3.connect(path) as db:
            for t, was in old.items():
                assert db.execute(f'SELECT * FROM "{t}"').fetchall() == was, t
        assert len(ok(plan(c))["tasks"]) == 3
    init_db(get_engine(settings))  # again: nothing to do
    with Session(get_engine(settings)) as s:
        assert len(s.exec(select(DepartmentTask)).all()) == 3 and s.get(Grievance, GID)


def test_a_case_without_tasks_closes_exactly_as_before(live):
    from tests.auth import auth
    c, app = live
    add_case(app)
    r = c.post("/api/grievances/NND-2026-000123/closure-report", headers=auth("D001-O2"),
               data={"officer_id": "D001-O2", "action_text": "Pothole filled and the surface levelled"})
    assert r.status_code == 200 and case(app).status in ("IN_PROGRESS", "PROVISIONALLY_CLOSED")
    b = c.get("/api/grievances/NND-2026-000123/tasks").json()
    assert b["tasks"] == [] and b["ready_to_close"]
