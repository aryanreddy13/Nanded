"""A reopened grievance keeps its original deadline and age; the work to be done again has a deadline of its own."""
import json
import shutil
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.core import rework
from app.domain.loader import DomainConfigError, load_domain
from app.db.models import (Alert, CheckpointFired, Grievance, GrievanceStatus, LedgerEntry, OutboxMessage, PolicyChange, ReviewItem,
                           ReworkDeadline, StatusEvent, WorkOrder)
from app.jobs.watchdog import run_tick
from app.ledger import chain
from app.notify.channels import Notifier
from app.rules import activate as act
from app.rules.bundle import BadUpdate, read
from tests.rules.helpers import DEMO, PHONE, ROOT, add_case, case, files, rows, send

S = GrievanceStatus
IST = timezone(timedelta(hours=5, minutes=30))
JAN = lambda d, h=15, m=0: datetime(2026, 1, d, h, m, tzinfo=IST).astimezone(timezone.utc)  # noqa: E731
START = datetime(2026, 1, 1, 9, 30, tzinfo=timezone.utc)  # 15:00 in India, as the helper's JAN1


class Clock:
    def __init__(self, at):
        self.at = at

    def now(self):
        return self.at


def utc(t):
    t = datetime.fromisoformat(t) if isinstance(t, str) else t
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def resolved(app, at, gid=DEMO):
    """The officer's resolution was accepted for now and waits for the citizen."""
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        s.add(StatusEvent(grievance_id=gid, from_status=g.status, to_status=S.PROVISIONALLY_CLOSED, actor="HUMAN", note="fixed", at=at))
        g.status = S.PROVISIONALLY_CLOSED
        s.add(g)
        s.commit()


def reject(c, app, at, gid=DEMO):
    app.state.clock = Clock(at)
    return c.post(f"/api/grievances/{gid}/dispute", json={"phone": PHONE, "reason": "the pothole is still there"})


def shown(c, gid=DEMO):
    return c.get(f"/api/grievances/{gid}").json()


def reopened_note(c, gid=DEMO):
    """The newest reopening in the history; the case being handed up is an entry of its own after it."""
    return [e["note"] for e in shown(c, gid)["history"] if e["to"] == "REOPENED" != e["from"]][-1]


def with_rework(days: dict, version="V2") -> dict:
    """The update with the optional column rework_sla_days."""
    f = files(version)
    lines = f["grievance_category_master.csv"].rstrip("\n").split("\n")
    out = [lines[0] + ",rework_sla_days"] + [f"{line},{days.get(line.split(',')[0], '')}" for line in lines[1:]]
    return {**f, "grievance_category_master.csv": "\n".join(out) + "\n"}


def domain_copy(folder):
    """The district's own configuration and CSV files, to be changed by a test."""
    for part in ("config/district", "data/district"):
        shutil.copytree(ROOT / part, folder / part)
    return folder


def test_the_example_reopened_after_the_original_deadline(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    r = reject(c, app, JAN(7))
    assert r.status_code == 200 and r.json()["grievance_id"] == DEMO, r.text
    g = case(app)
    assert g.status == S.REOPENED and utc(g.submitted_at) == START and utc(g.due_at) == JAN(6)  # nothing of the original moved
    [d] = rows(app, ReworkDeadline)
    assert (d.round, d.sla_days, utc(d.opened_at), utc(d.due_at)) == (1, 3, JAN(7), JAN(10))
    seen = shown(c)["deadlines"]
    assert utc(seen["original"]["from"]) == START and utc(seen["original"]["due_at"]) == JAN(6) and seen["original"]["status"] == "missed"
    assert [(x["round"], utc(x["due_at"]), x["status"]) for x in seen["rework"]] == [(1, JAN(10), "running")]
    assert len(rows(app, Grievance)) == 1
    note = reopened_note(c)
    assert "10 Jan 2026" in note and "6 Jan 2026" in note


def test_reopened_before_the_original_deadline(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(3))
    reject(c, app, JAN(4))
    assert utc(case(app).due_at) == JAN(6)
    now = shown(c)["deadlines"]
    assert now["original"]["status"] == "running" and now["rework"][0]["status"] == "running" and utc(now["rework"][0]["due_at"]) == JAN(7)
    app.state.clock = Clock(JAN(6, 15, 1))
    later = shown(c)["deadlines"]
    assert later["original"]["status"] == "missed" and later["rework"][0]["status"] == "running"


def test_rework_done_in_time_never_makes_a_late_case_look_on_time(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    reject(c, app, JAN(7))
    resolved(app, JAN(9))
    app.state.clock = Clock(JAN(20))
    waiting = shown(c)["deadlines"]
    assert waiting["original"]["status"] == "missed" and waiting["rework"][0]["status"] == "awaiting"
    assert c.post(f"/api/grievances/{DEMO}/confirm", json={"phone": PHONE}).status_code == 200
    closed = shown(c)["deadlines"]
    assert closed["original"]["status"] == "missed" and closed["rework"][0]["status"] == "met"
    row = next(r for r in c.get("/api/grievances").json() if r["grievance_id"] == DEMO)
    assert utc(row["due_at"]) == JAN(6) and utc(row["rework"]["due_at"]) == JAN(10)
    from app.notify.case_report import build
    with Session(app.state.engine) as s:
        lines = dict(build(s, app.state.domain, s.get(Grievance, DEMO))[1])["Time"]
    assert any(x.startswith("Original deadline: missed") for x in lines) and any("Rework 1" in x and "met" in x for x in lines), lines


def test_reopened_several_times_every_round_stays(live):
    c, app = live
    add_case(app)
    for done, back in ((3, 4), (6, 6), (12, 13)):
        resolved(app, JAN(done))
        assert reject(c, app, JAN(back)).status_code == 200
    assert [(d.round, utc(d.opened_at), utc(d.due_at)) for d in rows(app, ReworkDeadline)] == [(1, JAN(4), JAN(7)), (2, JAN(6), JAN(9)), (3, JAN(13), JAN(16))]
    assert utc(case(app).due_at) == JAN(6) and utc(case(app).submitted_at) == START
    d = shown(c)["deadlines"]
    assert d["original"]["status"] == "missed" and [x["status"] for x in d["rework"]] == ["rejected", "missed", "running"]
    assert sum(e.to_status == S.REOPENED != e.from_status for e in rows(app, StatusEvent)) == 3


def test_a_closure_rejected_by_a_supervisor_does_the_same(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    with Session(app.state.engine) as s:
        s.add(ReviewItem(kind="closure", grievance_id=DEMO, reason="audit"))
        s.commit()
    app.state.clock = Clock(JAN(7))
    url = f"/api/review/{rows(app, ReviewItem, grievance_id=DEMO)[0].id}/decision"
    r = c.post(url, json={"decision": "reject", "note": "not fixed"})
    assert r.status_code == 200 and r.json()["state"] == "rejected" and r.json()["grievance_status"] == "REOPENED"
    assert c.post(url, json={"decision": "reject", "note": "not fixed"}).status_code == 409
    assert reject(c, app, JAN(7)).status_code == 409  # the citizen says so too
    [d] = rows(app, ReworkDeadline)
    assert (d.opened_by, utc(d.due_at)) == ("SUPERVISOR", JAN(10)) and utc(case(app).due_at) == JAN(6)


def test_the_same_rejection_again_changes_nothing(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    assert reject(c, app, JAN(7)).status_code == 200
    def recorded():  # the background sender adds delivery records of its own, so only the rejection itself is counted
        return len(rows(app, StatusEvent)), len(rows(app, OutboxMessage)), sum("DISPUTE_REOPEN" in e.record_json for e in rows(app, LedgerEntry))

    before = recorded()
    assert before[2] == 1
    for d in (7, 8, 9):
        assert reject(c, app, JAN(d)).status_code == 409
    assert len(rows(app, ReworkDeadline)) == 1 and case(app).priority == "HIGH"  # raised once
    assert recorded() == before


def test_many_rejections_at_the_same_moment_open_one_round(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    app.state.clock = Clock(JAN(7))
    gate, out = threading.Barrier(6), []

    def go():
        gate.wait()
        out.append(c.post(f"/api/grievances/{DEMO}/dispute", json={"phone": PHONE, "reason": "not fixed"}).status_code)

    ts = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert sorted(out) == [200] + [409] * 5
    assert len(rows(app, ReworkDeadline)) == 1 and case(app).priority == "HIGH"
    assert sum(e.to_status == S.REOPENED != e.from_status for e in rows(app, StatusEvent)) == 1
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok


def test_the_database_itself_refuses_a_second_deadline_for_a_round(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    reject(c, app, JAN(7))
    with Session(app.state.engine) as s, pytest.raises(IntegrityError):
        s.add(ReworkDeadline(grievance_id=DEMO, round=1, opened_at=JAN(8), due_at=JAN(11), sla_days=3, opened_by="x"))
        s.commit()


@pytest.mark.parametrize("table", ["reworkdeadline", "statusevent", "outboxmessage", "ledgerentry"])
def test_reopening_is_all_or_nothing(live, table):
    import sqlite3

    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    raw = sqlite3.connect(app.state.engine.url.database)
    dump = lambda: {t: raw.execute(f"SELECT * FROM {t}").fetchall() for t in ("grievance", "reworkdeadline", "statusevent", "outboxmessage", "ledgerentry", "reviewitem")}  # noqa: E731
    before = dump()
    # The second row into the table fails, so that work saved bit by bit would show.
    n = raw.execute(f"SELECT count(*) FROM {table}").fetchone()[0] + (0 if table in ("reworkdeadline", "statusevent") else 1)
    raw.execute(f"CREATE TRIGGER boom BEFORE INSERT ON {table} WHEN (SELECT count(*) FROM {table}) >= {n} BEGIN SELECT RAISE(FAIL, 'disk I/O error'); END")
    raw.commit()
    with pytest.raises(Exception, match="disk I/O"):
        reject(c, app, JAN(7))
    assert dump() == before
    raw.execute("DROP TRIGGER boom")
    raw.commit()
    raw.close()
    assert reject(c, app, JAN(7)).status_code == 200 and len(rows(app, ReworkDeadline)) == 1


# policy ------------------------------------------------------------------------------------------------------------

def test_a_policy_update_moves_neither_deadline_of_a_reopened_case(live):
    c, app = live
    add_case(app)
    add_case(app, gid="NS-900001")  # open and never reopened: follows the update as before
    resolved(app, JAN(4))
    reject(c, app, JAN(7))
    for v in (2, 3, 4):
        assert send(c, "apply", v, files(f"V{v}")).status_code == 200
    g, [d] = case(app), rows(app, ReworkDeadline)
    assert (g.department_id, g.policy_version) == ("D021", 4)  # the rest of the update applies
    assert utc(g.due_at) == JAN(6) and utc(d.due_at) == JAN(10)
    assert all(p.old_due_at == p.new_due_at for p in rows(app, PolicyChange, grievance_id=DEMO))
    assert utc(case(app, "NS-900001").due_at) == JAN(4)
    new = [o for o in rows(app, WorkOrder, grievance_id=DEMO) if o.ended_at is None]
    assert len(new) == 1 and "10 Jan 2026" in new[0].instructions and "6 Jan 2026" in new[0].instructions


def test_a_longer_deadline_in_a_later_policy_does_not_excuse_a_missed_one(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    f = files("V2")
    name = "grievance_category_master.csv"
    rows_ = [ln.split(",") for ln in f[name].rstrip("\n").split("\n")]
    at = rows_[0].index("sla_days")
    next(r for r in rows_ if r[0] == "C001")[at] = "60"
    assert send(c, "apply", 2, {**f, name: "\n".join(map(",".join, rows_)) + "\n"}).status_code == 200  # while it waited for the citizen
    reject(c, app, JAN(7))
    assert utc(case(app).due_at) == JAN(6) and shown(c)["deadlines"]["original"]["status"] == "missed"


def test_the_policy_sets_the_days_for_rework(live):
    c, app = live
    seen = send(c, "preview", 2, with_rework({"C001": 2})).json()
    assert next(x for x in seen["differences"]["categories"] if x["category_id"] == "C001")["rework_sla_days"] == [3, 2]
    assert send(c, "apply", 2, with_rework({"C001": 2})).status_code == 200
    add_case(app)
    resolved(app, JAN(4))
    reject(c, app, JAN(7))
    [d] = rows(app, ReworkDeadline)
    assert (d.sla_days, d.policy_version, utc(d.due_at)) == (2, 2, JAN(9))
    assert send(c, "apply", 3, with_rework({"C001": 9}, "V3")).status_code == 200
    assert utc(rows(app, ReworkDeadline)[0].due_at) == JAN(9)  # a promise already given stays
    resolved(app, JAN(8))
    reject(c, app, JAN(10))
    assert utc(rows(app, ReworkDeadline)[1].due_at) == JAN(19)  # the next round follows the new rule


def test_the_default_is_never_longer_than_the_categorys_own_deadline(live):
    d = live[1].state.domain
    for cat in d.categories.values():
        assert rework.days_for(d, cat) == min(d.rework_sla_days, cat.sla_days)


@pytest.mark.parametrize("bad", ["0", "-1", "two", "1.5", "366"])
def test_a_wrong_number_of_rework_days_is_refused(bad):
    with pytest.raises(BadUpdate) as e:
        read(with_rework({"C001": bad}))
    assert [(i.column, i.row) for i in e.value.issues] == [("rework_sla_days", 2)]


# time --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("back,due,day", [
    ("2026-01-07T00:00:00+05:30", "2026-01-10T00:00:00+05:30", "10 Jan 2026"),
    ("2026-01-07T00:30:00+05:30", "2026-01-10T00:30:00+05:30", "10 Jan 2026"),  # still the 6th in UTC
    ("2026-01-06T23:59:59+05:30", "2026-01-09T23:59:59+05:30", "9 Jan 2026"),
    ("2026-12-30T01:00:00+05:30", "2027-01-02T01:00:00+05:30", "2 Jan 2027"),
    ("2028-02-27T04:00:00+05:30", "2028-03-01T04:00:00+05:30", "1 Mar 2028")])
def test_rework_days_are_indian_calendar_days(live, back, due, day):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    reject(c, app, datetime.fromisoformat(back).astimezone(timezone.utc))
    [d] = rows(app, ReworkDeadline)
    assert utc(d.due_at) == datetime.fromisoformat(due) and day in reopened_note(c)
    sent = datetime.fromisoformat(shown(c)["deadlines"]["rework"][0]["due_at"])
    assert sent.tzinfo is not None and sent == datetime.fromisoformat(due)
    iso = datetime.fromisoformat(due).date().isoformat()
    assert any(iso in m.body_redacted for m in rows(app, OutboxMessage, grievance_id=DEMO) if m.template == "reopened")


@pytest.mark.parametrize("after,status", [(0, "running"), (1, "missed")])
def test_the_last_second_still_counts(live, after, status):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    reject(c, app, JAN(7))
    app.state.clock = Clock(JAN(10) + timedelta(seconds=after))
    assert shown(c)["deadlines"]["rework"][0]["status"] == status


# reminders and escalation ------------------------------------------------------------------------------------------

def tick(app, at):
    with Session(app.state.engine) as s:
        return run_tick(s, app.state.domain, Clock(at), Notifier.mock(s))


def test_reopening_keeps_what_was_escalated_and_the_new_round_has_its_own(live):
    c, app = live
    add_case(app)
    assert tick(app, JAN(6)).escalations == 1  # the original deadline
    fired = {(f.checkpoint, f.fired_at) for f in rows(app, CheckpointFired)}
    resolved(app, JAN(6, 16))
    reject(c, app, JAN(7))
    assert {(f.checkpoint, f.fired_at) for f in rows(app, CheckpointFired)} >= fired  # nothing forgotten
    assert tick(app, JAN(7, 16)).escalations == 0
    assert tick(app, JAN(10)).escalations == 1 and tick(app, JAN(11)).escalations == 0
    told = [a.message for a in rows(app, Alert, grievance_id=DEMO) if a.kind == "escalation"]
    assert len(told) == 2 and "2026-01-10" in told[1] and "2026-01-06" in told[1]


def test_reopening_does_not_silence_the_original_deadline(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    reject(c, app, JAN(5))  # rework until 8 January; the original deadline is the 6th
    assert tick(app, JAN(5, 16)).escalations == 0
    assert tick(app, JAN(6)).escalations == 1
    assert tick(app, JAN(8)).escalations == 1 and tick(app, JAN(9)).escalations == 0


def test_the_age_counts_from_the_first_day(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    reject(c, app, JAN(7))
    from app.core.fcaw.signals import SignalCache
    with Session(app.state.engine) as s:
        cache = SignalCache.__new__(SignalCache)
        cache.now = JAN(8)
        assert cache._days_open(s.get(Grievance, DEMO)) == 7


# from before -------------------------------------------------------------------------------------------------------

def old_reopened(app, gid, **more):
    """As the app used to save it: the original deadline overwritten by a new full period."""
    add_case(app, gid=gid, status=S.REOPENED, policy_version=None, due_at=JAN(12), sla_started_at=JAN(7), **more)
    with Session(app.state.engine) as s:
        s.add(StatusEvent(grievance_id=gid, from_status="PROVISIONALLY_CLOSED", to_status=S.REOPENED, actor="CITIZEN", note="dispute", at=JAN(7)))
        s.add(CheckpointFired(grievance_id=gid, checkpoint="escalate", fired_at=JAN(11)))
        s.commit()


def test_a_case_reopened_before_this_change_gets_its_original_deadline_back(live):
    c, app = live
    old_reopened(app, DEMO)
    add_case(app, gid="NS-900001", policy_version=None)  # never reopened: not touched
    assert rework.restore(app.state.engine) == 1 and rework.restore(app.state.engine) == 0
    g, [d] = case(app), rows(app, ReworkDeadline)
    assert utc(g.due_at) == JAN(6) and utc(g.submitted_at) == START and g.sla_started_at is None
    assert (d.round, d.sla_days, utc(d.opened_at), utc(d.due_at)) == (1, 5, JAN(7), JAN(12))  # the date that was promised
    assert "restored" in rows(app, StatusEvent, grievance_id=DEMO)[-1].note
    assert utc(case(app, "NS-900001").due_at) == JAN(6)
    app.state.clock = Clock(JAN(8))
    assert shown(c)["deadlines"]["original"]["status"] == "missed"
    tick(app, JAN(12))
    assert not rows(app, Alert, grievance_id=DEMO, kind="escalation")[1:]  # that round was escalated already; the original deadline once
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok
        assert any(json.loads(e.record_json)["decision"] == "ORIGINAL_DEADLINE_RESTORED" for e in s.exec(select(LedgerEntry)))


def test_a_case_from_before_policies_can_be_reopened(live):
    c, app = live
    add_case(app, policy_version=None)
    resolved(app, JAN(4))
    assert reject(c, app, JAN(7)).status_code == 200
    assert utc(case(app).due_at) == JAN(6) and utc(rows(app, ReworkDeadline)[0].due_at) == JAN(10)


def test_a_restart_brings_old_cases_over_and_adds_the_table(live):
    from app.main import create_app
    from tests.auth import staff_client

    c, app = live
    old_reopened(app, DEMO)
    with app.state.engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE reworkdeadline")  # a database from before
    with staff_client(create_app(app.state.settings, seed=False, llm=app.state.llm)) as again:
        d = shown(again)["deadlines"]
        assert utc(d["original"]["due_at"]) == JAN(6) and utc(d["rework"][0]["due_at"]) == JAN(12)


def test_a_case_never_reopened_shows_one_deadline(live):
    c, app = live
    add_case(app)
    app.state.clock = Clock(JAN(2))
    assert shown(c)["deadlines"] == {"original": {"from": shown(c)["submitted_at"], "due_at": shown(c)["due_at"], "status": "running"}, "rework": []}
    assert next(r for r in c.get("/api/grievances").json() if r["grievance_id"] == DEMO)["rework"] is None
    assert act.catch_up(app.state.rules) == 0

def test_the_assistant_names_both_deadlines(live):
    c, app = live
    add_case(app, gid="NS-900001")
    resolved(app, JAN(4), "NS-900001")
    reject(c, app, JAN(7), "NS-900001")
    r = c.post("/api/sevak/chat", json={"message": "status of NS-900001", "session_id": "s", "language": "en"}).json()
    assert r["status_card"]["due_at"][:10] == "2026-01-06" and r["status_card"]["rework_due_at"][:10] == "2026-01-10", r
    assert "2026-01-06" in r["reply"] and "2026-01-10" in r["reply"]


def test_reassigning_the_rework_keeps_both_deadlines_and_the_original_markers(live):
    c, app = live
    add_case(app)
    tick(app, JAN(6))
    resolved(app, JAN(6, 16))
    reject(c, app, JAN(7))
    tick(app, JAN(9))
    kinds = {f.checkpoint for f in rows(app, CheckpointFired)}
    assert {"remind", "escalate", "rework1:remind"} <= kinds, kinds
    from app.jobs.watchdog import reset_for_new_department
    with Session(app.state.engine) as s:
        reset_for_new_department(s, s.get(Grievance, DEMO))
        s.commit()
    left = {f.checkpoint for f in rows(app, CheckpointFired)}
    assert "rework1:remind" not in left and {"remind", "escalate"} <= left
    assert utc(case(app).due_at) == JAN(6) and utc(case(app).rework_due_at) == JAN(10)


# audit: days of the rework ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("default,override,category,days", [
    (3, None, 5, 3), (3, None, 3, 3), (3, None, 2, 2), (3, None, 1, 1),  # the default, never more than the category's own deadline
    (3, 1, 5, 1), (3, 4, 5, 4), (3, 7, 5, 7),  # a number in the policy counts as written
    (10, None, 5, 5), (1, None, 5, 1)])
def test_where_the_rework_days_come_from(live, default, override, category, days):
    d = live[1].state.domain.model_copy(update={"rework_sla_days": default})
    cat = d.categories["C001"].model_copy(update={"rework_sla_days": override, "sla_days": category})
    assert rework.days_for(d, cat) == days


def test_the_default_follows_a_shorter_local_deadline(live):
    c, app = live
    assert send(c, "apply", 2, files("V2")).status_code == 200
    d = app.state.domain
    short = [(k, r) for k, r in d.local_rules.items() if r.sla_days < 3]
    for (cid, taluka), r in short:
        assert rework.days_for(d, d.rule(cid, taluka)) == r.sla_days


@pytest.mark.parametrize("line,ok", [("", True), ("rework_sla_days: 1", True), ("rework_sla_days: 365", True), ("rework_sla_days: 0", False), ("rework_sla_days: -3", False),
                                     ("rework_sla_days: three", False), ("rework_sla_days: 2.5", False), ("rework_sla_days:", False), ("rework_sla_days: 366", False)])
def test_the_default_in_the_domain_file_is_checked_at_startup(tmp_path, line, ok):
    root = domain_copy(tmp_path)
    f = root / "config/district/domain.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("rework_sla_days: 3\n", line + "\n"), encoding="utf-8")
    if ok:
        assert load_domain("district", root).rework_sla_days == int(line.split(": ")[1] if line else 3)
    else:
        with pytest.raises(DomainConfigError):
            load_domain("district", root)


@pytest.mark.parametrize("cell,days", [("", None), ("2", 2), ("0", "refused"), ("-1", "refused"), ("two", "refused"), ("366", "refused")])
def test_the_shipped_category_file_may_name_the_days_too(tmp_path, cell, days):
    root = domain_copy(tmp_path)
    f = root / "data/district/grievance_category_master.csv"
    head, *lines = f.read_text(encoding="utf-8-sig").rstrip("\n").split("\n")
    f.write_text("\n".join([head + ",rework_sla_days"] + [f"{x},{cell if x.startswith('C001,') else ''}" for x in lines]) + "\n", encoding="utf-8")
    if days == "refused":
        with pytest.raises(DomainConfigError, match="rework_sla_days"):
            load_domain("district", root)
    else:
        d = load_domain("district", root)
        assert d.categories["C001"].rework_sla_days == days and d.categories["C002"].rework_sla_days is None


def test_an_empty_cell_in_an_update_means_the_default():
    b = read(with_rework({"C001": 2}))
    assert b.categories["C001"].rework_sla_days == 2 and b.categories["C002"].rework_sla_days is None


def test_no_later_policy_and_no_restart_moves_a_rework_deadline(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    reject(c, app, JAN(7))
    first = [r.model_dump() for r in rows(app, ReworkDeadline)]
    for v, days in ((2, 1), (3, 30), (4, 2)):
        assert send(c, "apply", v, with_rework({"C001": days}, f"V{v}")).status_code == 200
        act.catch_up(app.state.rules)
        rework.restore(app.state.engine)
        assert [r.model_dump() for r in rows(app, ReworkDeadline)] == first and utc(case(app).rework_due_at) == JAN(10) and utc(case(app).due_at) == JAN(6)


# audit: escalation --------------------------------------------------------------------------------------------------

def escalations(app, gid=DEMO):
    return [a.message for a in rows(app, Alert, grievance_id=gid) if a.kind == "escalation"]


def test_an_overdue_case_reopened_three_times_escalates_once_per_deadline(live):
    c, app = live
    add_case(app)
    tick(app, JAN(8))
    assert len(escalations(app)) == 1
    history = [(a.id, a.message) for a in rows(app, Alert)]
    for n, start in enumerate((8, 13, 18), 1):
        resolved(app, JAN(start, 16))
        assert reject(c, app, JAN(start, 17)).status_code == 200
        for hour in (18, 19, 20):  # the original is long overdue and was escalated: reopening does not say it again
            tick(app, JAN(start, hour))
        assert len(escalations(app)) == n
        for day_ in (3, 3, 4):
            tick(app, JAN(start + day_, 18))
        assert len(escalations(app)) == n + 1
    assert {f.checkpoint for f in rows(app, CheckpointFired) if f.checkpoint.endswith("escalate")} == {"escalate", "rework1:escalate", "rework2:escalate", "rework3:escalate"}
    assert [(a.id, a.message) for a in rows(app, Alert)][:len(history)] == history  # earlier alerts untouched
    ledger = [json.loads(e.record_json) for e in rows(app, LedgerEntry)]
    assert sum(r.get("decision") == "ESCALATE" for r in ledger) == 4


def test_an_original_missed_while_waiting_for_the_citizen_is_escalated_after_reopening(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(4))
    tick(app, JAN(6, 16))  # it waits for the citizen: nobody is chased
    assert not escalations(app)
    reject(c, app, JAN(7))
    tick(app, JAN(7, 16))
    tick(app, JAN(7, 17))
    [only] = escalations(app)
    assert "original deadline 2026-01-06" in only
    tick(app, JAN(10))
    assert len(escalations(app)) == 2


def test_both_deadlines_at_the_same_pass_are_told_in_one_message(live):
    c, app = live
    add_case(app)
    resolved(app, JAN(2))
    reject(c, app, JAN(3))  # rework until the 6th, as the original
    tick(app, JAN(6))
    tick(app, JAN(7))
    [only] = escalations(app)
    assert "rework due 2026-01-06" in only and "original deadline 2026-01-06" in only


def test_a_policy_update_or_a_new_officer_does_not_repeat_an_escalation(live):
    c, app = live
    add_case(app)
    tick(app, JAN(6))
    resolved(app, JAN(6, 16))
    reject(c, app, JAN(7))
    tick(app, JAN(10))
    for v in (2, 3, 4):
        assert send(c, "apply", v, files(f"V{v}")).status_code == 200
        tick(app, JAN(10 + v))
    assert len(escalations(app)) == 2


# audit: cases reopened by the code before rework deadlines ----------------------------------------------------------

def left_by_the_old_code(app, due, reopened, records=(), changes=(), gid=DEMO):
    """`reopened`: when each reopening happened. `records`: (when, event, due) of the work orders that were sent.
    `changes`: (when, version, old due, new due) of the policy updates."""
    add_case(app, gid=gid, status=S.REOPENED, policy_version=None, due_at=due, sla_started_at=reopened[-1])
    with Session(app.state.engine) as s:
        for at in reopened:
            s.add(StatusEvent(grievance_id=gid, from_status=S.PROVISIONALLY_CLOSED, to_status=S.REOPENED, actor="CITIZEN", note="no", at=at))
            s.commit()  # keeps their order
        for at, event, d in records:
            s.add(OutboxMessage(channel="webhook", recipient_ref="hook", template=event.lower(), grievance_id=gid, created_at=at,
                                body_redacted=json.dumps({"event": event, "due_at": d.isoformat()}) if d else "no longer readable"))
        for at, v, old, new in changes:
            s.add(PolicyChange(grievance_id=gid, version=v, old_due_at=old, new_due_at=new, by="x", at=at))
        s.commit()


def dates(app, gid=DEMO):
    return utc(case(app, gid).due_at), [(d.round, utc(d.opened_at), utc(d.due_at), d.sla_days) for d in rows(app, ReworkDeadline, grievance_id=gid)]


def test_every_earlier_round_and_the_original_come_from_what_was_recorded(live):
    c, app = live
    # 5 days, then an update to 4 while it waited, reopened on the 7th and the 15th for 4 days each
    left_by_the_old_code(app, JAN(19), [JAN(7), JAN(15)],
                         records=[(JAN(1), "WORK_ORDER", JAN(6)), (JAN(7), "WORK_ORDER_REOPENED", JAN(11)), (JAN(15), "WORK_ORDER_REOPENED", JAN(19))])
    assert rework.restore(app.state.engine) == 1
    assert dates(app) == (JAN(6), [(1, JAN(7), JAN(11), 4), (2, JAN(15), JAN(19), 4)])
    assert [r["status"] for r in shown(c)["deadlines"]["rework"]][0] in ("missed", "rejected")


@pytest.mark.parametrize("records,changes,original,first", [
    # an update moved the period of a case that was reopened already: the original is what counted before
    ([(JAN(1), "WORK_ORDER", JAN(6)), (JAN(7), "WORK_ORDER_REOPENED", JAN(12))], [(JAN(8), 2, JAN(12), JAN(11))], JAN(6), JAN(11)),
    # an update moved the original before the first reopening: that is the deadline it had
    ([(JAN(1), "WORK_ORDER", JAN(6)), (JAN(7), "WORK_ORDER_REOPENED", JAN(11))], [(JAN(2), 2, JAN(6), JAN(5))], JAN(5), JAN(11)),
    # no work order kept, but the update tells how long the period was when it was reopened
    ([], [(JAN(8), 2, JAN(12), JAN(11))], JAN(6), JAN(11)),
    # records that cannot be read are passed over
    ([(JAN(1), "WORK_ORDER", None)], [], JAN(5), JAN(11)),
])
def test_an_update_does_not_falsify_the_restored_original(live, records, changes, original, first):
    _, app = live
    left_by_the_old_code(app, JAN(11), [JAN(7)], records, changes)
    rework.restore(app.state.engine)
    due, [row] = dates(app)
    assert due == original and row[2] == first
    note = rows(app, StatusEvent, grievance_id=DEMO)[-1].note
    assert ("no older record" in note) == (original not in {d for _, e, d in records if e == "WORK_ORDER"} | {n for at, _, _, n in changes if at < JAN(7)}), note


def test_an_interrupted_restore_leaves_nothing_and_the_next_start_finishes_it(live, monkeypatch):
    _, app = live
    ids = [f"NS-90000{i}" for i in range(5)]
    for gid in ids:
        left_by_the_old_code(app, JAN(12), [JAN(7)], gid=gid)
    before = [rows(app, m) for m in (Grievance, ReworkDeadline, StatusEvent, LedgerEntry, CheckpointFired)]
    real, seen = rework.day, []

    def stops(t):
        seen.append(t)
        if len(seen) == 6:  # in the third case
            raise RuntimeError("power cut")
        return real(t)

    monkeypatch.setattr(rework, "day", stops)
    with pytest.raises(RuntimeError):
        rework.restore(app.state.engine)
    assert [[r.model_dump() for r in rows(app, m)] for m in (Grievance, ReworkDeadline, StatusEvent, LedgerEntry, CheckpointFired)] == [[r.model_dump() for r in b] for b in before]
    monkeypatch.setattr(rework, "day", real)
    assert rework.restore(app.state.engine) == 5 and rework.restore(app.state.engine) == 0
    assert {dates(app, g)[0] for g in ids} == {JAN(6)}
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok



def test_a_round_without_any_record_does_not_shift_the_state_of_the_others(live):
    c, app = live
    # the first period is known from an update, the second from nothing, the third is the one the case holds
    left_by_the_old_code(app, JAN(25), [JAN(7), JAN(12), JAN(20)], changes=[(JAN(8), 2, JAN(12), JAN(11))])
    with Session(app.state.engine) as s:
        first, second, _ = [e for e in s.exec(select(StatusEvent).where(StatusEvent.grievance_id == DEMO).order_by(StatusEvent.id)) if e.to_status == S.REOPENED]
        third = StatusEvent(grievance_id=DEMO, from_status=S.PROVISIONALLY_CLOSED, to_status=S.REOPENED, actor="CITIZEN", note="no", at=JAN(20))
        # the first repair was accepted on the 9th, in time; written between the first two reopenings
        second.to_status, second.from_status, second.at = S.PROVISIONALLY_CLOSED, S.REOPENED, JAN(9)
        _.at = JAN(12)
        s.add_all([second, _, third])
        s.commit()
    rework.restore(app.state.engine)
    app.state.clock = Clock(JAN(21))
    assert [(r["round"], r["status"]) for r in shown(c)["deadlines"]["rework"]] == [(1, "rejected"), (3, "running")]
