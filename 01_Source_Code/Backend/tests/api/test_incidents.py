"""Task 2.3: a human confirming a duplicate links both grievances to one incident; nothing is merged (RULE-4)."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app.config import Settings
from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
from app.db.models import DupLabel, Grievance, GrievanceStatus, Incident, ReviewItem, StatusEvent
from app.llm.fake import FakeLLM
from app.main import create_app
from tests.auth import ANON, auth, staff_client

NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
U = auth()


@pytest.fixture
def ctx(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'inc.db'}", hmac_secret="t", llm_provider="fake")
    app = create_app(settings, seed=True, llm=FakeLLM({}))
    with staff_client(app) as c:
        yield c, app


def _plain(app):
    return next(c for c in app.state.domain.categories.values() if not c.sensitive)


def add(app, gid, citizen=None, status=GrievanceStatus.ASSIGNED, score=0.4):
    cat = _plain(app)
    with Session(app.state.engine) as s:
        s.add(Grievance(id=gid, domain="district", category_id=cat.category_id, department_id=cat.responsible_department_id,
                        description="potholes", description_redacted="potholes", language="en", taluka="Loha",
                        locality="Loha Town", priority=cat.default_priority.value, priority_score=score, status=status,
                        citizen_hmac=citizen, submitted_at=NOW, due_at=NOW + timedelta(days=cat.sla_days)))
        s.add(StatusEvent(grievance_id=gid, to_status=status, actor="CITIZEN", note="submitted"))
        s.commit()


def dup_item(app, gid, related, score=0.82):
    with Session(app.state.engine) as s:
        item = ReviewItem(kind="dup", grievance_id=gid, related_id=related, reason="possible duplicate",
                          payload_json=json.dumps({"candidate_id": related, "fcaw": {"score": score}}))
        s.add(item)
        s.commit()
        return item.id


def rows(app, model):
    with Session(app.state.engine) as s:
        return s.exec(select(model)).all()


def test_confirm_links_without_merging(ctx):
    c, app = ctx
    add(app, "NS-000001", citizen="h1")
    add(app, "NS-000002", citizen="h2")
    item = dup_item(app, "NS-000002", "NS-000001")
    r = c.post(f"/api/review/{item}/decision", json={"decision": "approve", "note": "same pothole"}, headers=U)
    assert r.status_code == 200, r.text
    gs = {g.id: g for g in rows(app, Grievance)}
    assert set(gs) == {"NS-000001", "NS-000002"}                           # both records still exist
    assert gs["NS-000001"].incident_id and gs["NS-000001"].incident_id == gs["NS-000002"].incident_id
    assert gs["NS-000001"].status == gs["NS-000002"].status == GrievanceStatus.ASSIGNED  # own status kept
    events = rows(app, StatusEvent)
    assert {e.grievance_id for e in events if "incident" in e.note} == {"NS-000001", "NS-000002"}
    labels = rows(app, DupLabel)
    assert [(l.a, l.b, l.label, l.reviewer) for l in labels] == [("NS-000001", "NS-000002", True, "SUPERVISOR")]
    human = [e["record"] for e in c.get("/api/audit-logs").json() if e["record"]["actor"] == "HUMAN"]
    assert any(h["decision"] == "LINK_INCIDENT" and h["user_id"] == "SUPERVISOR" for h in human)


def test_reject_creates_negative_label_no_link(ctx):
    c, app = ctx
    add(app, "NS-000001")
    add(app, "NS-000002")
    item = dup_item(app, "NS-000002", "NS-000001")
    assert c.post(f"/api/review/{item}/decision", json={"decision": "reject"}, headers=U).status_code == 200
    assert all(g.incident_id is None for g in rows(app, Grievance))
    assert not rows(app, Incident)
    assert [l.label for l in rows(app, DupLabel)] == [False]


def test_ai_cannot_link():
    from app.config import REPO_ROOT
    from app.domain.loader import load_domain

    cat = next(c for c in load_domain("district", REPO_ROOT).categories.values() if not c.sensitive)
    d = evaluate(ProposedAction(kind=ActionKind.LINK_INCIDENT, actor="AI_SYSTEM", grievance_id="NS-1", confidence=0.99),
                 PolicyContext(category=cat, status=GrievanceStatus.ASSIGNED))
    assert not d.allowed and d.rule_id == "RULE-4"
    assert evaluate(ProposedAction(kind=ActionKind.LINK_INCIDENT, actor="HUMAN", grievance_id="NS-1"),
                    PolicyContext(category=cat, status=GrievanceStatus.ASSIGNED)).allowed


def test_third_grievance_joins_existing_incident_and_counts_distinct_citizens(ctx):
    c, app = ctx
    add(app, "NS-000001", citizen="h1")
    add(app, "NS-000002", citizen="h2")
    add(app, "NS-000003", citizen="h1")  # same citizen as NS-000001
    add(app, "NS-000004")                # anonymous
    for gid in ("NS-000002", "NS-000003", "NS-000004"):
        item = dup_item(app, gid, "NS-000001")
        assert c.post(f"/api/review/{item}/decision", json={"decision": "approve"}, headers=U).status_code == 200
    incidents = c.get("/api/incidents").json()
    assert len(incidents) == 1
    inc = incidents[0]
    assert inc["grievance_ids"] == ["NS-000001", "NS-000002", "NS-000003", "NS-000004"]
    assert inc["distinct_citizens"] == 3  # 2 distinct HMACs + 1 anonymous report (RULE-10, not 4 submissions)
    assert inc["departments"] == [_plain(app).responsible_department_id]


def test_linking_raises_priority_score_by_distinct_citizens(ctx):
    c, app = ctx
    add(app, "NS-000001", citizen="h1", score=0.1)
    add(app, "NS-000002", citizen="h2", score=0.1)
    item = dup_item(app, "NS-000002", "NS-000001")
    c.post(f"/api/review/{item}/decision", json={"decision": "approve"}, headers=U)
    assert all(g.priority_score > 0.1 for g in rows(app, Grievance))


def test_dup_decision_requires_user(ctx):
    c, app = ctx
    add(app, "NS-000001")
    add(app, "NS-000002")
    item = dup_item(app, "NS-000002", "NS-000001")
    assert c.post(f"/api/review/{item}/decision", json={"decision": "approve"}, headers=ANON).status_code == 401
    assert all(g.incident_id is None for g in rows(app, Grievance))


def test_link_raises_priority_level_not_only_score(ctx):
    """RULE-10: the level (used by queue, watchdog tier and cadence) follows the re-scored priority, never below
    the category default and never down."""
    from app.core.routing import _ORDER

    c, app = ctx
    cat = next(x for x in app.state.domain.categories.values() if not x.sensitive and x.default_priority.value != "LOW")
    with Session(app.state.engine) as s:
        for gid, h in (("NS-000011", "h1"), ("NS-000012", "h2")):
            s.add(Grievance(id=gid, domain="district", category_id=cat.category_id,
                            department_id=cat.responsible_department_id, description="x", description_redacted="x",
                            language="en", taluka="Loha", priority="LOW", priority_score=0.0,
                            status=GrievanceStatus.ASSIGNED, citizen_hmac=h, submitted_at=NOW,
                            due_at=NOW + timedelta(days=cat.sla_days)))
        s.commit()
    item = dup_item(app, "NS-000012", "NS-000011")
    assert c.post(f"/api/review/{item}/decision", json={"decision": "approve"}, headers=U).status_code == 200
    with Session(app.state.engine) as s:
        g = s.get(Grievance, "NS-000011")
        expected_floor = _ORDER.index(cat.default_priority)
        assert _ORDER.index(type(cat.default_priority)(g.priority)) >= expected_floor


def test_merged_incident_is_not_listed_empty(ctx):
    c, app = ctx
    for gid, h in (("NS-000001", "h1"), ("NS-000002", "h2"), ("NS-000003", "h3"), ("NS-000004", "h4")):
        add(app, gid, citizen=h)
    for a, b in (("NS-000002", "NS-000001"), ("NS-000004", "NS-000003"), ("NS-000003", "NS-000002")):
        assert c.post(f"/api/review/{dup_item(app, a, b)}/decision", json={"decision": "approve"},
                      headers=U).status_code == 200
    listed = c.get("/api/incidents").json()
    assert len(listed) == 1 and len(listed[0]["grievance_ids"]) == 4 and listed[0]["distinct_citizens"] == 4
    assert len(rows(app, Incident)) == 2  # the absorbed incident record is kept (nothing deleted), just not listed
