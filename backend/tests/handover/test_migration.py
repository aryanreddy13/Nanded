"""A database from when single officers had logins becomes one of departments; its history and audit log stay as they were."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import (CaseStanding, ClosureReport, DepartmentTask, Grievance, LedgerEntry, ReviewItem, SeedOfficer, StatusEvent, VerificationCycle, WorkOrder)
from app.db.session import get_engine, init_db
from app.db.to_departments import migrate
from app.domain.loader import load_domain
from app.ledger.chain import append, verify
from app.ledger.records import HumanRecord
from tests.rules.helpers import ROOT

NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)


@pytest.fixture
def old(tmp_path):
    engine = get_engine(Settings(database_url=f"sqlite:///{(tmp_path / 'old.db').as_posix()}", hmac_secret="t"))
    init_db(engine)
    with Session(engine) as s:
        def g(n, dep, officer, status, **more):
            s.add(Grievance(**{**dict(id=f"NS-00000{n}", domain="district", category_id="C001", department_id=dep, officer_id=officer, status=status, description="x", description_redacted="x",
                                      language="en", taluka="Loha", locality="Loha", priority="HIGH", submitted_at=NOW, due_at=NOW + timedelta(days=5)), **more}))
        g(1, "D001", "D001-O2", "ASSIGNED")
        g(2, "D004", "D004-S1", "IN_PROGRESS", escalation_level=3)
        g(3, None, None, "HUMAN_REVIEW", category_id=None)
        s.add_all([
            StatusEvent(grievance_id="NS-000001", from_status=None, to_status="ASSIGNED", actor="AI_SYSTEM", note="assigned to D001-O2", at=NOW),
            WorkOrder(grievance_id="NS-000001", officer_id="D001-O3", created_by="D001-O1", instructions="Fill it"),
            ClosureReport(grievance_id="NS-000002", officer_id="D004-O1", action_text="cleaned"),
            CaseStanding(grievance_id="NS-000002", level=3, owner_id="D004-S1"),
            VerificationCycle(grievance_id="NS-000002", number=1, officer_id="D004-O1", state="SUPERSEDED", opened_at=NOW),
            DepartmentTask(id="NS-000001-T1", grievance_id="NS-000001", number=1, category_id="C001", department_id="D001", officer_id="D001-O2", description="fill", status="ESCALATED",
                           escalated_to="D001-S1", created_by="D001-O1", created_at=NOW, due_at=NOW),
            ReviewItem(kind="reassign", grievance_id="NS-000001", reason="overloaded", payload_json=json.dumps({"eligible_officers": ["D001-O3"]})),
            ReviewItem(kind="low_confidence", grievance_id="NS-000003", reason="uncategorised"),
            ReviewItem(kind="closure", grievance_id="NS-000002", reason="check", payload_json=json.dumps({"officer_id": "D004-O1"})),
            ReviewItem(kind="supervisor", grievance_id="NS-000001", reason="done before", state="approved", decided_by="D001-O1"),
            SeedOfficer(officer_id="D001-O2", department_id="D001", level=1, max_load=10)])
        s.commit()
        append(s, HumanRecord(actor="HUMAN", user_id="D001-O1", timestamp=NOW, tool="assign", record_id="NS-000001", decision="ASSIGN", note="to D001-O2"))
        s.commit()
    yield engine
    engine.dispose()


def test_everything_open_names_the_department_and_history_stays(old, tmp_path):
    domain = load_domain("district", ROOT)
    with Session(old) as s:
        before = [(e.hash, e.record_json) for e in s.exec(select(LedgerEntry))]
    assert migrate(old, domain, NOW)["cases"] == 2
    with Session(old) as s:
        a, b, c = (s.get(Grievance, f"NS-00000{n}") for n in (1, 2, 3))
        assert (a.officer_id, a.accepted_at, a.status) == ("D001", None, "ASSIGNED") and a.assigned_at is not None
        assert (b.officer_id, b.escalation_level) == ("D004", 2) and b.accepted_at is not None and c.officer_id is None
        assert s.exec(select(WorkOrder)).one().officer_id == "D001" and s.get(CaseStanding, "NS-000002").owner_id == "SUPERVISOR" and s.get(CaseStanding, "NS-000002").level == 2
        t = s.get(DepartmentTask, "NS-000001-T1")
        assert (t.officer_id, t.escalated_to) == ("D001", "SUPERVISOR")
        assert [(i.kind, i.state) for i in s.exec(select(ReviewItem).order_by(ReviewItem.id))] == [
            ("reassign", "superseded"), ("unidentified", "open"), ("closure", "open"), ("supervisor", "approved")]
        assert s.exec(select(ReviewItem).where(ReviewItem.kind == "supervisor")).one().decided_by == "D001-O1"
        # history is history
        assert s.exec(select(StatusEvent)).one().note == "assigned to D001-O2" and s.exec(select(ClosureReport)).one().officer_id == "D004-O1"
        assert [(e.hash, e.record_json) for e in s.exec(select(LedgerEntry))] == before and verify(s).ok
        assert s.exec(select(SeedOfficer)).all() == []
    assert migrate(old, domain, NOW) == {}  # the next start finds nothing to do
    copy = sqlite3.connect(tmp_path / "old.before-departments.db")
    assert copy.execute("select officer_id from grievance where id='NS-000001'").fetchone() == ("D001-O2",)
    copy.close()


def test_two_servers_starting_together_do_it_once(old):
    import threading
    domain, got = load_domain("district", ROOT), []
    ts = [threading.Thread(target=lambda: got.append(migrate(old, domain, NOW))) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(got) == 2
    with Session(old) as s:
        assert s.get(Grievance, "NS-000001").officer_id == "D001" and verify(s).ok
