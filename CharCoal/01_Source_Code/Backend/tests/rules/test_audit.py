"""Findings of the independent audit of Extension 01, each one first shown to fail."""
import asyncio
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlmodel import Session

from app.auth import make_token
from app.citizen_auth import make_citizen_token
from app.config import Settings
from app.db.models import Grievance, GrievanceStatus, OutboxMessage, PolicyAttempt, PolicyChange, ReviewItem, WorkOrder
from app.db.session import get_engine, init_db
from app.ledger import chain
from app.rules import activate as act
from tests.auth import auth
from tests.rules.helpers import DEMO, PHONE, add_case, case, files, rows, send

IST = timezone(timedelta(hours=5, minutes=30))


# deadlines ---------------------------------------------------------------------------------------------------------

def test_every_date_the_api_sends_says_its_timezone(live):
    """Without an offset a browser in India reads UTC as local time and shows deadlines 5½ hours early."""
    c, app = live
    add_case(app)
    send(c, "apply", 2, files("V2"))
    g = c.get(f"/api/grievances/{DEMO}").json()
    row = next(r for r in c.get("/api/grievances").json() if r["grievance_id"] == DEMO)
    for sent in (g["submitted_at"], g["due_at"], g["history"][0]["at"], row["submitted_at"], row["due_at"]):
        assert datetime.fromisoformat(sent).tzinfo is not None, sent
    assert datetime.fromisoformat(g["due_at"]) == datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc)


def test_a_complaint_made_after_midnight_in_india_keeps_the_indian_date_everywhere(live):
    c, app = live
    late = datetime(2026, 1, 2, 1, 0, tzinfo=IST)  # still 1 January in UTC
    add_case(app, submitted=late.astimezone(timezone.utc))
    send(c, "apply", 2, files("V2"))
    g = c.get(f"/api/grievances/{DEMO}").json()
    assert datetime.fromisoformat(g["due_at"]).astimezone(IST).date().isoformat() == "2026-01-06"
    assert "6 Jan 2026" in g["history"][-1]["note"]
    told = [m.body_redacted for m in rows(app, OutboxMessage, grievance_id=DEMO) if m.template == "assigned"]
    assert told and all("2026-01-06" in b for b in told), told


@pytest.mark.parametrize("submitted,due", [
    ("2026-01-01T00:00:00+05:30", "2026-01-05T00:00:00+05:30"), ("2026-01-01T23:59:59+05:30", "2026-01-05T23:59:59+05:30"),
    ("2026-12-29T12:00:00+05:30", "2027-01-02T12:00:00+05:30"), ("2028-02-26T12:00:00+05:30", "2028-03-01T12:00:00+05:30"),
    ("2026-01-02T12:00:00+05:30", "2026-01-06T12:00:00+05:30")])  # a Friday: the weekend counts, days are calendar days
def test_calendar_days_from_the_submission(live, submitted, due):
    c, app = live
    at = datetime.fromisoformat(submitted).astimezone(timezone.utc)
    add_case(app, submitted=at)
    send(c, "apply", 2, files("V2"))
    g = case(app)
    assert g.due_at.replace(tzinfo=timezone.utc) == datetime.fromisoformat(due) and g.submitted_at.replace(tzinfo=timezone.utc) == at


# stale rules -------------------------------------------------------------------------------------------------------

def test_a_slow_reader_never_puts_an_older_version_back(live):
    c, app = live
    store = app.state.rules
    send(c, "apply", 2, files("V2"))
    store.state.domain = store.base  # this process has not loaded V2 yet
    real, once = store._lock, []

    class Meanwhile:
        def __enter__(self):
            if not once:
                once.append(1)
                assert send(c, "apply", 3, files("V3")).status_code == 200
            return real.__enter__()

        def __exit__(self, *a):
            return real.__exit__(*a)

    store._lock = Meanwhile()
    got = store.current()  # read "V2 is in force", then V3 came into force
    assert got.policy_version == 3 and store.state.domain.policy_version == 3


def test_an_assignment_decided_under_the_old_rules_ends_under_the_new_ones(live, monkeypatch):
    """The supervisor pressed Send; between reading the rules and saving, V2 moved the category to another department."""
    from app.core import handover

    c, app = live
    add_case(app, officer=None, status=GrievanceStatus.HUMAN_REVIEW)
    real, done = handover.place, []

    def meanwhile(session, *a, **kw):
        if not done:
            done.append(1)
            with Session(app.state.engine) as s:
                act.activate(app.state.rules, s, 2, files("V2"), "SUPERVISOR")
        return real(session, *a, **kw)

    monkeypatch.setattr(handover, "place", meanwhile)
    r = c.patch(f"/api/grievances/{DEMO}/assign", json={"department_id": "D001"})
    assert r.status_code == 200, r.text
    g = case(app)
    owner = app.state.rules.current().officers[g.officer_id]
    assert (g.department_id, owner.department_id, g.policy_version) == ("D021", "D021", 2)
    assert (g.due_at - g.submitted_at).days == 4


def test_a_review_approved_under_the_old_rules_ends_under_the_new_ones(live, monkeypatch):
    from app.core import handover

    c, app = live
    add_case(app, officer=None, status=GrievanceStatus.HUMAN_REVIEW)
    with Session(app.state.engine) as s:
        s.add(ReviewItem(kind="low_confidence", grievance_id=DEMO, reason="unsure"))
        s.commit()
    item = rows(app, ReviewItem, grievance_id=DEMO)[0].id
    real, done = handover.place, []

    def meanwhile(session, *a, **kw):
        if not done:
            done.append(1)
            with Session(app.state.engine) as s:
                act.activate(app.state.rules, s, 2, files("V2"), "SUPERVISOR")
        return real(session, *a, **kw)

    monkeypatch.setattr(handover, "place", meanwhile)
    r = c.post(f"/api/review/{item}/decision", json={"decision": "approve", "department_id": "D001"})
    assert r.status_code == 200, r.text
    g = case(app)
    assert g.department_id == "D021" and app.state.rules.current().officers[g.officer_id].department_id == "D021"


def test_a_closure_rejected_after_an_update_reopens_the_case_under_the_new_rules(live):
    c, app = live
    add_case(app, status=GrievanceStatus.PROVISIONALLY_CLOSED)  # finished work: the update leaves it alone
    with Session(app.state.engine) as s:
        s.add(ReviewItem(kind="closure", grievance_id=DEMO, reason="audit"))
        s.commit()
    send(c, "apply", 2, files("V2"))
    assert case(app).department_id == "D001"
    item = next(i.id for i in rows(app, ReviewItem, grievance_id=DEMO) if i.kind == "closure")
    assert c.post(f"/api/review/{item}/decision", json={"decision": "reject", "note": "not fixed"}).status_code == 200
    g = case(app)
    assert g.status == GrievanceStatus.REOPENED and (g.department_id, g.policy_version) == ("D021", 2)


def test_settling_survives_another_process_doing_the_same(live, monkeypatch):
    """Two servers bring the same case along at once: the loser must not fail the citizen's request."""
    c, app = live
    send(c, "apply", 2, files("V2"))
    add_case(app, policy_version=1, department_id="D001")
    real, done = act.follow, []

    def raced(session, *a, **kw):
        if not done:
            done.append(1)
            raise IntegrityError("UNIQUE constraint failed: ledgerentry.seq", {}, Exception())
        return real(session, *a, **kw)

    monkeypatch.setattr(act, "follow", raced)
    with Session(app.state.engine) as s:
        act.settle(app.state.rules, s, s.get(Grievance, DEMO), 1)
    assert case(app).department_id == "D021" and len(rows(app, PolicyChange, grievance_id=DEMO)) == 1


def test_a_case_from_before_versions_existed_is_not_rewritten_without_an_update(live):
    c, app = live
    add_case(app, policy_version=None, due_at=datetime(2026, 1, 9, tzinfo=timezone.utc))
    with Session(app.state.engine) as s:
        assert act.settle(app.state.rules, s, s.get(Grievance, DEMO), 1) is False
    assert case(app).due_at.day == 9 and rows(app, PolicyChange) == []


# the app stays up --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("what,inner", [("apply", "activate"), ("preview", "preview")])
def test_the_app_answers_others_while_an_update_is_worked_on(live, monkeypatch, what, inner):
    from app.api import policy

    c, app = live
    real = getattr(policy, inner)
    monkeypatch.setattr(policy, inner, lambda *a, **kw: (time.sleep(1.5), real(*a, **kw))[1])

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=auth()) as h:
            task = asyncio.create_task(h.post(f"/api/admin/policy/{what}", data={"version": 2},
                                              files=[("files", (n, t.encode(), "text/csv")) for n, t in files("V2").items()]))
            began = time.monotonic()
            await asyncio.sleep(0.4)  # takes longer when the server's event loop is blocked
            assert (await h.get("/health")).status_code == 200
            waited = time.monotonic() - began - 0.4
            assert (await task).status_code == 200
            return waited

    assert asyncio.run(go()) < 0.5


# migration and rollback --------------------------------------------------------------------------------------------

def old_database(tmp_path):
    """A database as it was before this extension."""
    e = get_engine(Settings(database_url=f"sqlite:///{tmp_path / 'old.db'}", hmac_secret="t"))
    init_db(e)
    with e.begin() as conn:
        for t in ("policyversion", "activepolicy", "policyattempt", "policychange", "workorder"):
            conn.exec_driver_sql(f"DROP TABLE {t}")
        conn.exec_driver_sql("CREATE TABLE workorder (id INTEGER PRIMARY KEY, grievance_id VARCHAR NOT NULL, officer_id VARCHAR NOT NULL, "
                             "instructions VARCHAR NOT NULL, created_by VARCHAR NOT NULL, created_at DATETIME NOT NULL, ended_at DATETIME)")
        conn.exec_driver_sql("INSERT INTO workorder VALUES (1,'NS-1','D001','Repair','SUPERVISOR','2026-01-01 00:00:00',NULL)")
        for col in ("policy_version", "answers_json"):
            conn.exec_driver_sql(f"ALTER TABLE grievance DROP COLUMN {col}")
    return e


def test_an_upgrade_that_stopped_halfway_is_finished_at_the_next_start(tmp_path):
    from sqlalchemy import event

    e = old_database(tmp_path)

    def dies(conn, cursor, statement, *_):
        if "CREATE UNIQUE INDEX" in statement and "dedup_key" in statement:
            raise RuntimeError("power cut")

    event.listen(e, "before_cursor_execute", dies)
    with pytest.raises(RuntimeError):
        init_db(e)
    event.remove(e, "before_cursor_execute", dies)
    init_db(e)
    init_db(e)
    with Session(e) as s:
        assert s.get(WorkOrder, 1).instructions == "Repair"
        s.add(WorkOrder(grievance_id="NS-1", officer_id="a", instructions="x", created_by="b", dedup_key="same"))
        s.commit()
        s.add(WorkOrder(grievance_id="NS-1", officer_id="a", instructions="x", created_by="b", dedup_key="same"))
        with pytest.raises(IntegrityError):
            s.commit()


def test_an_index_lost_by_an_earlier_upgrade_comes_back(tmp_path):
    e = old_database(tmp_path)
    with e.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE workorder ADD COLUMN dedup_key VARCHAR")  # as an interrupted upgrade left it
    init_db(e)
    with e.connect() as conn:
        assert [r[2] for r in conn.exec_driver_sql("PRAGMA index_list(workorder)") if r[1] == "ix_workorder_dedup_key"] == [1]


@pytest.mark.parametrize("table", ["policyversion", "policyattempt", "policychange", "workorder", "ledgerentry", "outboxmessage", "statusevent"])
def test_the_database_failing_at_any_table_leaves_nothing_behind(live, table):
    """The failure comes from SQLite itself, at each table the activation writes to."""
    c, app = live
    for i in range(3):
        add_case(app, gid=f"NS-90000{i}")
    path = app.state.engine.url.database
    raw = sqlite3.connect(path)
    raw.execute(f"CREATE TRIGGER boom BEFORE INSERT ON {table} BEGIN SELECT RAISE(FAIL, 'disk I/O error'); END")
    raw.commit()
    dump = lambda: {t: raw.execute(f"SELECT * FROM {t}").fetchall() for t in  # noqa: E731
                    ("grievance", "activepolicy", "policyversion", "policychange", "policyattempt", "workorder", "statusevent", "ledgerentry", "outboxmessage", "reviewitem")}
    before = dump()
    with Session(app.state.engine) as s, pytest.raises((IntegrityError, OperationalError, act.Refused)):
        act.activate(app.state.rules, s, 2, files("V2"), "SUPERVISOR")
    assert dump() == before and app.state.rules.current().policy_version == 1
    raw.execute("DROP TRIGGER boom")
    raw.commit()
    raw.close()
    assert send(c, "apply", 2, files("V2")).json()["cases_changed"] == 3
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok


# who may do what ---------------------------------------------------------------------------------------------------

def test_nobody_but_a_supervisor_of_this_domain_gets_in(live):
    c, app = live
    good = make_token("SUPERVISOR", "district", "t")
    bad = {"nobody": "", "officer": f"Bearer {make_token('D001', 'district', 't')}", "other domain": f"Bearer {make_token('SUPERVISOR', 'college', 't')}",
           "same name, other domain": f"Bearer {make_token('SUPERVISOR', 'college', 't')}", "wrong secret": f"Bearer {make_token('SUPERVISOR', 'district', 'x')}",
           "expired": f"Bearer {make_token('SUPERVISOR', 'district', 't', now=time.time() - 40 * 86400)}", "changed": f"Bearer {good[:-3]}abc",
           "citizen": f"Bearer {make_citizen_token(PHONE, 't')[0]}", "basic": f"Basic {good}", "unknown officer": f"Bearer {make_token('D999', 'district', 't')}"}
    for who, header in bad.items():
        h = {"Authorization": header}
        want = 403 if who == "officer" else 401
        assert c.get("/api/admin/policy", headers=h).status_code == want, who
        assert c.get("/api/admin/policy/versions/1", headers=h).status_code == want, who
        for what in ("preview", "apply"):
            assert send(c, what, 2, files("V2"), headers=h).status_code == want, who
    assert rows(app, PolicyAttempt) == [] and app.state.rules.current().policy_version == 1


def test_only_the_citizen_who_filed_it_may_answer(live):
    c, app = live
    add_case(app)
    send(c, "apply", 2, files("V2"))
    url, body = f"/api/grievances/{DEMO}/answers", {"answers": {"landmark": "Bus stand"}}
    other = {"Authorization": f"Bearer {make_citizen_token('9123456789', 't')[0]}"}
    assert c.post(url, json={**body, "phone": "9123456789"}, headers={"Authorization": ""}).status_code == 403
    assert c.post(url, json=body, headers=other).status_code in (401, 403, 422)
    assert c.post(url, json=body, headers={"Authorization": ""}).status_code in (401, 403, 422)
    assert c.post(url, json={"phone": PHONE, "answers": {"landmark": "x", "sensitive": "no"}}).status_code == 422  # a field nobody asked
    assert case(app).answers_json is None
    mine = {"Authorization": f"Bearer {make_citizen_token(PHONE, 't')[0]}"}
    assert c.post(url, json=body, headers=mine).status_code == 200 and json.loads(case(app).answers_json) == {"landmark": "Bus stand"}


# the last two races ------------------------------------------------------------------------------------------------

def test_a_work_order_given_under_the_old_rules_does_not_stay_with_the_old_department(live, monkeypatch):
    from app.api import work_orders

    c, app = live
    add_case(app)
    real, done = work_orders.log_human, []

    def meanwhile(*a, **kw):
        if not done:
            done.append(1)
            a[0].rollback()  # nothing written yet: the update comes first
            with Session(app.state.engine) as s:
                act.activate(app.state.rules, s, 2, files("V2"), "SUPERVISOR")
            a[0].add(WorkOrder(grievance_id=DEMO, officer_id="D001", instructions="Fill it", created_by="SUPERVISOR"))
        return real(*a, **kw)

    monkeypatch.setattr(work_orders, "log_human", meanwhile)
    r = c.post("/api/work-orders", json={"grievance_id": DEMO, "officer_id": "D001", "instructions": "Fill it"})
    assert r.status_code == 201, r.text
    people = app.state.rules.current().officers
    still_open = [o for o in rows(app, WorkOrder, grievance_id=DEMO) if o.ended_at is None]
    assert [people[o.officer_id].department_id for o in still_open] == ["D021"]


def test_two_answers_at_the_same_moment_are_both_kept(live, monkeypatch):
    from app.api import grievances

    c, app = live
    add_case(app)
    send(c, "apply", 2, files("V2"))
    asked = json.dumps(c.get(f"/api/grievances/{DEMO}").json()["questions"])
    real, done = grievances.log_human, []

    def meanwhile(*a, **kw):
        if not done:
            done.append(1)
            raw = sqlite3.connect(app.state.engine.url.database, timeout=5)  # the same citizen's other phone
            raw.execute("UPDATE grievance SET answers_json=? WHERE id=?", (json.dumps({"other_phone": "yes"}), DEMO))
            raw.commit()
            raw.close()
        return real(*a, **kw)

    monkeypatch.setattr(grievances, "log_human", meanwhile)
    r = c.post(f"/api/grievances/{DEMO}/answers", json={"phone": PHONE, "answers": {"landmark": "बस स्टैंड"}})
    assert "landmark" in asked and r.status_code == 200, (asked, r.text)
    assert json.loads(case(app).answers_json) == {"other_phone": "yes", "landmark": "बस स्टैंड"}
