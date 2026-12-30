"""A citizen may keep their details anonymous. No officer sees them until that officer asks, with a reason that stays on record."""
import json

import pytest
from sqlmodel import Session, select

from app.core.hotspots_ext06 import analyze_hotspots
from app.db.models import CitizenPhoto, ClosureReport, Evidence, Grievance, GrievanceStatus, LedgerEntry, OutboxMessage
from app.notify import case_report, report_page
from app.privacy.identity import hmac_identity
from tests.api.test_case_lifecycle import NOW, add, ctx, get  # noqa: F401
from tests.api.test_review_fixes import draft, make  # noqa: F401
from tests.auth import ANON, auth

G, ME, OTHER, BOSS, BOSS2 = "NS-000001", "D001-O2", "D001-O4", "D001-O1", "D002-O1"
SECRET = "9876543210"


@pytest.fixture
def case(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.IN_PROGRESS, officer=ME)
    with Session(app.state.engine) as s:
        g = s.get(Grievance, G)
        g.anonymous, g.citizen_hmac, g.lat, g.lon = True, hmac_identity(SECRET, "t"), 19.123456, 77.654321
        s.add(g)
        s.add(CitizenPhoto(id="p1", session_id="x", grievance_id=G, lat=19.123456, lon=77.654321, captured_at=NOW))
        s.commit()
    return c, app


def seen(c, who):
    d, p = c.get(f"/api/grievances/{G}", headers=auth(who)).json(), c.get(f"/api/grievances/{G}/photos", headers=auth(who)).json()
    return SECRET in d["description"], "lat" in p[0], d["anonymous"], d["details_requested"]


def ask(c, who, reason="I have to reach the house"):
    return c.post(f"/api/grievances/{G}/details-request", json={"reason": reason}, headers=auth(who))


def test_nobody_sees_the_details_until_they_ask_and_then_only_they_do(case):
    c, app = case
    for who in (BOSS, BOSS2, ME):
        assert seen(c, who) == (False, False, True, False)
    assert "Pothole" in c.get(f"/api/grievances/{G}", headers=auth(ME)).json()["description"]  # the problem itself stays readable
    assert ask(c, BOSS).status_code == 200
    assert seen(c, BOSS) == (True, True, True, True)
    assert seen(c, BOSS2) == (False, False, True, False) and seen(c, ME) == (False, False, True, False)  # each one for themselves
    assert ask(c, ME).status_code == 200 and seen(c, ME)[0]


def test_asking_needs_a_reason_and_the_case_and_is_recorded_once_for_the_citizen_to_see(case):
    c, app = case
    assert ask(c, BOSS, "  ").status_code == 422
    assert ask(c, OTHER).status_code == 403  # not their case
    assert c.post(f"/api/grievances/{G}/details-request", json={"reason": "let me see"}, headers=ANON).status_code == 401
    assert ask(c, BOSS).status_code == ask(c, BOSS).status_code == 200
    with Session(app.state.engine) as s:
        log = [json.loads(e.record_json) for e in s.exec(select(LedgerEntry))]
        assert [(e["actor"], e["user_id"], e["note"]) for e in log if e["decision"] == "DETAILS_REQUESTED"] == [("HUMAN", BOSS, "I have to reach the house")]
        assert [m.template for m in s.exec(select(OutboxMessage)) if m.recipient_ref.startswith("citizen:")] == ["details_requested"]
    said = [h["note"] for h in c.get(f"/api/grievances/{G}", headers=ANON).json()["history"]]
    assert any(BOSS in n and "reach the house" in n for n in said)


def test_an_ordinary_case_is_as_before_and_has_nothing_to_ask_for(ctx):  # noqa: F811
    c, app = ctx
    add(app, status=GrievanceStatus.IN_PROGRESS, officer=ME)
    d = c.get(f"/api/grievances/{G}", headers=auth(BOSS)).json()
    assert SECRET in d["description"] and d["anonymous"] is False
    assert ask(c, BOSS).status_code == 409


def test_the_final_report_keeps_the_details_out(case):
    c, app = case
    with Session(app.state.engine) as s:
        g = s.get(Grievance, G)
        g.status, g.closed_at = GrievanceStatus.CLOSED, NOW
        s.add(ClosureReport(id=1, grievance_id=G, officer_id=ME, action_text="Patched the road", created_at=NOW))
        s.add(Evidence(report_id=1, grievance_id=G, officer_id=ME, sha256="1" * 64, lat=19.123456, lon=77.654321))
        s.add(g)
        s.commit()
        text, page = report_page.page(s, app.state.domain, g, [])
        _, parts = case_report.build(s, app.state.domain, g)
    for body in (text, page, json.dumps(parts)):
        assert SECRET not in body and "19.1234" not in body and "nonymous" in body


def test_the_citizen_chooses_it_when_filing(make):  # noqa: F811
    c, app = make()
    d = draft(c)["draft_id"]
    r = c.post("/api/grievances", json={"draft_id": d, "confirm": True, "phone": SECRET, "anonymous": True}, headers=ANON)
    assert r.status_code == 201, r.text
    g = get(app, r.json()["grievance_id"])
    assert g.anonymous and g.citizen_hmac and not g.identity_hiding  # still theirs to follow and to close


def test_a_hotspot_does_not_give_away_the_position(case):
    c, app = case
    with Session(app.state.engine) as s:
        spots = analyze_hotspots(s, app.state.domain, now=NOW)
    assert [h["grievance_ids"] for h in spots] == [[G]] and spots[0]["lat"] is None and spots[0]["lon"] is None
