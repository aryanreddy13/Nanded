"""Tasks 3.3/3.4/3.6: closure report -> verification -> provisional close or human review; confirm, dispute -> reopen;
silence never closes; random audits are deterministic."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.core.closure_flow import audit_selected
from app.db.models import (
    ClosureReport, Evidence, Grievance, GrievanceStatus, LedgerEntry, OutboxMessage, ReviewItem, StatusEvent,
)
from app.jobs.clock import FakeClock
from app.jobs.watchdog import run_tick
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import ClosureConsistencyLLM
from app.notify.channels import Notifier
from app.privacy.identity import hmac_identity
from tests.auth import ANON, auth, staff_client

PHONE = "9876543210"
GOOD = ClosureConsistencyLLM(addresses_complaint=True, paperwork_only=False, confidence=0.9,
                             reasoning_summary="the pothole was filled")
PNG = b"\x89PNG\r\n\x1a\nfake-photo-bytes-1"


def _app(tmp_path, llm=None):
    from app.main import create_app

    s = Settings(database_url=f"sqlite:///{tmp_path / 'c.db'}", hmac_secret="t", llm_provider="fake",
                 evidence_dir=tmp_path / "evidence")
    return create_app(s, seed=True, llm=llm or FakeLLM({ClosureConsistencyLLM: [GOOD]}))


@pytest.fixture
def ctx(tmp_path):
    app = _app(tmp_path)
    with staff_client(app) as c:
        yield c, app


def add(app, gid="NS-000001", sensitive=False, days_ago=3, status=GrievanceStatus.IN_PROGRESS, token_hash=None):
    d = app.state.domain
    cat = next(x for x in d.categories.values() if x.sensitive == sensitive and (sensitive or x.auto_resolution_allowed))
    loc = next(l for l in d.localities if l.taluka == "Loha")
    officer = next(o for o in sorted(d.officers.values(), key=lambda o: o.officer_id)
                   if o.department_id == cat.responsible_department_id and "Loha" in o.jurisdiction_talukas)
    at = datetime.now(timezone.utc) - timedelta(days=days_ago)
    with Session(app.state.engine) as s:
        s.add(Grievance(id=gid, domain="district", category_id=cat.category_id,
                        department_id=cat.responsible_department_id, officer_id=officer.officer_id,
                        description="potholes", description_redacted="potholes", english_text="Big potholes",
                        language="en", taluka="Loha", locality=loc.locality, priority="MEDIUM", status=status,
                        sensitive=sensitive, citizen_hmac=None if sensitive else hmac_identity(PHONE, "t"),
                        shield_token_hash=token_hash, submitted_at=at, due_at=at + timedelta(days=cat.sla_days)))
        s.commit()
    return officer.officer_id, loc


def report(c, gid, officer, loc, *, dlat=0.0, text="Filled the potholes with asphalt and rolled the road.", data=PNG,
           taken=None, headers=None):
    form = {"officer_id": officer, "action_text": text, "lat": str(loc.lat + dlat), "lon": str(loc.lon),
            "taken_at": (taken or datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()}
    files = [("files", ("after.png", data, "image/png"))] if data else []
    return c.post(f"/api/grievances/{gid}/closure-report", data=form, files=files,
                  headers=headers or auth(officer))


def get(app, model, **where):
    with Session(app.state.engine) as s:
        q = select(model)
        for k, v in where.items():
            q = q.where(getattr(model, k) == v)
        return s.exec(q).all()


def g_of(app, gid="NS-000001"):
    with Session(app.state.engine) as s:
        return s.get(Grievance, gid)


def ledger(app):
    return [json.loads(e.record_json) for e in get(app, LedgerEntry)]


@pytest.mark.usefixtures("supervisor_first")
def test_low_risk_provisional_close(ctx, tmp_path):
    c, app = ctx
    off, loc = add(app)
    r = report(c, "NS-000001", off, loc)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["outcome"] == "provisionally_closed" and body["closure_risk"]["label"] == "recommendation"
    assert body["closure_risk"]["tier"] in ("Low", "Medium")
    assert g_of(app).status == GrievanceStatus.PROVISIONALLY_CLOSED
    ev = get(app, Evidence)
    assert len(ev) == 1 and ev[0].sha256 == hashlib.sha256(PNG).hexdigest()
    assert (tmp_path / "evidence" / "NS-000001").is_dir()
    assert any(m.recipient_ref.startswith("citizen:") and m.template == "closure_confirm" for m in get(app, OutboxMessage))
    recs = ledger(app)
    assert any(x["actor"] == "HUMAN" and x["decision"] == "CLOSURE_REPORT" and ev[0].sha256[:12] in (x.get("note") or "")
               for x in recs)
    assert any(x["actor"] == "AI_SYSTEM" and x["decision"] == "PROVISIONAL_CLOSE" for x in recs)


@pytest.mark.usefixtures("supervisor_first")
def test_high_risk_goes_to_human(ctx):
    c, app = ctx
    off, loc = add(app)
    r = report(c, "NS-000001", off, loc, dlat=0.135)  # ~15 km away
    assert r.status_code == 200 and r.json()["outcome"] == "human_verification"
    assert g_of(app).status == GrievanceStatus.IN_PROGRESS
    items = get(app, ReviewItem, kind="closure")
    assert len(items) == 1 and "RULE-CLOSE-EVIDENCE" in items[0].reason and "geo_mismatch" in items[0].reason


@pytest.mark.usefixtures("supervisor_first")
def test_paperwork_only_goes_to_human(ctx):
    c, app = ctx
    off, loc = add(app)
    r = report(c, "NS-000001", off, loc, text="Forwarded to the contractor, task created.")
    assert r.json()["outcome"] == "human_verification" and "paperwork_only" in r.json()["red_flags"]


def test_sensitive_never_provisionally_closed_even_low_risk(ctx):
    c, app = ctx
    off, loc = add(app, sensitive=True)
    r = report(c, "NS-000001", off, loc)
    assert r.json()["outcome"] == "human_verification" and g_of(app).status == GrievanceStatus.IN_PROGRESS
    assert "RULE-1" in get(app, ReviewItem, kind="closure")[0].reason


@pytest.mark.usefixtures("supervisor_first")
def test_llm_failure_goes_to_human(tmp_path):
    app = _app(tmp_path, llm=FakeLLM(raise_error=LLMError("down")))
    with staff_client(app) as c:
        off, loc = add(app)
        r = report(c, "NS-000001", off, loc)
        assert r.json()["outcome"] == "human_verification" and "RULE-12" in get(app, ReviewItem, kind="closure")[0].reason


def test_only_the_assigned_officer_reports(ctx):
    c, app = ctx
    off, loc = add(app)
    other = next(o for o in app.state.domain.officers if o != off)
    assert report(c, "NS-000001", other, loc).status_code == 403
    assert report(c, "NS-000001", off, loc, headers=auth(other)).status_code == 403  # cannot name someone else
    assert c.post("/api/grievances/NS-000001/closure-report", data={"officer_id": "x", "action_text": "done done"},
                  headers=ANON).status_code == 401


def test_assigned_case_moves_through_in_progress(ctx):
    c, app = ctx
    off, loc = add(app, status=GrievanceStatus.ASSIGNED)
    report(c, "NS-000001", off, loc)
    path = [e.to_status for e in get(app, StatusEvent, grievance_id="NS-000001")]
    assert path[-2:] == [GrievanceStatus.IN_PROGRESS, GrievanceStatus.PROVISIONALLY_CLOSED]


def test_confirm_closes_with_phone(ctx):
    c, app = ctx
    off, loc = add(app)
    report(c, "NS-000001", off, loc)
    assert c.post("/api/grievances/NS-000001/confirm", json={"phone": "9000000000"}).status_code == 403
    r = c.post("/api/grievances/NS-000001/confirm", json={"phone": PHONE, "feedback": "Satisfied"})
    assert r.status_code == 200 and r.json()["status"] == "CLOSED"
    g = g_of(app)
    assert g.status == GrievanceStatus.CLOSED and g.closed_at is not None
    confirm_entry = next(r for r in reversed(ledger(app)) if r["actor"] == "HUMAN")
    assert confirm_entry["decision"] == "CITIZEN_CONFIRM" and confirm_entry["user_id"].startswith("citizen:")


def test_dispute_reopens_one_level_higher_with_priority_bump(ctx):
    c, app = ctx
    off, loc = add(app)
    report(c, "NS-000001", off, loc)
    before = g_of(app)
    r = c.post("/api/grievances/NS-000001/dispute", json={"phone": PHONE, "reason": "the potholes are still there"})
    assert r.status_code == 200, r.text
    g = g_of(app)
    assert g.status == GrievanceStatus.REOPENED and (off, g.officer_id) == ("D001-O1", "D001-S1") and g.priority == "HIGH"
    assert g.due_at == before.due_at and g.rework_due_at is not None and g.closed_at is None  # the original deadline stays
    assert len(get(app, ClosureReport)) == 1  # kept
    assert any(r["decision"] == "DISPUTE_REOPEN" for r in ledger(app))
    assert c.post("/api/grievances/NS-000001/confirm", json={"phone": PHONE}).status_code == 409


@pytest.mark.usefixtures("supervisor_first")
def test_dispute_while_pending_human_verification_reopens(ctx):
    c, app = ctx
    off, loc = add(app)
    report(c, "NS-000001", off, loc, dlat=0.135)
    r = c.post("/api/grievances/NS-000001/dispute", json={"phone": PHONE, "reason": "nothing was done here"})
    assert r.status_code == 200 and g_of(app).status == GrievanceStatus.REOPENED
    assert get(app, ReviewItem, kind="closure")[0].state == "rejected"


def test_dispute_needs_a_claimed_closure(ctx):
    c, app = ctx
    add(app)
    assert c.post("/api/grievances/NS-000001/dispute", json={"phone": PHONE, "reason": "x y z"}).status_code == 409


@pytest.mark.usefixtures("supervisor_first")
def test_shield_case_code_confirms(ctx):
    c, app = ctx
    token = "case-code-123"
    off, loc = add(app, sensitive=True, token_hash=hashlib.sha256(token.encode()).hexdigest())
    report(c, "NS-000001", off, loc)
    item = get(app, ReviewItem, kind="closure")[0]
    r = c.post(f"/api/review/{item.id}/decision", json={"decision": "approve", "note": "verified on site"},
               headers=auth())
    assert r.status_code == 200 and g_of(app).status == GrievanceStatus.PROVISIONALLY_CLOSED
    assert c.post("/api/grievances/NS-000001/confirm", json={"case_token": "wrong"}).status_code == 403
    assert c.post("/api/grievances/NS-000001/confirm", json={"case_token": token}).status_code == 200


@pytest.mark.usefixtures("supervisor_first")
def test_closure_review_reject_keeps_case_open(ctx):
    c, app = ctx
    off, loc = add(app)
    report(c, "NS-000001", off, loc, dlat=0.135)
    item = get(app, ReviewItem, kind="closure")[0]
    assert c.post(f"/api/review/{item.id}/decision", json={"decision": "reject", "note": "photo is elsewhere"},
                  headers=auth()).status_code == 200
    assert g_of(app).status == GrievanceStatus.IN_PROGRESS


@pytest.mark.usefixtures("supervisor_first")
def test_closure_verification_needs_a_different_supervisor(ctx):
    c, app = ctx
    off, loc = add(app)
    report(c, "NS-000001", off, loc, dlat=0.135)
    with Session(app.state.engine) as s:  # the case now belongs to a supervisor
        g = s.get(Grievance, "NS-000001")
        g.officer_id = "D001-O1"
        s.add(g)
        s.commit()
    url = f"/api/review/{get(app, ReviewItem, kind='closure')[0].id}/decision"
    assert c.post(url, json={"decision": "approve"}, headers=auth("D001-O2")).status_code == 403
    assert c.post(url, json={"decision": "approve"}, headers=auth("D001-O1")).status_code == 403
    assert g_of(app).status == GrievanceStatus.IN_PROGRESS
    assert c.post(url, json={"decision": "approve"}, headers=auth("D002-O1")).status_code == 200


def test_finalise_after_window(ctx):
    c, app = ctx
    off, loc = add(app)
    report(c, "NS-000001", off, loc)
    hours = app.state.domain.dispute_window_hours
    with Session(app.state.engine) as s:
        run_tick(s, app.state.domain, FakeClock(datetime.now(timezone.utc) + timedelta(hours=hours - 1)),
                         Notifier.mock(s))
        assert s.get(Grievance, "NS-000001").status == GrievanceStatus.PROVISIONALLY_CLOSED
        run_tick(s, app.state.domain, FakeClock(datetime.now(timezone.utc) + timedelta(hours=hours + 1)),
                        Notifier.mock(s))
        # Extension 04: citizen silence NEVER closes a grievance with a verification cycle
        assert s.get(Grievance, "NS-000001").status == GrievanceStatus.PROVISIONALLY_CLOSED
    assert not any(x["decision"] == "FINALISE_CLOSE" for x in ledger(app))


def test_audit_sampling_deterministic():
    ids = [f"NS-{i:06d}" for i in range(1, 2001)]
    picked = [i for i in ids if audit_selected(i, 0.10)]
    assert picked == [i for i in ids if audit_selected(i, 0.10)]
    assert 0.07 < len(picked) / len(ids) < 0.13
    assert not any(audit_selected(i, 0.0) for i in ids)


@pytest.mark.usefixtures("supervisor_first")
def test_resaved_photo_from_another_case_is_flagged(ctx):
    import numpy as np

    from app.core.models.evidence import encode_png

    c, app = ctx
    off, loc = add(app, "NS-000001")
    add(app, "NS-000002")
    y, x = np.mgrid[0:48, 0:64]
    photo = ((x * 3 + y * 2) % 256).astype(np.uint8)
    photo[10:30, 20:40] = 30
    assert report(c, "NS-000001", off, loc, data=encode_png(photo)).json()["outcome"] == "provisionally_closed"
    resaved = encode_png(np.clip(photo.astype(int) + 8, 0, 255).astype(np.uint8)[::2, ::2])
    r = report(c, "NS-000002", off, loc, data=resaved).json()
    assert r["outcome"] == "human_verification" and "reused_evidence" in r["red_flags"]
    assert r["reused"][0]["grievance_id"] == "NS-000001" and r["reused"][0]["kind"] == "near"
    assert all(e.phash for e in get(app, Evidence))


def test_officer_reliability_never_leaves_the_server(ctx):
    """RULE-8 / Task 3.5: the reliability input to closure_risk is withheld from every response, review payload and
    ledger entry; only the closure risk itself is shown."""
    c, app = ctx
    off, loc = add(app)
    r = report(c, "NS-000001", off, loc, dlat=0.135)
    assert "officer_reliability" not in r.text and r.json()["closure_risk"]["withheld_signals"] == 1
    assert "officer_reliability" not in c.get("/api/review-queue").text
    assert "officer_reliability" not in c.get("/api/audit-logs").text
    assert "reliability" not in c.get("/api/grievances/NS-000001").text


def test_fcaw_endpoint_serves_all_case_scores_from_one_cache(ctx):
    c, app = ctx
    off, loc = add(app)
    report(c, "NS-000001", off, loc)
    r = c.get("/api/grievances/NS-000001/fcaw")
    assert r.status_code == 200
    body = r.json()
    assert body["priority"]["label"] == "recommendation" and body["closure_risk"]["tier"] in ("Low", "Medium")
    assert "officer_reliability" not in r.text and body["closure_risk"]["withheld_signals"] == 1
    assert body["computed_signals"] >= 4 and body["recomputed_signals"] == 0
    assert c.get("/api/grievances/NS-404/fcaw").status_code == 404


def test_finalise_skips_categories_without_automatic_resolution(ctx):
    """A human may approve a provisional close in such a category; the watchdog must not finalise it."""
    c, app = ctx
    d = app.state.domain
    off, loc = add(app)
    with Session(app.state.engine) as s:
        cid = s.get(Grievance, "NS-000001").category_id
    manual = d.categories[cid].model_copy(update={"auto_resolution_allowed": False})
    d.categories[cid] = manual  # the CSV may have none; config-driven, so build one
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.status, g.category_id = GrievanceStatus.PROVISIONALLY_CLOSED, manual.category_id
        s.add(g)
        s.add(StatusEvent(grievance_id=g.id, from_status=GrievanceStatus.IN_PROGRESS,
                          to_status=GrievanceStatus.PROVISIONALLY_CLOSED, actor="HUMAN", note="approved",
                          at=datetime.now(timezone.utc) - timedelta(hours=1)))
        s.commit()
        far = FakeClock(datetime.now(timezone.utc) + timedelta(hours=d.dispute_window_hours + 5))
        run_tick(s, d, far, Notifier.mock(s))
        assert s.get(Grievance, "NS-000001").status == GrievanceStatus.PROVISIONALLY_CLOSED


def test_confirm_uses_app_clock_and_redacts_feedback(ctx):
    c, app = ctx
    off, loc = add(app)
    report(c, "NS-000001", off, loc)
    app.state.clock = FakeClock(datetime(2027, 1, 5, 9, tzinfo=timezone.utc))
    r = c.post("/api/grievances/NS-000001/confirm", json={"phone": PHONE, "feedback": "ok call 9876543210"})
    assert r.status_code == 200
    assert g_of(app).closed_at.replace(tzinfo=timezone.utc) == datetime(2027, 1, 5, 9, tzinfo=timezone.utc)
    assert "9876543210" not in json.dumps(ledger(app))


# ---- photo check of closure evidence (teammate's image model)


def _roads_case(app):
    """A pothole case: the first category that a pothole photo maps to."""
    from app.vision.categories import load_photo_categories

    cid = load_photo_categories(app.state.domain, app.state.settings.repo_root).classes["pothole"][0]
    off, loc = add(app)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.category_id = cid
        s.add(g)
        s.commit()
    return off, loc


def _closure_with(ctx, vision):
    c, app = ctx
    off, loc = _roads_case(app)
    app.state.vision = vision
    return report(c, "NS-000001", off, loc).json(), app


@pytest.mark.usefixtures("supervisor_first")
def test_after_photo_that_still_shows_the_problem_goes_to_a_senior(ctx):
    from tests.vision.fakes import FakeVision

    b, app = _closure_with(ctx, FakeVision(("pothole", 0.88)))
    assert b["outcome"] == "human_verification" and "photo_shows_problem" in b["red_flags"]
    assert b["photo_check"] == {"checked": 1, "failed": 0, "still_shows": "pothole", "confidence": 0.88,
                                "label": "recommendation"}
    assert g_of(app).status == GrievanceStatus.IN_PROGRESS
    assert any(x["tool"] == "photo_check" and x["actor"] == "AI_SYSTEM" and x["model"] == "fake-vision" for x in ledger(app))


@pytest.mark.parametrize("pairs,clear", [((("pothole", 0.5),), True), ((("fallen_tree", 0.95),), True), ((), False)])
def test_unsure_other_or_clean_photo_does_not_block(ctx, pairs, clear):
    from tests.vision.fakes import FakeVision

    b, _ = _closure_with(ctx, FakeVision(*pairs, clear=clear))
    assert b["outcome"] == "provisionally_closed" and b["photo_check"]["still_shows"] is None


@pytest.mark.usefixtures("supervisor_first")
def test_failed_photo_check_goes_to_a_human(ctx):
    from app.vision.base import VisionError
    from tests.vision.fakes import FakeVision

    b, _ = _closure_with(ctx, FakeVision(error=VisionError("down")))
    assert b["outcome"] == "human_verification" and "photo_check_failed" in b["red_flags"]


def test_sensitive_evidence_is_never_analysed(ctx):
    from tests.vision.fakes import FakeVision

    c, app = ctx
    off, loc = add(app, sensitive=True)
    app.state.vision = FakeVision(("pothole", 0.9))
    b = report(c, "NS-000001", off, loc).json()
    assert b["photo_check"] is None and app.state.vision.calls == 0


def test_the_same_report_is_never_filed_twice(ctx):
    c, app = ctx
    officer, loc = add(app, sensitive=True)
    note = "Patient treated at the district hospital."
    assert report(c, "NS-000001", officer, loc, text=note).status_code == 200
    r = report(c, "NS-000001", officer, loc, text="Another note while the first one waits.")
    assert r.status_code == 409 and "waiting" in r.json()["detail"]
    item = get(app, ReviewItem, kind="closure")[0]
    boss = "D001-O1" if officer != "D001-O1" else "D002-O1"
    assert c.post(f"/api/review/{item.id}/decision", json={"decision": "reject", "note": "photo unclear"}, headers=auth(boss)).status_code == 200
    same = report(c, "NS-000001", officer, loc, text=f"  {note.upper()} ", taken=datetime.now(timezone.utc))
    assert same.status_code == 409 and "already submitted" in same.json()["detail"]
    assert report(c, "NS-000001", officer, loc, text=note, data=PNG + b"new photo").status_code == 200
    assert len(get(app, ClosureReport)) == 2 and len(get(app, ReviewItem, kind="closure", state="open")) == 1


def test_the_database_refuses_a_second_copy_that_arrives_at_the_same_moment(ctx, monkeypatch):
    c, app = ctx
    officer, loc = add(app, sensitive=True)
    monkeypatch.setattr("app.core.closure_flow.open_closure_items", lambda *a, **k: [])  # both passed the first check
    assert report(c, "NS-000001", officer, loc).status_code == 200
    assert report(c, "NS-000001", officer, loc).status_code == 409
    assert len(get(app, ClosureReport)) == len(get(app, Evidence)) == 1


def test_a_supervisor_reads_the_report_and_sees_its_photo(ctx):
    c, app = ctx
    officer, loc = add(app, sensitive=True)
    report(c, "NS-000001", officer, loc, text="Patient treated at the district hospital.")
    seen = c.get("/api/grievances/NS-000001/closure-reports").json()
    assert seen["waiting"] is True and seen["reports"][0]["action_text"].startswith("Patient treated")
    file = seen["reports"][0]["files"][0]
    assert file["has_location"] and "lat" not in file  # sensitive case: no exact position
    url = f"/api/grievances/NS-000001/evidence/{file['id']}"
    got = c.get(url)
    assert got.content == PNG and got.headers["content-type"] == "image/png"
    stranger = next(o.officer_id for o in app.state.domain.officers.values() if o.level == 1 and o.officer_id != officer)
    assert c.get("/api/grievances/NS-000001/closure-reports", headers=auth(stranger)).json()["reports"] == []
    assert c.get(url, headers=auth(stranger)).status_code == 404
    assert c.get(url, headers=ANON).status_code == 401


def test_a_better_report_answers_a_request_for_information(ctx):
    c, app = ctx
    officer, loc = add(app, sensitive=True)
    report(c, "NS-000001", officer, loc)
    item = get(app, ReviewItem, kind="closure")[0]
    boss = "D001-O1" if officer != "D001-O1" else "D002-O1"
    assert c.post(f"/api/review/{item.id}/decision", json={"decision": "request_info"}, headers=auth(boss)).status_code == 200
    assert report(c, "NS-000001", officer, loc, text="Added a clearer photo of the finished work.", data=PNG + b"2").status_code == 200
    rows = c.get("/api/review-queue?kind=closure").json()
    assert len(rows) == 1 and rows[0]["state"] == "open" and rows[0]["id"] != item.id
