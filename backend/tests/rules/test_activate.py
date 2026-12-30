"""Extension 01, on a running app: what an update does to the rules, to open cases, and what it must never do."""
import json
import threading

import pytest
from sqlmodel import Session, select

from app.db.models import (ActivePolicy, Grievance, GrievanceStatus as S, LedgerEntry, OutboxMessage, PolicyAttempt, PolicyChange, PolicyVersion,
                           ReviewItem, StatusEvent, WorkOrder)
from app.ledger import chain
from app.rules import activate as act
from tests.auth import ANON, auth
from tests.rules.helpers import DEMO, JAN1, PHONE, SUPPLIED, add_case, broken, case, day, files, rows, send


def snapshot(app) -> dict:
    """Everything an update may touch, to prove that nothing moved."""
    with Session(app.state.engine) as s:
        return {m.__name__: [r.model_dump(mode="json", exclude={"delivered", "failed", "attempts", "delivered_at", "claimed_at", "last_error"}) for r in s.exec(select(m)).all()]
                for m in (Grievance, WorkOrder, StatusEvent, ReviewItem, OutboxMessage, PolicyVersion, PolicyChange, ActivePolicy)}


def test_the_running_app_follows_v2_at_once_and_the_case_keeps_its_identity(live):
    c, app = live
    add_case(app)
    before = c.get(f"/api/grievances/{DEMO}").json()
    assert before["status"] == "ASSIGNED" and before["questions"] == [] and before["policy_version"] == 1
    assert day(case(app).due_at) == "2026-01-06"
    r = send(c, "apply", 2, files("V2"))
    assert r.status_code == 200, r.text
    g = case(app)
    assert g.id == DEMO and g.submitted_at.replace(tzinfo=None) == JAN1.replace(tzinfo=None)  # same ID, same time of submission
    assert (g.department_id, day(g.due_at), g.policy_version) == ("D021", "2026-01-05", 2)  # four days from 1 January, not from now
    assert g.status == S.ASSIGNED and g.description == "Large pothole on the main road" and g.locality == "Main road"
    assert app.state.domain.officers[g.officer_id].department_id == "D021" and "Nanded" in app.state.domain.officers[g.officer_id].jurisdiction_talukas
    after = c.get(f"/api/grievances/{DEMO}").json()
    assert [q["id"] for q in after["questions"]] == ["landmark"]  # only what is new
    assert c.get("/api/admin/policy").json()["active"] == 2


def test_the_case_says_what_every_update_changed_and_nothing_internal(live):
    c, app = live
    add_case(app)
    assert c.get(f"/api/grievances/{DEMO}", headers=ANON).json()["policy_changes"] == []
    for v in (2, 3, 4):
        assert send(c, "apply", v, files(f"V{v}")).status_code == 200
    seen = c.get(f"/api/grievances/{DEMO}", headers=ANON).json()["policy_changes"]
    assert [x["version"] for x in seen] == [2, 3, 4]
    first = seen[0]
    assert [d["en"] for d in first["department"]] == ["Public Works Department", "Road Inspection Cell"] and first["department"][1]["mr"] != "Road Inspection Cell"
    assert [t[:10] for t in first["due_at"]] == ["2026-01-06", "2026-01-05"] and [q["id"] for q in first["asks"]] == ["landmark"]
    assert set(first) == {"version", "at", "department", "due_at", "asks"} and "-O" not in json.dumps(seen)  # no officer, no name of who applied it


def test_a_case_that_an_update_leaves_alone_shows_no_change(live):
    c, app = live
    add_case(app, status=S.CLOSED)
    send(c, "apply", 2, files("V2"))
    assert c.get(f"/api/grievances/{DEMO}").json()["policy_changes"] == []


def test_a_citizen_who_is_asked_nothing_still_hears_that_the_case_moved(live):
    c, app = live
    add_case(app, answers_json=json.dumps({"landmark": "Bus stand"}))
    send(c, "apply", 2, files("V2"))
    told = rows(app, OutboxMessage, grievance_id=DEMO, template="policy_changed")
    assert len(told) == 1 and "Road Inspection Cell" in told[0].body_redacted and "5/1/2026" in told[0].body_redacted
    assert rows(app, OutboxMessage, grievance_id=DEMO, template="policy_questions") == []  # one message for one update
    send(c, "apply", 2, files("V2"))
    assert len(rows(app, OutboxMessage, grievance_id=DEMO, template="policy_changed")) == 1


def test_no_message_names_the_department_of_a_confidential_case(live):
    c, app = live
    add_case(app, category_id="C005", officer="D002-O2", sensitive=True, answers_json=json.dumps({"landmark": "Well"}))
    send(c, "apply", 2, files("V2"))
    assert rows(app, OutboxMessage, grievance_id=DEMO, template="policy_changed") == []


def test_citizen_answers_only_the_missing_field_and_everything_else_stays(live):
    c, app = live
    add_case(app)
    assert c.post(f"/api/grievances/{DEMO}/answers", json={"phone": PHONE, "answers": {"landmark": "x"}}).status_code == 409  # V1 asks nothing
    send(c, "apply", 2, files("V2"))
    url = f"/api/grievances/{DEMO}/answers"
    assert c.post(url, json={"phone": "9123456780", "answers": {"landmark": "Bus stand"}}, headers=ANON).status_code == 403
    bad = c.post(url, json={"phone": PHONE, "answers": {"landmark": "   "}}, headers=ANON)
    assert bad.status_code == 422 and bad.json()["detail"]["fields"] == ["landmark"]
    assert c.post(url, json={"phone": PHONE, "answers": {"description": "other"}}, headers=ANON).status_code == 422
    ok = c.post(url, json={"phone": PHONE, "answers": {"landmark": "Bus stand"}}, headers=ANON)
    assert ok.status_code == 200 and ok.json()["questions"] == []
    g = case(app)
    assert json.loads(g.answers_json) == {"landmark": "Bus stand"} and g.description == "Large pothole on the main road"
    public = c.get(f"/api/grievances/{DEMO}", headers=ANON).json()
    assert public["answers"] is None and "Bus stand" not in json.dumps(public)
    assert [a["answer"] for a in c.get(f"/api/grievances/{DEMO}").json()["answers"]] == ["Bus stand"]
    send(c, "apply", 3, files("V3"))
    assert [q["id"] for q in c.get(f"/api/grievances/{DEMO}").json()["questions"]] == ["access_blocked"]  # the landmark is not asked again


def test_versions_follow_each_other_in_order(live):
    c, app = live
    add_case(app)
    skipped = send(c, "apply", 3, files("V3"))
    assert skipped.status_code == 422 and "V2 comes next" in skipped.json()["detail"]["problems"][0]["message"]
    seen = []
    for v in (2, 3, 4):
        assert send(c, "apply", v, files(f"V{v}")).status_code == 200
        g = case(app)
        seen.append((g.policy_version, g.department_id, day(g.due_at)))
    assert seen == [(2, "D021", "2026-01-05"), (3, "D021", "2026-01-03"), (4, "D021", "2026-01-04")]
    back = send(c, "apply", 2, {**files("V2"), "fields.csv": files("V2")["fields.csv"].replace("Nearest public landmark", "Landmark near it")})
    assert back.status_code == 422 and "never changes" in back.json()["detail"]["problems"][0]["message"]
    page = c.get("/api/admin/policy").json()
    assert [(v["version"], v["active"]) for v in page["versions"]] == [(4, True), (3, False), (2, False), (1, False)]
    assert page["versions"][0]["applied_by"] == "D001-O1"
    old = c.get("/api/admin/policy/versions/2").json()
    c001 = next(x for x in old["categories"] if x["category_id"] == "C001")
    assert (c001["sla_days"], c001["required_fields"]) == (4, ["landmark"])  # still readable as it was


@pytest.mark.parametrize("name", sorted(p.name for p in (SUPPLIED / "invalid_V3").glob("*.csv")))
def test_each_supplied_broken_update_changes_nothing_and_says_why(live, name):
    c, app = live
    add_case(app)
    send(c, "apply", 2, files("V2"))
    before = snapshot(app)
    r = send(c, "apply", 3, broken(name))
    assert r.status_code == 422 and r.json()["detail"]["active"] == 2
    p = r.json()["detail"]["problems"]
    assert p and all(x["file"] and x["message"] for x in p)
    assert snapshot(app) == before and app.state.rules.current().policy_version == 2
    assert [a.result for a in rows(app, PolicyAttempt)] == ["applied", "rejected"]
    assert send(c, "apply", 3, files("V3")).status_code == 200  # the good V3 still fits afterwards


def test_a_failure_in_the_middle_rolls_everything_back(live, monkeypatch):
    c, app = live
    for i in range(3):
        add_case(app, gid=f"NS-90000{i}")
    before, calls, real = snapshot(app), [], act.follow

    def breaks(session, new, g, *a, **kw):
        calls.append(g.id)
        if len(calls) == 3:
            raise RuntimeError("disk full")
        return real(session, new, g, *a, **kw)

    monkeypatch.setattr(act, "follow", breaks)
    with Session(app.state.engine) as s, pytest.raises(RuntimeError):
        act.activate(app.state.rules, s, 2, files("V2"), "D001-O1")
    assert len(calls) == 3 and snapshot(app) == before
    assert app.state.rules.current().policy_version == 1
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok
    monkeypatch.undo()
    assert send(c, "apply", 2, files("V2")).status_code == 200


def test_the_same_update_twice_does_nothing_the_second_time(live):
    c, app = live
    add_case(app)
    first = send(c, "apply", 2, files("V2")).json()
    assert first["result"] == "applied" and first["cases_changed"] == 1
    before = snapshot(app)
    again = send(c, "apply", 2, files("V2"))
    assert again.status_code == 200 and again.json()["result"] == "duplicate" and again.json()["cases_changed"] == 0
    assert snapshot(app) == before
    orders = rows(app, WorkOrder, grievance_id=DEMO)
    assert len(orders) == 2 and sum(o.ended_at is None for o in orders) == 1  # the old one ended, one new one
    assert sum(o.dedup_key == f"policy:{DEMO}:V2" for o in orders) == 1


def test_the_database_itself_refuses_a_second_work_order_or_version(live):
    from sqlalchemy.exc import IntegrityError

    c, app = live
    add_case(app)
    send(c, "apply", 2, files("V2"))
    kept = rows(app, PolicyVersion, version=2)[0]
    for twin in (WorkOrder(grievance_id=DEMO, officer_id="D021-O2", created_by="x", dedup_key=f"policy:{DEMO}:V2"),
                 PolicyVersion(domain="district", version=2, digest="other", files_json="{}", applied_by="x"),
                 PolicyVersion(domain="district", version=9, digest=kept.digest, files_json="{}", applied_by="x"),
                 PolicyChange(grievance_id=DEMO, version=2, old_due_at=JAN1, new_due_at=JAN1, by="x")):
        with Session(app.state.engine) as s, pytest.raises(IntegrityError):
            s.add(twin)
            s.commit()


def test_two_supervisors_at_the_same_moment_apply_it_once(live):
    c, app = live
    add_case(app)
    gate, out = threading.Barrier(4), []

    def go():
        with Session(app.state.engine) as s:
            gate.wait()
            try:
                out.append(act.activate(app.state.rules, s, 2, files("V2"), "D001-O1")["result"])
            except act.Refused:
                out.append("refused")

    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert len(out) == 4 and out.count("applied") == 1
    assert len(rows(app, PolicyVersion, version=2)) == 1 and len(rows(app, PolicyChange, version=2)) == 1
    assert len(rows(app, WorkOrder, grievance_id=DEMO)) == 2


def test_finished_cases_are_left_alone(live):
    c, app = live
    add_case(app, gid="NS-800001", status=S.CLOSED)
    add_case(app, gid="NS-800002", status=S.PROVISIONALLY_CLOSED)
    before = snapshot(app)
    send(c, "apply", 2, files("V2"))
    after = snapshot(app)
    for name in ("Grievance", "WorkOrder", "StatusEvent", "PolicyChange", "OutboxMessage"):
        assert after[name] == before[name], name
    assert c.get("/api/grievances/NS-800001").json()["questions"] == []


def test_overdue_and_every_other_open_status_is_brought_along(live):
    c, app = live
    for i, st in enumerate((S.SUBMITTED, S.HUMAN_REVIEW, S.ASSIGNED, S.IN_PROGRESS, S.REOPENED)):
        add_case(app, gid=f"NS-70000{i}", status=st, officer=None if i < 2 else "D001-O2")
    send(c, "apply", 2, files("V2"))
    for i in range(5):
        g = case(app, f"NS-70000{i}")
        assert (g.department_id, day(g.due_at)) == ("D021", "2026-01-05") and (g.officer_id is None) == (i < 2)


def test_the_local_rule_of_a_taluka_wins_over_the_general_one(live):
    c, app = live
    add_case(app, gid="NS-600001", taluka="Bhokar")
    send(c, "apply", 2, files("V2"))
    g = case(app, "NS-600001")
    assert (g.department_id, day(g.due_at)) == ("D001", "2026-01-04") and g.officer_id == "D001-O2"  # same department: same officer


def test_history_and_audit_records_say_what_changed_and_who_did_it(live):
    c, app = live
    add_case(app)
    send(c, "apply", 2, files("V2"))
    e = rows(app, StatusEvent, grievance_id=DEMO)[-1]
    assert e.user_id == "D001-O1" and "D001" in e.note and "D021" in e.note and "6 Jan 2026 changed to 5 Jan 2026" in e.note
    ch = rows(app, PolicyChange, grievance_id=DEMO)[0]
    assert (ch.old_department_id, ch.new_department_id, ch.by, json.loads(ch.asks_json)) == ("D001", "D021", "D001-O1", ["landmark"])
    said = [json.loads(x.record_json) for x in rows(app, LedgerEntry)]
    mine = [r for r in said if r["tool"] == "policy_update"]
    assert {(r["actor"], r["decision"]) for r in mine} == {("HUMAN", "POLICY_V2_APPLIED"), ("HUMAN", "ACTIVATE_POLICY")}
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok
    told = rows(app, OutboxMessage, grievance_id=DEMO, template="policy_questions")
    assert told and "landmark" not in told[0].body_redacted.lower()


def test_a_case_that_becomes_confidential_is_protected_and_never_the_other_way(live):
    c, app = live
    v1 = app.state.rules.current()
    add_case(app)
    text = files("V2")
    head, *lines = text["category_master.csv"].splitlines() if "category_master.csv" in text else next(iter(text.values())).splitlines()
    from app.rules.bundle import MASTER
    cols = head.split(",")
    changed = [",".join(("True" if col in ("sensitive", "identity_hiding") else "False" if col == "auto_resolution_allowed" else x) for col, x in zip(cols, ln.split(",")))
               if ln.startswith("C001,") else ln for ln in lines]
    text[MASTER] = "\n".join([head, *changed]) + "\n"
    r = send(c, "apply", 2, text)
    assert r.status_code == 200, r.text
    g = case(app)
    assert g.sensitive and g.identity_hiding and not v1.categories["C001"].sensitive
    look = send(c, "preview", 3, files("V3")).json()
    assert "C001" in look["warnings"][0]
    send(c, "apply", 3, files("V3"))
    assert case(app).sensitive


def test_only_a_supervisor_may_see_or_change_policies(live):
    c, app = live
    before = snapshot(app)
    for who, code in ((ANON, 401), (auth("D001-O2"), 403)):
        assert c.get("/api/admin/policy", headers=who).status_code == code
        assert c.get("/api/admin/policy/versions/1", headers=who).status_code == code
        for what in ("preview", "apply"):
            assert send(c, what, 2, files("V2"), headers=who).status_code == code
    assert snapshot(app) == before


def test_preview_shows_the_changes_and_makes_none(live):
    c, app = live
    add_case(app)
    before = snapshot(app)
    p = send(c, "preview", 2, files("V2")).json()
    c001 = next(x for x in p["differences"]["categories"] if x["category_id"] == "C001")
    assert c001["sla_days"] == [5, 4] and "Road Inspection" in c001["department"][1] and c001["fields_added"] == ["landmark"]
    assert p["open_cases_total"] == 1 and p["open_cases"][0]["asks"] == ["landmark"]
    assert snapshot(app) == before and rows(app, PolicyAttempt) == []


def test_supplied_updates_are_offered_by_name_only(live):
    c, app = live
    names = {s["name"] for s in c.get("/api/admin/policy").json()["supplied"]}
    assert {"V2", "V3", "V4"} <= names and sum(n.startswith("invalid_V3/") for n in names) == 4
    assert c.post("/api/admin/policy/apply", data={"supplied": "../config"}).status_code == 404
    assert c.post("/api/admin/policy/apply", data={"supplied": "V2"}).json()["result"] == "applied"


def test_a_case_saved_under_old_rules_while_the_version_changed_catches_up(live):
    c, app = live
    send(c, "apply", 2, files("V2"))
    from datetime import timedelta
    add_case(app, policy_version=1, department_id="D001", due_at=JAN1 + timedelta(days=5))
    assert act.catch_up(app.state.rules) == 1 and act.catch_up(app.state.rules) == 0
    g = case(app)
    assert (g.department_id, day(g.due_at), g.policy_version) == ("D021", "2026-01-05", 2)


def test_a_restart_keeps_the_version_in_force(live):
    c, app = live
    send(c, "apply", 2, files("V2"))
    from app.main import create_app
    from tests.auth import staff_client

    again = create_app(app.state.settings, seed=True)
    with staff_client(again) as c2:
        assert c2.get("/api/admin/policy").json()["active"] == 2
        assert again.state.domain.rule("C001", "Nanded").responsible_department_id == "D021"
