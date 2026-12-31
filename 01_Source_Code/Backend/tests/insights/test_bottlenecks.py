"""Task 2.7: bottleneck load = arrivals / capacity per department and taluka."""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.db.models import Grievance, GrievanceStatus, HistoricalCase
from app.insights.bottlenecks import bottlenecks

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def g(s, gid, dept="D001", taluka="Loha", days_ago=1, closed_days_ago=None):
    at = NOW - timedelta(days=days_ago)
    s.add(Grievance(id=gid, domain="d", category_id="X", department_id=dept, description="x", description_redacted="x",
                    language="en", taluka=taluka, priority="LOW", submitted_at=at, due_at=at,
                    status=GrievanceStatus.CLOSED if closed_days_ago is not None else GrievanceStatus.ASSIGNED,
                    closed_at=NOW - timedelta(days=closed_days_ago) if closed_days_ago is not None else None))


def test_load_ratio(session):
    for i in range(30):
        g(session, f"A{i}", closed_days_ago=1 if i < 10 else None)  # 30 arrivals, 10 closed in 30 days
    g(session, "OLD", days_ago=90)                                     # outside the window
    session.commit()
    rows = {(r["department_id"], r["taluka"]): r for r in bottlenecks(session, window_days=30, now=NOW)}
    r = rows[("D001", "Loha")]
    assert r["arrivals_per_day"] == pytest.approx(1.0) and r["resolved_per_day"] == pytest.approx(10 / 30)
    assert r["load"] == pytest.approx(3.0) and r["label"] == "recommendation"


def test_no_resolutions_uses_capacity_floor(session):
    for i in range(3):
        g(session, f"B{i}", dept="D002", taluka="Kinwat")
    session.commit()
    r = bottlenecks(session, window_days=30, now=NOW)[0]
    assert r["load"] == pytest.approx((3 / 30) / 0.1)


def test_history_counts_and_sorted_by_load(session):
    session.add(HistoricalCase(grievance_id="H1", complaint_text="x", category_id="X", category="c", subcategory="s",
                               department_id="D003", broad_location_taluka="Umri", broad_location_locality="Takli",
                               submission_date=(NOW - timedelta(days=2)).date(), resolution_date=None, status="Open",
                               priority="LOW", sla_days=2, sensitive=False, identity_hiding=False, resolution_actor="",
                               ai_auto_closed=False))
    g(session, "C1", dept="D001", taluka="Loha", closed_days_ago=1)
    session.commit()
    rows = bottlenecks(session, window_days=30, now=NOW)
    # D001: 1 arrival, 1 resolved -> load 1.0; D003 (history only): 1 arrival, none resolved -> (1/30)/0.1 = 0.33
    assert [r["department_id"] for r in rows] == ["D001", "D003"]


def test_history_still_counted_when_demo_clock_is_far_ahead(session):
    session.add(HistoricalCase(grievance_id="H2", complaint_text="x", category_id="X", category="c", subcategory="s",
                               department_id="D003", broad_location_taluka="Umri", broad_location_locality="Takli",
                               submission_date=date(2025, 1, 10), resolution_date=None, status="Open",
                               priority="LOW", sla_days=2, sensitive=False, identity_hiding=False, resolution_actor="",
                               ai_auto_closed=False))
    session.commit()
    rows = bottlenecks(session, window_days=30, now=NOW)
    assert len(rows) == 1 and rows[0]["department_id"] == "D003"
