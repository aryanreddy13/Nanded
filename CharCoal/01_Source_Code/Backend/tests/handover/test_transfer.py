"""Accept, or hand the case to the department it belongs to. Repeated and confidential transfers need the supervisor."""
import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db.models import CaseTransfer, Grievance, GrievanceStatus, ReviewItem, StatusEvent
from app.jobs.clock import FakeClock
from app.jobs.watchdog import run_tick
from app.main import create_app
from app.notify.channels import Notifier
from tests.auth import ANON, auth, staff_client
from tests.handover.helpers import items, ledger, mails
from tests.rules.helpers import add_case, case, files, send

GID = "NS-000007"


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{(tmp_path / 't.db').as_posix()}", hmac_secret="t"), seed=True)
    with staff_client(app) as c:
        add_case(app, GID, submitted=datetime.now(timezone.utc) - timedelta(hours=2))
        yield c, app


def move(c, by, to, category=None, reason="this is not our work", gid=GID):
    return c.post(f"/api/grievances/{gid}/transfer", json={"department_id": to, "category_id": category, "reason": reason}, headers=auth(by))


def accept(c, by, gid=GID):
    return c.post(f"/api/grievances/{gid}/accept", json={}, headers=auth(by))


def test_accepting_starts_the_work_once(ctx):
    c, app = ctx
    assert accept(c, "D002").status_code == 403
    r = accept(c, "D001")
    assert r.status_code == 200 and r.json()["status"] == "IN_PROGRESS" and r.json()["handover"]["can"] == []
    assert accept(c, "D001").status_code == 200  # a second click
    assert len([e for e in ledger(app, GID) if e["decision"] == "ACCEPTED"]) == 1
    assert len(mails(app, GID, "citizen_accepted")) == 1 and "Public Works" in mails(app, GID, "citizen_accepted")[0]
    assert move(c, "D001", "D005", "C009").status_code == 409  # accepted: only the supervisor moves it now


def test_a_transfer_changes_department_category_and_priority_and_keeps_the_rest(ctx):
    c, app = ctx
    before = case(app, GID)
    assert move(c, "D001", "D005", "C009", "x").status_code == 422  # no reason
    assert move(c, "D001", "D005", "C003").status_code == 422  # not the work of that department
    assert move(c, "D001", "D001", "C002").status_code == 422
    r = move(c, "D001", "D005", "C009", "it is the streetlight, call 9876543210")
    assert r.status_code == 200 and r.json()["state"] == "done"
    g = case(app, GID)
    assert (g.status, g.department_id, g.officer_id, g.category_id, g.accepted_at, g.transfers) == ("ASSIGNED", "D005", "D005", "C009", None, 1)
    assert (g.id, g.submitted_at, g.due_at) == (before.id, before.submitted_at, before.due_at) and g.priority == "MEDIUM"
    seen = c.get(f"/api/grievances/{GID}", headers=auth("D005")).json()
    assert seen["handover"]["can"] == ["accept", "transfer"] and len(seen["history"]) == 2
    assert "9876543210" not in seen["handover"]["moves"][0]["reason"]
    assert c.get(f"/api/grievances/{GID}", headers=auth("D001")).status_code == 403  # it is not theirs any more
    public = c.get(f"/api/grievances/{GID}", headers=ANON).json()
    assert "streetlight, call" not in str(public) and "Public Works" in str(public["history"]) and public["department_id"] == "D005"
    assert "moved to" in mails(app, GID, "citizen_moved")[0] and "streetlight" not in mails(app, GID, "citizen_moved")[0]


def test_a_department_without_own_categories_keeps_the_kind_of_problem(ctx):
    c, app = ctx
    assert move(c, "D001", "D009").status_code == 200
    g = case(app, GID)
    assert (g.department_id, g.category_id, g.chosen_department_id) == ("D009", "C001", "D009")
    assert send(c, "apply", 2, files("V2")).status_code == 200  # C001 moves to another department for everybody else
    g2 = case(app, GID)
    assert (g2.department_id, g2.officer_id, g2.due_at) == ("D009", "D009", g.due_at)


def test_back_to_a_department_that_had_it_is_for_the_supervisor_whose_choice_is_final(ctx):
    c, app = ctx
    move(c, "D001", "D005", "C009")
    r = move(c, "D005", "D001", "C001", "no, the road is broken")
    assert r.json()["state"] == "asked" and "had the case before" in r.json()["why"] and case(app, GID).officer_id == "D005"
    assert items(app, GID) == [("transfer", "open")]
    assert accept(c, "D005").status_code == 409 and move(c, "D005", "D002", "C003").status_code == 409
    row = c.get("/api/unidentified").json()[0]
    assert row["kind"] == "transfer" and row["asked"]["department_id"] == "D001" and "broken" in row["asked"]["reason"]
    assert row["next_steps"][0] == "decide_transfer"
    r = c.patch(f"/api/grievances/{GID}/assign", json={"department_id": "D001", "category_id": "C001", "note": "roads"})
    assert r.status_code == 200, r.text
    assert case(app, GID).officer_id == "D001" and items(app, GID) == [("transfer", "approved")]
    assert c.get(f"/api/grievances/{GID}", headers=auth("D001")).json()["handover"]["can"] == ["accept"]
    assert move(c, "D001", "D002", "C003").status_code == 409
    assert accept(c, "D001").status_code == 200


def test_the_supervisor_can_leave_it_where_it_is(ctx):
    c, app = ctx
    move(c, "D001", "D005", "C009")
    move(c, "D005", "D001", "C001")
    with Session(app.state.engine) as s:
        iid = s.exec(select(ReviewItem.id).where(ReviewItem.kind == "transfer")).one()
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "reject", "note": "it is yours"}).status_code == 200
    g = case(app, GID)
    assert g.officer_id == "D005" and g.transfer_final and accept(c, "D005").status_code == 200
    with Session(app.state.engine) as s:
        assert [t.state for t in s.exec(select(CaseTransfer).order_by(CaseTransfer.id))] == ["done", "refused"]


def test_after_three_transfers_the_supervisor_decides(ctx):
    c, app = ctx
    for by, to, cat in (("D001", "D005", "C009"), ("D005", "D002", "C003"), ("D002", "D008", "C016")):
        assert move(c, by, to, cat).json()["state"] == "done"
    r = move(c, "D008", "D006", "C013")
    assert r.json()["state"] == "asked" and "too often" in r.json()["why"] and case(app, GID).transfers == 3


def test_a_confidential_case_moves_only_with_the_supervisor_and_stays_confidential(ctx):
    c, app = ctx
    add_case(app, "NS-000008", category_id="C017", officer="D017")
    r = move(c, "D017", "D001", "C001", "this is a road matter", gid="NS-000008")
    assert r.json()["state"] == "asked" and case(app, "NS-000008").officer_id == "D017"
    assert "road matter" not in str(ledger(app, "NS-000008"))  # the audit log is read by others
    c.patch("/api/grievances/NS-000008/assign", json={"department_id": "D001", "category_id": "C001"}).raise_for_status()
    g = case(app, "NS-000008")
    assert (g.officer_id, g.sensitive, g.identity_hiding) == ("D001", True, True)
    assert "Public Works" not in " ".join(mails(app, "NS-000008", "citizen_moved"))


def test_accept_and_transfer_at_the_same_moment_do_not_both_succeed(ctx):
    c, app = ctx
    for n in range(4):
        gid = add_case(app, f"NS-00002{n}")
        got, start = {}, threading.Barrier(2)

        def go(name, call):
            start.wait()
            got[name] = call(TestClient(app)).status_code

        pair = [threading.Thread(target=go, args=("accept", lambda x: accept(x, "D001", gid))),
                threading.Thread(target=go, args=("transfer", lambda x: move(x, "D001", "D005", "C009", gid=gid)))]
        [t.start() for t in pair]
        [t.join() for t in pair]
        g = case(app, gid)
        assert sorted(got.values())[0] == 200 and sorted(got.values())[1] in (403, 409), got
        assert (g.officer_id, g.status) == (("D001", "IN_PROGRESS") if got["accept"] == 200 else ("D005", "ASSIGNED"))
    assert c.get("/api/audit-logs/verify").json()["ok"]


def test_a_department_that_does_not_answer_is_reminded_once_then_the_supervisor_hears(ctx):
    c, app = ctx
    since = case(app, GID).assigned_at.replace(tzinfo=timezone.utc)

    def at(hours):
        with Session(app.state.engine) as s:
            return run_tick(s, app.state.domain, FakeClock(since + timedelta(hours=hours)), Notifier.mock(s)).not_accepted

    assert [at(h) for h in (23, 24.5, 30, 48.5, 60)] == [0, 1, 0, 1, 0]
    told = mails(app, GID, "not_accepted")
    assert [m.split("|")[0] for m in told] == ["officer:D001", "officer:SUPERVISOR"] and case(app, GID).officer_id == "D001"


def test_other_departments_cannot_open_or_act_on_a_case(ctx):
    c, app = ctx
    other = auth("D002")
    for path in ("", "/photos", "/messages", "/precedents", "/fcaw", "/closure-reports", "/tasks", "/tasks/suggestion", "/places"):
        assert c.get(f"/api/grievances/{GID}{path}", headers=other).status_code == 403, path
    assert c.patch(f"/api/grievances/{GID}/status", json={"status": "IN_PROGRESS"}, headers=other).status_code == 403
    assert c.patch(f"/api/grievances/{GID}/assign", json={"department_id": "D002", "category_id": "C003"}, headers=other).status_code == 403
    assert c.post(f"/api/grievances/{GID}/closure-report", data={"action_text": "all repaired"}, headers=other).status_code == 403
    assert c.post(f"/api/grievances/{GID}/acknowledge", headers=other).status_code == 403
    assert GID not in str(c.get("/api/grievances", headers=other).json()) and GID not in str(c.get("/api/audit-logs", headers=other).json())
    assert GID in str(c.get("/api/grievances", headers=auth("D001")).json())


def test_who_starts_the_work_or_reports_it_has_accepted_the_case(ctx):
    c, app = ctx
    c.patch(f"/api/grievances/{GID}/status", json={"status": "IN_PROGRESS"}, headers=auth("D001")).raise_for_status()
    assert case(app, GID).accepted_at is not None
    add_case(app, "NS-000009")
    r = c.post("/api/grievances/NS-000009/closure-report", data={"action_text": "all repaired"}, headers=auth("D001"))
    assert r.status_code == 200 and case(app, "NS-000009").accepted_at is not None


def test_the_supervisor_moves_an_accepted_case_and_its_new_department_answers(ctx):
    c, app = ctx
    accept(c, "D001")
    due = case(app, GID).due_at
    c.patch(f"/api/grievances/{GID}/assign", json={"department_id": "D002", "category_id": "C003"}).raise_for_status()
    g = case(app, GID)
    assert (g.officer_id, g.status, g.accepted_at, g.due_at) == ("D002", GrievanceStatus.ASSIGNED, None, due)
    assert c.patch(f"/api/grievances/{GID}/assign", json={"department_id": "D002", "category_id": "C003"}).status_code == 409


def test_new_departments_of_a_policy_can_accept_and_receive(ctx):
    c, app = ctx
    assert send(c, "apply", 2, files("V2")).status_code == 200
    g = case(app, GID)
    assert g.officer_id == "D021" and accept(c, "D001").status_code == 403 and accept(c, "D021").status_code == 200
