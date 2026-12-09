"""Task 3.5: Officer Reliability Score. Bad events per closure, adjusted for case mix and workload, Beta-smoothed
toward the department mean (new officers start there). Internal recommendation that only sets scrutiny level."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.config import REPO_ROOT
from app.core.models.reliability import NEUTRAL_RATE, reliability
from app.db.models import ClosureReport, Grievance, GrievanceStatus, HistoricalCase, StatusEvent
from app.domain.loader import load_domain

DOMAIN = load_domain("district", REPO_ROOT)
T0 = datetime(2026, 10, 1, 10, tzinfo=timezone.utc)
DEPT = "D001"
EASY, HARD = "CAT-EASY", "CAT-HARD"


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        # history: HARD category citizens are often dissatisfied, EASY rarely
        for i in range(20):
            for cat, bad in ((EASY, i < 2), (HARD, i < 10)):
                s.add(HistoricalCase(grievance_id=f"H-{cat}-{i}", complaint_text="x", category_id=cat, category="c",
                                     subcategory="s", department_id=DEPT, broad_location_taluka="Loha",
                                     broad_location_locality="L", submission_date=T0.date(), resolution_date=T0.date(),
                                     status="Closed", citizen_feedback="Not satisfied" if bad else "Satisfied",
                                     priority="LOW", sla_days=5, sensitive=False, identity_hiding=False,
                                     resolution_actor="", ai_auto_closed=False))
        s.commit()
        yield s


_n = [0]


def closure(s, officer, cat=EASY, *, reopened=False, unhappy=False, days=4.0, locality=None):
    _n[0] += 1
    gid = f"NS-{_n[0]:06d}"
    locality = locality or f"L{_n[0]}"  # distinct places, so closures are not each other's repeat complaints
    at = T0 + timedelta(days=_n[0])
    closed = at + timedelta(days=days)
    s.add(Grievance(id=gid, domain="district", category_id=cat, department_id=DEPT, officer_id=officer,
                    description="x", description_redacted="x", language="en", taluka="Loha", locality=locality,
                    priority="LOW", status=GrievanceStatus.REOPENED if reopened else GrievanceStatus.CLOSED,
                    submitted_at=at, due_at=at + timedelta(days=5), closed_at=None if reopened else closed))
    s.add(ClosureReport(grievance_id=gid, officer_id=officer, action_text="fixed", created_at=closed))
    if reopened:
        s.add(StatusEvent(grievance_id=gid, to_status=GrievanceStatus.REOPENED, actor="CITIZEN", note="citizen dispute",
                          at=closed + timedelta(hours=5)))
    else:
        s.add(StatusEvent(grievance_id=gid, to_status=GrievanceStatus.CLOSED, actor="CITIZEN",
                          note=f"citizen confirmed ({'Not satisfied' if unhappy else 'Satisfied'})",
                          at=closed + timedelta(hours=5)))
    s.commit()
    return gid


MED = {EASY: 4.0, HARD: 4.0}


def rel(s, officer, **kw):
    return reliability(officer, s, DOMAIN, medians=MED, department_id=DEPT, **kw)


def test_new_officer_neutral(session):
    for _ in range(5):
        closure(session, "A")
    closure(session, "B", reopened=True)
    new = rel(session, "NEW")
    assert new.n_closures == 0 and new.label == "recommendation" and new.use == "scrutiny_level_only"
    assert new.score == pytest.approx(1 - new.department_mean)


def test_new_officer_in_empty_department_starts_at_neutral_prior(session):
    r = rel(session, "NOBODY")
    assert r.score == pytest.approx(1 - NEUTRAL_RATE)


def test_bad_history_lowers_score(session):
    for _ in range(8):
        closure(session, "GOOD")
        closure(session, "BAD", reopened=True)
    good, bad = rel(session, "GOOD"), rel(session, "BAD")
    assert bad.score < good.score and bad.components["reopen"] == 8 and bad.n_closures == 8


def test_case_mix_adjustment(session):
    for i in range(10):
        closure(session, "EASYDESK", EASY, reopened=i < 3)
        closure(session, "HARDDESK", HARD, reopened=i < 3)
    assert rel(session, "HARDDESK").score > rel(session, "EASYDESK").score


def test_workload_adjustment(session):
    for i in range(10):
        closure(session, "X", reopened=i < 3)
    assert rel(session, "X", load_ratio=1.4).score > rel(session, "X", load_ratio=0.3).score


def test_too_fast_and_repeat_complaints_count(session):
    gid = closure(session, "F", days=0.2, locality="L")  # under 25% of the 4-day median
    g = session.get(Grievance, gid)
    session.add(Grievance(id="NS-REPEAT", domain="district", category_id=EASY, department_id=DEPT, description="x",
                          description_redacted="x", language="en", taluka="Loha", locality="L", priority="LOW",
                          submitted_at=g.closed_at + timedelta(days=10), due_at=g.closed_at + timedelta(days=15)))
    session.commit()
    c = rel(session, "F").components
    assert c["too_fast"] == 1 and c["repeat_complaint"] == 1


def test_dissatisfaction_counts(session):
    closure(session, "U", unhappy=True)
    assert rel(session, "U").components["dissatisfaction"] == 1


def test_not_exposed_in_public_api():
    """RULE-8: only closure_risk reads it; no route module imports or returns it."""
    api = Path(REPO_ROOT / "backend" / "app" / "api")
    for f in api.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "reliability(" not in text and "ReliabilityScore" not in text, f.name
