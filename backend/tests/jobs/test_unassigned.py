"""A case nobody owns still has a deadline: the supervisor hears of it, and it never leaves Review unnoticed."""
import json
from datetime import timedelta

from sqlmodel import Session, select

from app.db.models import Alert, Grievance, LedgerEntry, OutboxMessage, ReviewItem
from app.jobs.clock import FakeClock
from app.jobs.watchdog import run_tick
from app.notify.channels import Notifier
from tests.api.test_case_lifecycle import NOW, _item, add, ctx  # noqa: F401


def tick(app, days):
    with Session(app.state.engine) as s:
        return run_tick(s, app.state.domain, FakeClock(NOW + timedelta(days=days)), Notifier.mock(s)).unassigned


def alerts(app):
    with Session(app.state.engine) as s:
        return [(a.checkpoint, a.tier, a.message) for a in s.exec(select(Alert).where(Alert.kind == "unassigned").order_by(Alert.id))]


def test_the_supervisor_is_told_halfway_and_again_near_the_deadline(ctx):  # noqa: F811
    c, app = ctx
    add(app)  # C001: 5 days, in review, no officer
    assert [tick(app, d) for d in (1, 2.6, 3, 4.6, 6)] == [0, 1, 0, 1, 0]
    first, late = alerts(app)
    assert first[0] == "unassigned" and "D001-O1" in first[2] and "due in" in first[2]
    assert late[0] == "unassigned_late" and late[1] == "Critical"
    with Session(app.state.engine) as s:
        assert {m.recipient_ref for m in s.exec(select(OutboxMessage))} == {"officer:D001-O1"}
        assert any(json.loads(e.record_json)["decision"] == "UNASSIGNED_ALERT" for e in s.exec(select(LedgerEntry)))
        assert s.get(Grievance, "NS-000001").officer_id is None  # it tells, it never assigns (RULE-8)


def test_a_case_already_overdue_is_raised_once(ctx):  # noqa: F811
    c, app = ctx
    add(app)
    assert [tick(app, d) for d in (9, 10)] == [1, 0]
    assert "overdue by" in alerts(app)[0][2]


def test_an_owned_case_is_not_called_unassigned(ctx):  # noqa: F811
    c, app = ctx
    add(app)
    c.patch("/api/grievances/NS-000001/assign", json={"officer_id": "D001-O5"}).raise_for_status()
    assert tick(app, 9) == 0


def test_asking_for_information_keeps_the_case_in_review_until_somebody_decides(ctx):  # noqa: F811
    c, app = ctx
    add(app)
    iid = _item(app, "supervisor")
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "request_info"}).status_code == 200
    row = c.get("/api/review-queue").json()[0]
    assert row["id"] == iid and row["state"] == "info_requested" and row["asked_by"] == "D001-O1"
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "approve", "officer_id": "D001-O5"}).status_code == 200
    assert c.get("/api/review-queue").json() == []
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "approve"}).status_code == 409


def test_assigning_settles_an_item_that_waited_for_information(ctx):  # noqa: F811
    c, app = ctx
    add(app)
    iid = _item(app, "low_confidence")
    c.post(f"/api/review/{iid}/decision", json={"decision": "request_info"})
    c.patch("/api/grievances/NS-000001/assign", json={"officer_id": "D001-O5"}).raise_for_status()
    with Session(app.state.engine) as s:
        assert s.get(ReviewItem, iid).state == "approved"
