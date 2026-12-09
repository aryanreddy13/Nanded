"""Task 2.1: candidate narrowing (department + H3 neighbourhood + time window) and fingerprints."""
from datetime import datetime, timedelta, timezone

import h3
import pytest
from sqlalchemy import inspect, text
from sqlmodel import Session, SQLModel, create_engine

from app.config import REPO_ROOT
from app.core.models.duplicates import (
    candidates, cell_for, grievance_cell, same_issue_fp, same_person_fp, time_window,
)
from app.db.models import Grievance, GrievanceStatus
from app.db.session import init_db
from app.domain.loader import load_domain

DOMAIN = load_domain("district", REPO_ROOT)
NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
LOC = {(l.taluka, l.locality): l for l in DOMAIN.localities}


def _plain_with_dept():
    """Two plain categories in different departments, picked from the CSV (no hard-coded IDs)."""
    plain = [c for c in DOMAIN.categories.values() if not c.sensitive]
    a = plain[0]
    b = next(c for c in plain if c.responsible_department_id != a.responsible_department_id)
    return a, b


CAT, OTHER = _plain_with_dept()


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _g(s, gid, *, cat=CAT, taluka="Loha", locality="Loha Town", lat=None, lon=None, at=NOW,
       status=GrievanceStatus.ASSIGNED, citizen=None):
    g = Grievance(id=gid, domain="district", category_id=cat.category_id, department_id=cat.responsible_department_id,
                  description="x", description_redacted="x", language="en", taluka=taluka, locality=locality,
                  lat=lat, lon=lon, priority="MEDIUM", status=status, submitted_at=at,
                  due_at=at + timedelta(days=cat.sla_days), citizen_hmac=citizen)
    g.h3_cell = grievance_cell(g, DOMAIN)
    s.add(g)
    s.commit()
    return g


def _ids(rows):
    return sorted(r.id for r in rows)


def test_cell_for_valid_and_locality_fallback():
    loc = LOC[("Loha", "Loha Town")]
    cell = cell_for(loc.lat, loc.lon, 8)
    assert h3.is_valid_cell(cell) and h3.get_resolution(cell) == 8
    no_gps = Grievance(id="X", domain="district", description="x", description_redacted="x", language="en",
                       taluka="Loha", locality="Loha Town", priority="LOW", due_at=NOW)
    assert grievance_cell(no_gps, DOMAIN) == cell_for(loc.lat, loc.lon, DOMAIN.duplicates.h3_resolution)
    no_gps.locality = "Nowhere-New-Village"
    assert grievance_cell(no_gps, DOMAIN) is None


def test_candidates_same_department_neighbour_cells(session):
    loc = LOC[("Loha", "Loha Town")]
    base = cell_for(loc.lat, loc.lon, 8)
    neighbour = next(c for c in h3.grid_ring(base, 1))
    nlat, nlon = h3.cell_to_latlng(neighbour)
    far = LOC[("Kinwat", "Islapur")]
    g = _g(session, "NS-1", lat=loc.lat, lon=loc.lon)
    _g(session, "NS-2", lat=nlat, lon=nlon)
    _g(session, "NS-3", taluka="Kinwat", locality="Islapur", lat=far.lat, lon=far.lon)
    assert _ids(candidates(session, g, DOMAIN)) == ["NS-2"]


def test_previous_window_included_older_excluded(session):
    sla = CAT.sla_days
    # pick 'now' at the start of a window so "one window back" and "three windows back" are unambiguous
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    w = time_window(start, sla)
    start = datetime.fromtimestamp(w * max(1, sla) * 86400, tz=timezone.utc) + timedelta(hours=1)
    g = _g(session, "NS-1", at=start)
    _g(session, "NS-2", at=start - timedelta(days=sla))          # window w-1
    _g(session, "NS-3", at=start - timedelta(days=3 * sla))      # window w-3
    assert time_window(start - timedelta(days=sla), sla) == time_window(start, sla) - 1
    assert _ids(candidates(session, g, DOMAIN)) == ["NS-2"]


def test_other_department_and_closed_excluded(session):
    g = _g(session, "NS-1")
    _g(session, "NS-2", cat=OTHER)
    _g(session, "NS-3", status=GrievanceStatus.CLOSED)
    _g(session, "NS-4")
    assert _ids(candidates(session, g, DOMAIN)) == ["NS-4"]


def test_missing_coords_falls_back_to_taluka(session):
    """Review focus 2: a locality absent from the coords file never crashes; narrowing falls back to taluka."""
    g = _g(session, "NS-1", locality="Brand-New-Wadi")
    assert g.h3_cell is None
    _g(session, "NS-2", locality="Loha Town")      # same taluka, has a cell
    _g(session, "NS-3", locality="Other-New-Wadi")  # same taluka, no cell
    _g(session, "NS-4", taluka="Kandhar", locality="Kandhar Town")
    assert _ids(candidates(session, g, DOMAIN)) == ["NS-2", "NS-3"]


def test_fingerprints_stable_and_distinct():
    a = same_issue_fp("C001", "cellA", 10)
    assert a == same_issue_fp("C001", "cellA", 10) and len(a) == 64
    assert a != same_issue_fp("C001", "cellA", 11) and a != same_issue_fp("C002", "cellA", 10)
    p = same_person_fp("hmac1", "C001", "cellA", 10)
    assert p != same_person_fp("hmac2", "C001", "cellA", 10)
    assert same_person_fp(None, "C001", "cellA", 10) is None


def test_init_db_adds_missing_columns(tmp_path):
    """Existing demo databases gain new nullable columns instead of crashing on the new schema."""
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as c:
        c.execute(text("CREATE TABLE grievance (id VARCHAR PRIMARY KEY, domain VARCHAR NOT NULL)"))
    init_db(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("grievance")}
    assert {"same_issue_fp", "same_person_fp", "h3_cell", "english_text"} <= cols


def test_cell_less_earlier_report_in_same_taluka_is_a_candidate(session):
    old = _g(session, "NS-000001", locality="Unmapped Lane")
    assert old.h3_cell is None
    new = _g(session, "NS-000002", at=NOW + timedelta(hours=2))
    assert new.h3_cell is not None
    assert [c.id for c in candidates(session, new, DOMAIN)] == ["NS-000001"]
    far = _g(session, "NS-000003", taluka="Kinwat", locality="Unmapped Lane", at=NOW + timedelta(hours=3))
    assert "NS-000003" not in [c.id for c in candidates(session, new, DOMAIN)] and far.h3_cell is None


def test_distinct_citizens_spans_previous_window(session):
    """RULE-10: two citizens reporting a day apart on either side of a window boundary are 2 citizens."""
    from app.core.models.duplicates import distinct_citizens, fingerprint

    sla = CAT.sla_days
    w = time_window(NOW, sla)
    boundary = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(days=(w + 1) * sla)
    rows = []
    for gid, h, at in (("NS-000001", "h1", boundary - timedelta(hours=12)), ("NS-000002", "h2", boundary + timedelta(hours=12))):
        g = _g(session, gid, citizen=h, at=at)
        fingerprint(g, DOMAIN)
        session.add(g)
        rows.append(g)
    session.commit()
    assert rows[0].same_issue_fp != rows[1].same_issue_fp
    assert distinct_citizens(session, rows[1], DOMAIN) == 2
