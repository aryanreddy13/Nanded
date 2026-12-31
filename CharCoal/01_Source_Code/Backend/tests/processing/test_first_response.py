"""A person has to answer every complaint within 24 hours of its submission. If nobody does, the case goes the usual way up, once."""
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from app.core.dates import aware
from app.db.models import Alert, EscalationEvent, FirstResponse, Grievance, GrievanceStatus, OutboxMessage
from app.jobs.clock import FakeClock
from app.jobs.watchdog import run_tick
from app.notify.channels import Notifier
from tests.auth import auth
from tests.processing.test_parallel import _app, _intake, submit, sure  # noqa: F401  (a fixture)
from app.llm.schemas import AuditLLM, IntakeDraftLLM


def _audit(system, user):
    return AuditLLM(category_id="C001", department_id="D001", priority="HIGH", sensitive=False, confidence=0.95, reasoning_summary="road damage")


@pytest.fixture
def live(tmp_path):
    app = _app(tmp_path, {IntakeDraftLLM: _intake, AuditLLM: _audit})
    with staff(app) as c:
        yield c, app


def staff(app):
    from tests.auth import staff_client

    return staff_client(app)


def tick(app, gid, hours):
    with Session(app.state.engine) as s:
        at = aware(s.get(Grievance, gid).submitted_at) + timedelta(hours=hours)
        return run_tick(s, app.state.domain, FakeClock(at), Notifier.mock(s), None)


def missed(app, gid):
    with Session(app.state.engine) as s:
        return list(s.exec(select(EscalationEvent).where(EscalationEvent.grievance_id == gid, EscalationEvent.trigger == "first_response")))


def test_the_time_starts_with_the_submission_and_the_automatic_message_does_not_count(live):
    c, app = live
    gid = submit(c).json()["grievance_id"]
    g = c.get(f"/api/grievances/{gid}").json()
    assert g["status"] == "ASSIGNED"  # by the machine
    with Session(app.state.engine) as s:
        assert s.exec(select(OutboxMessage).where(OutboxMessage.grievance_id == gid, OutboxMessage.template == "citizen_registered")).one()
        row, case = s.get(FirstResponse, gid), s.get(Grievance, gid)
        assert aware(row.due_at) == aware(case.submitted_at) + timedelta(hours=24) and row.responded_at is None
    assert g["first_response"]["status"] == "waiting"


def test_seeing_or_only_clicking_is_no_answer_but_a_real_note_is(live):
    c, app = live
    gid = submit(c).json()["grievance_id"]
    me = auth(c.get(f"/api/grievances/{gid}").json()["officer_id"])
    view = lambda: c.get(f"/api/grievances/{gid}").json()["first_response"]  # noqa: E731
    assert c.post(f"/api/grievances/{gid}/acknowledge", headers=me).status_code == 200
    assert view()["status"] == "waiting"
    r = c.patch(f"/api/grievances/{gid}/status", json={"status": "IN_PROGRESS", "note": "Crew sent, repair starts tomorrow morning"}, headers=me)
    assert r.status_code == 200, r.text
    first = view()
    assert first["status"] == "answered" and first["responded_at"]
    tick(app, gid, 30)
    assert missed(app, gid) == []


def test_a_missed_answer_is_handed_up_exactly_once(live):
    c, app = live
    gid = submit(c).json()["grievance_id"]
    owner = c.get(f"/api/grievances/{gid}").json()["officer_id"]
    tick(app, gid, 23)
    assert missed(app, gid) == []
    for h in (24.1, 24.2, 30):
        tick(app, gid, h)
    (e,) = missed(app, gid)
    assert e.outcome == "moved" and (e.from_level, e.to_level) == (1, 2) and e.from_officer_id == owner
    g = c.get(f"/api/grievances/{gid}").json()
    assert g["officer_id"] == owner and e.to_officer_id == "SUPERVISOR" and g["first_response"]["status"] == "missed"
    with Session(app.state.engine) as s:
        case = s.get(Grievance, gid)
        assert aware(case.due_at) == aware(case.submitted_at) + timedelta(days=5)  # the deadline of the case never moves
        assert aware(s.get(FirstResponse, gid).due_at) == aware(case.submitted_at) + timedelta(hours=24)


def test_a_case_without_an_owner_is_brought_to_the_supervisor_once(live):
    c, app = live
    gid = submit(c).json()["grievance_id"]
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        g.officer_id, g.status, g.category_id = None, GrievanceStatus.HUMAN_REVIEW, None
        s.add(g)
        s.commit()
    for h in (25, 26):
        tick(app, gid, h)
    (e,) = missed(app, gid)
    assert e.outcome == "recorded"
    with Session(app.state.engine) as s:
        assert len(s.exec(select(Alert).where(Alert.grievance_id == gid, Alert.kind == "first_response")).all()) == 1
        assert s.get(Grievance, gid).status == GrievanceStatus.HUMAN_REVIEW  # still waits for a person; nothing was decided


def test_an_old_case_from_before_this_rule_is_left_alone(live):
    c, app = live
    gid = submit(c).json()["grievance_id"]
    with Session(app.state.engine) as s:
        s.delete(s.get(FirstResponse, gid))
        s.commit()
    tick(app, gid, 30)
    assert missed(app, gid) == [] and c.get(f"/api/grievances/{gid}").json()["first_response"] is None
