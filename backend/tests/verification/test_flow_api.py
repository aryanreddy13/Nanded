"""Extension 04 through the real API: who is asked, who decides, what is kept, and what never happens."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.db.models import (
    Alert, CheckpointFired, CitizenPhoto, DepartmentTask, Evidence, FieldVerification, Grievance, GrievanceStatus, LedgerEntry, OutboxMessage,
    ReworkDeadline, StatusEvent, VerificationCycle,
)
from app.jobs.clock import FakeClock
from app.jobs.watchdog import run_tick
from app.ledger import chain
from app.notify.channels import Notifier
from tests.api.test_closure_flow import PHONE, _app, add, g_of, get, ledger
from tests.auth import ANON, auth, staff_client
from tests.verification.pictures import jpeg, road

GID = "NS-000001"
BASE = f"/api/grievances/{GID}"
BOSS = auth("D002-O1")  # a supervisor of another department: no part in the repair
NOTE = "Looked at the road, the hole is filled."


@pytest.fixture
def ctx(tmp_path):
    app = _app(tmp_path)
    with staff_client(app) as c:
        yield c, app


def photo(loc, n=1, hole=False, **more):
    return jpeg(road(n, hole=hole), spot=(loc.lat, loc.lon), taken=datetime.now(timezone.utc) - timedelta(hours=1), **more)


def close(c, off, loc, files=None, stages=None, text="Filled the potholes with asphalt and rolled the road."):
    files = files if files is not None else [photo(loc)]
    return c.post(f"{BASE}/closure-report", headers=auth(off), files=[("files", (f"p{i}.jpg", d, "image/jpeg")) for i, d in enumerate(files)],
                  data={"officer_id": off, "action_text": text, "lat": str(loc.lat), "lon": str(loc.lon), "stages": stages or ["after"] * len(files),
                        "taken_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()})


def cycle(app):
    with Session(app.state.engine) as s:
        return s.exec(select(VerificationCycle).where(VerificationCycle.grievance_id == GID).order_by(VerificationCycle.number.desc())).first()


def tick(app, hours):
    with Session(app.state.engine) as s:
        return run_tick(s, app.state.domain, FakeClock(datetime.now(timezone.utc) + timedelta(hours=hours)), Notifier.mock(s))


def silent(c, app):
    off, loc = add(app)
    assert close(c, off, loc).json()["status"] == "PROVISIONALLY_CLOSED"
    tick(app, app.state.domain.dispute_window_hours + 1)
    assert cycle(app).state == "CITIZEN_UNRESPONSIVE"
    return off, loc


def inspector(app, off):
    d = app.state.domain
    return next(o.officer_id for o in d.officers.values() if o.level >= 2 and o.officer_id not in (off, "D002-O1"))


def inspect(c, app, off, outcome="RESOLVED", files=()):
    who = inspector(app, off)
    r = c.post(f"{BASE}/verification/field", json={"officer_id": who, "note": "Please look at the spot."}, headers=BOSS)
    assert r.status_code == 201, r.text
    tid = r.json()["task_id"]
    return who, tid, c.post(f"{BASE}/verification/field/{tid}/outcome", data={"outcome": outcome, "note": NOTE},
                            files=[("files", ("i.jpg", f, "image/jpeg")) for f in files], headers=auth(who))


# ------------------------------------------------------------ submitting

def test_a_case_with_a_citizens_photo_can_be_reported_as_done(ctx):
    c, app = ctx
    off, loc = add(app)
    from app.core import citizen_photos
    with Session(app.state.engine) as s:
        assert citizen_photos.keep(s, app.state.settings, "sess", photo(loc, 1, True))
        citizen_photos.attach(s, "sess", s.get(Grievance, GID))
        s.commit()
        assert s.exec(select(CitizenPhoto)).one().grievance_id == GID
    r = close(c, off, loc)
    assert r.status_code == 200, r.text


@pytest.mark.usefixtures("supervisor_first")
def test_the_citizen_is_asked_only_when_the_case_can_be_confirmed(ctx):
    c, app = ctx
    off, loc = add(app)
    far = jpeg(road(1), spot=(loc.lat + 0.3, loc.lon), taken=datetime.now(timezone.utc) - timedelta(hours=1))
    r = c.post(f"{BASE}/closure-report", headers=auth(off), files=[("files", ("p.jpg", far, "image/jpeg"))],
               data={"officer_id": off, "action_text": "Filled the potholes with asphalt.", "lat": str(loc.lat + 0.3), "lon": str(loc.lon)})
    assert r.json()["outcome"] == "human_verification" and r.json()["verification_state"] == "VERIFICATION_REQUIRED"
    assert cycle(app).asked_at is None
    tick(app, 30)
    assert not [m for m in get(app, OutboxMessage) if m.template == "closure_reminder"]
    item = c.get("/api/review-queue", params={"kind": "closure"}).json()[0]
    c.post(f"/api/review/{item['id']}/decision", json={"decision": "approve"}, headers=BOSS)
    assert cycle(app).state == "AWAITING_CITIZEN_CONFIRMATION" and cycle(app).asked_at is not None


@pytest.mark.usefixtures("supervisor_first")
def test_supervisors_hear_of_a_repair_that_needs_a_person(ctx):
    c, app = ctx
    off, loc = add(app)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, GID)
        g.priority = "CRITICAL"
        s.add(g)
        s.commit()
    close(c, off, loc)
    assert cycle(app).state == "VERIFICATION_REQUIRED"
    assert len(get(app, Alert, kind="verification_required")) == 1


def test_more_than_ten_photos_are_refused_and_not_dropped(ctx):
    c, app = ctx
    off, loc = add(app)
    r = close(c, off, loc, [photo(loc, n) for n in range(11)])
    assert r.status_code == 422 and not get(app, Evidence)


def test_positions_inside_photos_of_a_protected_case_are_not_stored(ctx):
    c, app = ctx
    off, loc = add(app, sensitive=True)
    assert close(c, off, loc).status_code == 200
    e = get(app, Evidence)[0]
    assert (e.photo_lat, e.photo_lon, e.device) == (None, None, None)


# ------------------------------------------------------------ silence

def test_silence_never_closes_a_case_from_before_verification_existed(ctx):
    c, app = ctx
    add(app, status=GrievanceStatus.PROVISIONALLY_CLOSED)
    with Session(app.state.engine) as s:
        s.add(StatusEvent(grievance_id=GID, from_status="IN_PROGRESS", to_status="PROVISIONALLY_CLOSED", actor="AI_SYSTEM", note="",
                          at=datetime.now(timezone.utc) - timedelta(days=9)))
        s.commit()
    tick(app, 1)
    assert g_of(app).status == GrievanceStatus.PROVISIONALLY_CLOSED
    assert cycle(app).state == "CITIZEN_UNRESPONSIVE"


def test_somebody_who_cannot_be_reached_is_not_waited_for(ctx):
    c, app = ctx
    off, loc = add(app)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, GID)
        g.citizen_hmac = None
        s.add(g)
        s.commit()
    close(c, off, loc)
    assert cycle(app).state == "VERIFICATION_REQUIRED"


def test_two_servers_send_a_reminder_once(ctx):
    c, app = ctx
    off, loc = add(app)
    close(c, off, loc)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda _: tick(app, 25), range(4)))
    assert len([m for m in get(app, OutboxMessage) if m.template == "closure_reminder"]) == 1
    assert cycle(app).reminders_sent == 1


# ------------------------------------------------------------ the citizen

def test_the_citizen_sees_the_repair_and_nothing_internal(ctx):
    c, app = ctx
    off, loc = add(app)
    close(c, off, loc, [photo(loc, 1, True, device="Cam 9"), photo(loc, 1)], ["before", "after"], "Filled it. Call 9812345678 for questions.")
    assert c.post(f"{BASE}/verification", json={"phone": "9000000000"}, headers=ANON).status_code == 403
    r = c.post(f"{BASE}/verification", json={"phone": PHONE}, headers=ANON)
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["complaint"]["description"] == "potholes"
    cyc = v["cycles"][0]
    assert cyc["report"]["action_text"].startswith("Filled it.") and "9812345678" not in r.text
    assert [e["stage"] for e in cyc["evidence"]] == ["before", "after"]
    assert "Cam 9" not in r.text and "photo_lat" not in r.text and "sha256" not in str(cyc["evidence"][0].get("sha256") or "")
    url = cyc["evidence"][0]["url"]
    img = c.get(url, headers=ANON)
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg" and b"Cam 9" not in img.content
    assert c.get(url[:-1] + ("0" if url[-1] != "0" else "1"), headers=ANON).status_code == 403
    app.state.clock = FakeClock(datetime.now(timezone.utc) + timedelta(hours=2))
    assert c.get(url, headers=ANON).status_code == 403  # the link has run out


def test_proof_of_who_somebody_is_does_not_travel_in_the_address(ctx):
    c, app = ctx
    add(app)
    assert c.get(f"{BASE}/verification", params={"phone": PHONE}, headers=ANON).status_code == 403


def test_the_citizen_of_a_protected_case_gets_words_but_no_photos(ctx):
    import hashlib
    c, app = ctx
    off, loc = add(app, sensitive=True, token_hash=hashlib.sha256(b"code-1").hexdigest())
    close(c, off, loc)
    v = c.post(f"{BASE}/verification", json={"case_token": "code-1"}, headers=ANON).json()
    assert v["cycles"][0]["evidence"] == [] and v["complaint"]["description"] is None


def test_a_rejection_needs_a_reason_and_opens_one_rework(ctx):
    c, app = ctx
    off, loc = add(app)
    close(c, off, loc)
    before = g_of(app)
    assert c.post(f"{BASE}/dispute", json={"phone": PHONE, "reason": "   "}, headers=ANON).status_code == 422
    with ThreadPoolExecutor(4) as ex:
        codes = sorted(r.status_code for r in ex.map(lambda _: c.post(f"{BASE}/dispute", json={"phone": PHONE, "reason": "still broken"}, headers=ANON), range(4)))
    assert codes == [200, 409, 409, 409]
    g = g_of(app)
    assert (g.status, g.id, g.submitted_at, g.due_at) == (GrievanceStatus.REOPENED, before.id, before.submitted_at, before.due_at)
    assert len(get(app, ReworkDeadline)) == 1 and cycle(app).state == "CITIZEN_REJECTED" and len(get(app, Evidence)) == 1


def test_citizen_and_supervisor_answer_at_the_same_moment(ctx):
    c, app = ctx
    off, loc = silent(c, app)
    inspect(c, app, off)
    jobs = [lambda: c.post(f"{BASE}/dispute", json={"phone": PHONE, "reason": "still broken"}, headers=ANON),
            lambda: c.post(f"{BASE}/verification/decide", json={"decision": "approve", "note": NOTE}, headers=BOSS)] * 2
    with ThreadPoolExecutor(4) as ex:
        codes = sorted(r.status_code for r in ex.map(lambda j: j(), jobs))
    assert codes == [200, 409, 409, 409], codes
    done = (g_of(app).status, cycle(app).state)
    assert done in (("REOPENED", "CITIZEN_REJECTED"), ("CLOSED", "SUPERVISOR_APPROVED"))
    with Session(app.state.engine) as s:
        assert chain.verify(s).ok


# ------------------------------------------------------------ inspection

def test_an_inspection_is_done_by_somebody_else_and_only_once(ctx):
    c, app = ctx
    off, loc = silent(c, app)
    url = f"{BASE}/verification/field"
    assert c.post(url, json={"officer_id": off}, headers=BOSS).status_code == 400  # did the repair
    d = app.state.domain
    away = next(o.officer_id for o in d.officers.values() if "Loha" not in o.jurisdiction_talukas)
    assert c.post(url, json={"officer_id": away}, headers=BOSS).status_code == 400
    who, tid, r = inspect(c, app, off, files=[photo(loc, 7)])
    assert r.status_code == 200, r.text
    again = c.post(f"{url}/{tid}/outcome", data={"outcome": "NOT_RESOLVED", "note": NOTE}, headers=auth(who))
    assert again.status_code == 409
    assert get(app, FieldVerification)[0].outcome == "RESOLVED"
    assert [e.stage for e in get(app, Evidence)] == ["after", "inspection"]


def test_only_one_inspection_runs_and_the_boss_cannot_answer_for_the_inspector(ctx):
    c, app = ctx
    off, _ = silent(c, app)
    who = inspector(app, off)
    r = c.post(f"{BASE}/verification/field", json={"officer_id": who}, headers=BOSS)
    assert c.post(f"{BASE}/verification/field", json={"officer_id": who}, headers=BOSS).status_code == 400
    assert c.post(f"{BASE}/verification/field/{r.json()['task_id']}/outcome", data={"outcome": "RESOLVED", "note": NOTE}, headers=BOSS).status_code == 403


def test_an_inspection_is_no_department_work(ctx):
    c, app = ctx
    off, _ = silent(c, app)
    who = inspector(app, off)
    tid = c.post(f"{BASE}/verification/field", json={"officer_id": who}, headers=BOSS).json()["task_id"]
    mine = [t for t in c.get("/api/tasks", params={"mine": True}, headers=auth(who)).json() if t["id"] == tid]
    assert mine and mine[0]["kind"] == "field_verification"
    assert c.get(BASE, headers=ANON).json()["departments"] == []
    r = c.post(f"/api/tasks/{tid}/status", json={"request_id": "request-1", "version": mine[0]["version"], "status": "IN_PROGRESS"}, headers=auth(who))
    assert r.status_code == 409
    # the citizen can still answer, and the inspection is then not needed any more
    assert c.post(f"{BASE}/confirm", json={"phone": PHONE}, headers=ANON).status_code == 200
    assert get(app, FieldVerification)[0].outcome == "NOT_NEEDED" and get(app, DepartmentTask)[0].status == "COMPLETED"
    late = c.post(f"{BASE}/verification/field/{tid}/outcome", data={"outcome": "NOT_RESOLVED", "note": NOTE}, headers=auth(who))
    assert late.status_code == 409 and cycle(app).state == "CITIZEN_CONFIRMED"


# ------------------------------------------------------------ the supervisor

def test_a_supervisor_closes_only_after_an_inspection_that_found_it_repaired(ctx):
    c, app = ctx
    off, _ = silent(c, app)
    url = f"{BASE}/verification/decide"
    assert c.post(url, json={"decision": "approve", "note": NOTE}, headers=BOSS).status_code == 409
    who, _, _ = inspect(c, app, off, "NOT_RESOLVED")
    assert c.post(url, json={"decision": "approve", "note": NOTE}, headers=BOSS).status_code == 409
    inspect(c, app, off, "RESOLVED")
    assert c.post(url, json={"decision": "approve", "note": NOTE}, headers=auth(who)).status_code == 409  # own inspection
    r = c.post(url, json={"decision": "approve", "note": NOTE}, headers=BOSS)
    assert r.status_code == 200 and r.json()["status"] == "CLOSED"
    assert any(m.template == "closed" or "clos" in m.template for m in get(app, OutboxMessage))
    recs = [x["decision"] for x in ledger(app)]
    assert "SUPERVISOR_APPROVED" in recs and any(x["actor"] == "HUMAN" for x in ledger(app))


def test_a_supervisor_gives_a_reason_for_sending_a_repair_back(ctx):
    c, app = ctx
    off, _ = silent(c, app)
    url = f"{BASE}/verification/decide"
    due = g_of(app).due_at
    assert c.post(url, json={"decision": "reject", "note": " "}, headers=BOSS).status_code == 422
    r = c.post(url, json={"decision": "reject", "note": "The hole is still there."}, headers=BOSS)
    assert r.status_code == 200 and r.json()["status"] == "REOPENED" and r.json()["cycle_state"] == "SUPERVISOR_REJECTED"
    assert g_of(app).due_at == due and len(get(app, ReworkDeadline)) == 1
    assert c.post(url, json={"decision": "reject", "note": "The hole is still there."}, headers=BOSS).status_code == 409


def test_after_a_request_for_more_evidence_the_officer_can_report_again(ctx):
    c, app = ctx
    off, loc = silent(c, app)
    r = c.post(f"{BASE}/verification/decide", json={"decision": "request_more_evidence", "note": "Show the whole road."}, headers=BOSS)
    assert r.status_code == 200 and r.json()["status"] == "IN_PROGRESS"
    assert not get(app, ReworkDeadline)
    assert any(m.recipient_ref == f"officer:{off}" and m.template == "more_evidence" for m in get(app, OutboxMessage))
    assert close(c, off, loc, [photo(loc, 5)], text="Here is the whole road, filled and rolled.").status_code == 200
    with Session(app.state.engine) as s:
        assert [x.state for x in s.exec(select(VerificationCycle).order_by(VerificationCycle.number))][0] == "SUPERSEDED"


@pytest.mark.usefixtures("supervisor_first")
def test_an_old_review_that_rejects_also_ends_the_verification(ctx):
    c, app = ctx
    off, loc = add(app)
    far = jpeg(road(1), spot=(loc.lat + 0.3, loc.lon), taken=datetime.now(timezone.utc) - timedelta(hours=1))
    c.post(f"{BASE}/closure-report", headers=auth(off), files=[("files", ("p.jpg", far, "image/jpeg"))],
           data={"officer_id": off, "action_text": "Filled the potholes with asphalt.", "lat": str(loc.lat + 0.3), "lon": str(loc.lon)})
    item = c.get("/api/review-queue", params={"kind": "closure"}).json()[0]
    c.post(f"/api/review/{item['id']}/decision", json={"decision": "reject", "note": "wrong place"}, headers=BOSS)
    assert cycle(app).state == "MORE_EVIDENCE_NEEDED"


def test_the_queue_lists_each_open_case_once_and_drops_it_when_decided(ctx):
    c, app = ctx
    silent(c, app)
    names = ("awaiting_citizen", "flagged", "insufficient", "pending_field", "unresponsive", "verification_required", "more_evidence")
    q = c.get("/api/verification/queue", headers=BOSS).json()
    assert sum(len(q[n]) for n in names) == 1 and q["unresponsive"][0]["grievance_id"] == GID
    c.post(f"{BASE}/verification/decide", json={"decision": "reject", "note": "The hole is still there."}, headers=BOSS)
    q = c.get("/api/verification/queue", headers=BOSS).json()
    assert sum(len(q[n]) for n in names) == 0 and [x["can_decide"] for x in q["disputed"]] == [False]
    assert q["officer_stats"][0]["rejected"] == 1
    assert c.get("/api/verification/queue", headers=auth("D001-O2")).status_code == 403


def test_the_panel_offers_only_officers_who_may_inspect(ctx):
    c, app = ctx
    off, _ = silent(c, app)
    v = c.get(f"{BASE}/verification", headers=BOSS).json()
    ids = [o["officer_id"] for o in v["inspectors"]]
    assert ids and off not in ids and v["can"] == ["inspect", "reject", "more_evidence"]
    assert c.get(f"{BASE}/verification", headers=auth("D001-O2")).json()["can"] == []
