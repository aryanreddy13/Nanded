"""The adaptive priority: configured weights, 0 to 100, every calculation kept, never quietly lower."""
import json

import pytest
from pydantic import ValidationError
from sqlmodel import Session

from app.core import priority
from app.db.models import DepartmentTask, Grievance
from app.domain.models import AdaptivePriorityConfig
from tests.auth import auth
from tests.escalation.helpers import GID, START, case, dispute, leak, repaired, scores, standing, tick


def score_of(app, gid=GID, **change):
    with Session(app.state.engine) as s:
        g = s.get(Grievance, gid)
        for k, v in change.items():
            setattr(g, k, v)
        with s.no_autoflush:
            return priority.assess(s, app.state.domain, g, app.state.clock.now())


def test_the_score_is_the_weighted_sum_of_its_parts(live):
    _, app = live
    leak(app)
    a = score_of(app)
    w = app.state.domain.adaptive_priority.weights.model_dump()
    assert set(a.components) == set(w) and abs(sum(w.values()) - 1) < 1e-9
    assert a.score == pytest.approx(sum(w[k] * a.components[k] for k in w), abs=0.01)
    assert w == {"sla_violation": .25, "severity": .20, "public_impact": .15, "disputes": .10, "recurrence": .10, "hotspot": .10, "dependency_delay": .05, "escalations": .05}


def test_other_weights_change_the_score_and_wrong_ones_are_refused(live):
    _, app = live
    leak(app)
    a = score_of(app)
    only = AdaptivePriorityConfig(weights={**{k: 0 for k in a.components}, "severity": 1})
    app.state.domain = app.state.domain.model_copy(update={"adaptive_priority": only})
    assert score_of(app).score == a.components["severity"]
    with pytest.raises(ValidationError):
        AdaptivePriorityConfig(weights={"severity": 0.9})


def test_severity_and_public_impact_count(live):
    _, app = live
    leak(app)
    leak(app, "NND-2026-000701", category_id="C016", officer="D008-O2", priority="LOW", locality="Elsewhere")
    assert score_of(app).components["severity"] > score_of(app, "NND-2026-000701").components["severity"]
    assert score_of(app, description_redacted="Leak beside the hospital").components["public_impact"] > score_of(app).components["public_impact"]


def test_it_rises_with_every_violation_and_with_the_time_overdue(live):
    c, app = live
    leak(app)
    repaired(app)
    dispute(c)
    a = scores(app)[-1]
    tick(app, 49)
    b = scores(app)[-1]
    tick(app, 25)
    d = scores(app)[-1]
    assert a.score < b.score < d.score <= 100
    part = lambda e: json.loads(e.components_json)["sla_violation"]  # noqa: E731
    assert part(a) == 0 and 0 < part(b) < part(d)
    assert [e.previous_score for e in scores(app)][1:] == [e.score for e in scores(app)][:-1]
    n = len(scores(app))
    tick(app, 20)
    assert scores(app)[-1].score > d.score and len(scores(app)) > n  # still open, more overdue


def test_never_above_100(live):
    _, app = live
    cfg = app.state.domain.adaptive_priority
    for v in range(12):
        for hours in (0, 10, 1e6):
            assert 0 <= priority.sla_points(cfg, v, hours, 72) <= 100


def test_finishing_the_work_erases_nothing(live):
    c, app = live
    leak(app)
    tick(app, 80)
    high = scores(app)[-1].score
    repaired(app)
    tick(app, 1)
    assert scores(app)[-1].score >= high and json.loads(scores(app)[-1].components_json)["sla_violation"] > 0


def test_every_calculation_is_kept_with_its_weights_and_reason(live):
    c, app = live
    leak(app)
    repaired(app)
    dispute(c)
    tick(app, 49)
    for e in scores(app):
        assert e.reason and e.at and json.loads(e.weights_json) and json.loads(e.components_json)
    assert [e.seq for e in scores(app)] == list(range(1, len(scores(app)) + 1))
    assert {"dispute", "supervisor_sla"} <= {e.trigger for e in scores(app)}


def test_the_level_follows_the_score_but_never_falls_below_the_rules(live):
    _, app = live
    cfg = app.state.domain.adaptive_priority
    assert [priority.level_of(cfg, s) for s in (0, 24.9, 25, 49.9, 50, 74.9, 75, 100)] == ["LOW", "LOW", "MEDIUM", "MEDIUM", "HIGH", "HIGH", "CRITICAL", "CRITICAL"]
    leak(app)
    tick(app)
    assert scores(app)[-1].score < 50 and case(app).priority == "HIGH"  # the category's minimum


def test_only_a_supervisor_with_a_reason_lowers_it(live):
    c, app = live
    leak(app)
    tick(app, 80)
    was, url = scores(app)[-1].score, f"/api/grievances/{GID}/priority"
    body = {"points": 10, "reason": "Two reports were about another street", "evidence": "Inspection report 12"}
    assert c.post(url, json=body, headers=auth("D002-O2")).status_code == 403
    assert c.post(url, json={"points": 10}).status_code == 422
    r = c.post(url, json=body)
    assert r.status_code == 200, r.text
    e = scores(app)[-1]
    assert e.score == pytest.approx(was - 10, abs=.01) and (e.trigger, e.actor, e.user_id) == ("adjusted", "HUMAN", "D001-O1") and "Inspection report 12" in e.reason
    tick(app, 1)
    assert scores(app)[-1].score < was + 1


def test_a_required_intervention_cannot_be_scored_away(live):
    c, app = live
    leak(app)
    for h in (73, 49, 25):
        tick(app, h)
    assert standing(app).human_at
    assert c.post(f"/api/grievances/{GID}/priority", json={"points": 90, "reason": "It is not so bad", "evidence": "Letter 5"}).status_code == 409
    assert case(app).priority == "CRITICAL"


def test_blocked_department_work_counts(live):
    _, app = live
    leak(app)
    none = score_of(app).components["dependency_delay"]
    with Session(app.state.engine) as s:
        s.add(DepartmentTask(id=f"{GID}-T1", grievance_id=GID, number=1, category_id="C003", department_id="D002", description="x", status="BLOCKED", created_by="x", due_at=START))
        s.commit()
    assert none == 0 and score_of(app).components["dependency_delay"] > 0


def test_reports_of_one_leak_are_no_recurrence(live):
    _, app = live
    leak(app)
    leak(app, "NND-2026-000701")
    assert score_of(app).components["recurrence"] == 0
    from datetime import timedelta
    leak(app, "NND-2026-000702", submitted=START - timedelta(days=60), status="CLOSED")
    app.state.clock.advance(timedelta(hours=1))
    assert score_of(app).components["recurrence"] > 0 and score_of(app).components["hotspot"] == 100
