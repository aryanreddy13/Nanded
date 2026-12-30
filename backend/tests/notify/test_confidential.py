"""Supervisor and officer hear of a confidential case at once, without its contents."""
import json
import threading

import httpx
import pytest
from sqlmodel import Session, select

from app.db.models import Grievance, GrievanceStatus, LedgerEntry
from app.notify.confidential import get_confidential_mailer, notify_confidential
from app.notify.emergency import Mailer
from tests.api.test_case_lifecycle import _item, add, ctx  # noqa: F401
from tests.auth import auth


@pytest.fixture
def mail(ctx):  # noqa: F811
    c, app = ctx
    got = []
    app.state.confidential_mailer = Mailer("k", "N <a@b.dev>", {"supervisor": "boss@example.org", "officer": "officer@example.org"},
                                           httpx.MockTransport(lambda r: got.append(json.loads(r.content)) or httpx.Response(200, json={})))
    return c, app, got


def _wait():
    for t in threading.enumerate():
        if t.name == "confidential-notice":
            t.join(10)


def _sensitive(app):
    return next(k for k, v in app.state.domain.categories.items() if v.sensitive)


def test_approving_a_confidential_case_tells_both_without_what_was_said(mail):
    c, app, got = mail
    add(app, category_id=_sensitive(app))
    iid = _item(app, "sensitive")
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "approve"}).status_code == 200
    _wait()
    assert sorted(m["to"][0] for m in got) == ["boss@example.org", "officer@example.org"]
    text = json.dumps(got)
    assert "NS-000001" in text and "Due:" in text
    for secret in ("Pothole", "bus stand", "Loha", "98765"):
        assert secret not in text
    with Session(app.state.engine) as s:
        assert [1 for e in s.exec(select(LedgerEntry)) if json.loads(e.record_json)["decision"] == "NOTICE_SENT"] == [1]


def test_reassigning_tells_them_again_and_an_ordinary_case_tells_nobody(mail):
    c, app, got = mail
    add(app)
    assert c.patch("/api/grievances/NS-000001/assign", json={"department_id": "D002", "category_id": "C003"}).status_code == 200
    _wait()
    assert got == []
    cid = _sensitive(app)
    add(app, category_id=cid, gid="NS-000002")
    who = app.state.domain.categories[cid].responsible_department_id
    assert c.patch("/api/grievances/NS-000002/assign", json={"department_id": who}).status_code == 200
    _wait()
    assert len(got) == 2 and all("assigned" in m["subject"] for m in got)


def test_filing_an_emergency_says_urgent_and_a_dead_mail_service_harms_nothing(mail):
    c, app, got = mail
    add(app, category_id=_sensitive(app))
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000001")
        g.emergency = True
        s.add(g)
        s.commit()
        notify_confidential(app, g, "filed")
        _wait()
        assert got[0]["subject"].startswith("URGENT") and "filed" in got[0]["subject"]
        app.state.confidential_mailer = Mailer("k", "N <a@b.dev>", {"officer": "o@example.org"}, httpx.MockTransport(lambda r: httpx.Response(500)))
        notify_confidential(app, g, "filed")
        _wait()
        assert s.get(Grievance, "NS-000001").status == GrievanceStatus.HUMAN_REVIEW
        assert any(json.loads(e.record_json)["decision"] == "NOTICE_FAILED" for e in s.exec(select(LedgerEntry)))


def test_addresses_come_from_the_settings_only(ctx):  # noqa: F811
    st = ctx[1].state.settings
    assert get_confidential_mailer(st) is None
    on = st.model_copy(update={"resend_api_key": "k", "supervisor_email": "a@b.org", "officer_email": "x@demo.invalid"})
    assert get_confidential_mailer(on).to == {"supervisor": "a@b.org"}


@pytest.fixture
def phone(ctx):  # noqa: F811
    from app.notify.pager import Pager

    c, app = ctx
    calls, answers = [], [202]
    app.state.pager = Pager("R" * 32, httpx.MockTransport(lambda r: calls.append(json.loads(r.content)) or httpx.Response(answers[min(len(calls), len(answers)) - 1], json={})))
    return c, app, calls, answers


def test_filing_a_confidential_case_rings_the_supervisor_and_accepting_it_stops_the_phone(phone):
    c, app, calls, _ = phone
    d = c.post("/api/intake/draft", json={"session_id": "p", "text": "I am being harassed by staff in Loha", "language": "en"}).json()
    from app.db.models import Draft
    with Session(app.state.engine) as s:
        row = s.get(Draft, d["draft_id"])
        p = json.loads(row.payload_json)
        cid = _sensitive(app)
        p |= {"category_suggestion": {"category_id": cid, "label": "x", "confidence": 0.9}, "ready_to_confirm": True, "location": {**p["location"], "taluka": "Loha"}}
        row.payload_json = json.dumps(p)
        s.add(row)
        s.commit()
    gid = c.post("/api/grievances", json={"draft_id": d["draft_id"], "confirm": True}).json()["grievance_id"]
    _wait()
    first = calls[0]
    assert first["event_action"] == "trigger" and first["routing_key"] == "R" * 32 and first["payload"]["severity"] == "critical"
    assert gid in first["payload"]["summary"] and first["dedup_key"].endswith(gid)
    assert "harass" not in json.dumps(first).lower() and "Loha" not in json.dumps(first)
    who = app.state.domain.categories[cid].responsible_department_id
    assert c.post(f"/api/grievances/{gid}/accept", json={}, headers=auth(who)).status_code == 200
    _wait()
    assert calls[-1]["event_action"] == "acknowledge" and calls[-1]["dedup_key"] == first["dedup_key"] and len(calls) == 2


def test_an_ordinary_case_never_rings(phone):
    c, app, calls, _ = phone
    add(app)
    c.patch("/api/grievances/NS-000001/assign", json={"department_id": "D002", "category_id": "C003"})
    _wait()
    assert calls == []


@pytest.mark.parametrize("answers,tries,decision", [([500, 202], 2, "PAGE_SENT"), ([500, 500], 2, "PAGE_FAILED"), ([400], 1, "PAGE_FAILED")])
def test_a_call_that_fails_is_tried_again_and_recorded(phone, answers, tries, decision):
    c, app, calls, answer = phone
    answer[:] = answers
    add(app, category_id=_sensitive(app))
    with Session(app.state.engine) as s:
        notify_confidential(app, s.get(Grievance, "NS-000001"), "filed")
        _wait()
        assert len(calls) == tries and len({x["dedup_key"] for x in calls}) == 1
        assert [json.loads(e.record_json)["decision"] for e in s.exec(select(LedgerEntry))][-1] == decision


def test_no_key_means_no_pager(ctx):  # noqa: F811
    from app.notify.pager import get_pager

    st = ctx[1].state.settings
    assert get_pager(st) is None and get_pager(st.model_copy(update={"pagerduty_routing_key": "  "})) is None
    assert get_pager(st.model_copy(update={"pagerduty_routing_key": "k"})) is not None
