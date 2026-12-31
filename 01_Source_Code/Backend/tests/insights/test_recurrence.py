"""A problem that keeps coming back at one place raises an alert (a recommendation for the officer)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.config import REPO_ROOT
from app.db.models import Alert, Grievance, HistoricalCase, LedgerEntry
from app.domain.loader import load_domain
from app.insights.recurrence import check, risk

DOMAIN = load_domain("district", REPO_ROOT)
NOW = datetime(2026, 12, 2, tzinfo=timezone.utc)
CAT = next(c for c in DOMAIN.categories.values() if not c.sensitive)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def live(s, n, days_ago=0, fp=None, cat=CAT, taluka="Loha", incident=None):
    at = NOW - timedelta(days=days_ago)
    g = Grievance(id=f"NS-{n:06d}", domain="district", category_id=cat.category_id, department_id=cat.responsible_department_id,
                  description="x", description_redacted="x", language="en", taluka=taluka, priority="LOW", sensitive=cat.sensitive,
                  same_issue_fp=fp or f"fp{n}", incident_id=incident, submitted_at=at, due_at=at + timedelta(days=5))
    s.add(g)
    s.commit()
    return g


def past(s, n, days_ago):
    d = (NOW - timedelta(days=days_ago)).date()
    s.add(HistoricalCase(grievance_id=f"H{n}", complaint_text="x", category_id=CAT.category_id, category="c", subcategory="s",
                         department_id=CAT.responsible_department_id, broad_location_taluka="Loha", broad_location_locality="",
                         submission_date=d, status="Closed", priority="LOW", sla_days=5, sensitive=False, identity_hiding=False,
                         resolution_actor="HUMAN", ai_auto_closed=False))
    s.commit()


def test_third_separate_case_in_the_window_raises_one_alert(session):
    past(session, 1, 100)
    live(session, 1, 40)
    g = live(session, 2)
    a = check(session, DOMAIN, g, NOW)
    assert a is not None and a.kind == "recurrence" and "Loha" in a.message and "recommendation" in a.message.lower()
    session.commit()
    assert check(session, DOMAIN, live(session, 3), NOW) is None  # one open alert per problem and place
    assert len(session.exec(select(Alert)).all()) == 1
    assert '"tool":"recurrence"' in session.exec(select(LedgerEntry)).first().record_json.replace(" ", "")


def test_many_reports_of_one_pothole_are_not_recurrence(session):
    for n in range(1, 6):
        g = live(session, n, fp="same")
    assert risk(session, DOMAIN, g, NOW).cases == 1 and check(session, DOMAIN, g, NOW) is None


def test_human_linked_reports_count_once(session):
    live(session, 1, 3, incident="INC-1"), live(session, 2, 2, incident="INC-1")
    assert risk(session, DOMAIN, live(session, 3, incident="INC-1"), NOW).cases == 1


def test_old_or_other_place_cases_do_not_count(session):
    past(session, 1, 400)
    live(session, 1, 5, taluka="Nanded")
    assert risk(session, DOMAIN, live(session, 2), NOW).cases == 1


def test_chance_grows_with_frequency_and_stays_a_probability(session):
    chances = []
    for n in range(1, 8):
        chances.append(risk(session, DOMAIN, live(session, n), NOW).chance)
    assert chances == sorted(chances) and 0 < chances[0] < chances[-1] < 1


def test_sensitive_cases_are_never_profiled(session):
    cat = next(c for c in DOMAIN.categories.values() if c.sensitive)
    for n in range(1, 6):
        g = live(session, n, cat=cat)
    assert check(session, DOMAIN, g, NOW) is None
