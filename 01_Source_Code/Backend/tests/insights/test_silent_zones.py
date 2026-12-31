"""Tests for Silent Zone Radar."""
from datetime import date, timedelta

from sqlmodel import Session

from app.config import REPO_ROOT, Settings
from app.db.models import HistoricalCase
from app.db.session import get_engine, init_db
from app.domain.loader import load_domain
from app.insights.silent_zones import silent_zones


def test_flags_low_ratio_and_ignores_tiny_expected(tmp_path):
    domain = load_domain("district", REPO_ROOT)
    engine = get_engine(Settings(database_url=f"sqlite:///{tmp_path / 'sz.db'}", hmac_secret="t"))
    init_db(engine)
    as_of = date(2026, 6, 1)

    with Session(engine) as s:
        # Give Loha strong trailing-12m history (96 cases across the year = 8/month) but 0 in last 30 days
        for i in range(96):
            sub = as_of - timedelta(days=40 + (i * 3) % 300)
            s.add(HistoricalCase(
                grievance_id=f"H-{i}", complaint_text="road", category_id="C001", category="Roads",
                subcategory="Potholes", department_id="D001", broad_location_taluka="Loha",
                broad_location_locality="Loha Town", submission_date=sub, resolution_date=sub + timedelta(days=2),
                status="Resolved", priority="MEDIUM", sla_days=5, sensitive=False, identity_hiding=False,
                resolution_actor="HUMAN_DEMO", ai_auto_closed=False,
            ))
        # Give Umri tiny history (1 case total -> expected < 3 -> must NOT flag)
        s.add(HistoricalCase(
            grievance_id="H-UMRI", complaint_text="road", category_id="C001", category="Roads",
            subcategory="Potholes", department_id="D001", broad_location_taluka="Umri",
            broad_location_locality="Umri Town", submission_date=as_of - timedelta(days=100),
            resolution_date=as_of - timedelta(days=98), status="Resolved", priority="MEDIUM", sla_days=5,
            sensitive=False, identity_hiding=False, resolution_actor="HUMAN_DEMO", ai_auto_closed=False,
        ))
        s.commit()

        rows = silent_zones(s, domain, as_of=as_of)
        loha = next(r for r in rows if r["taluka"] == "Loha")
        umri = next(r for r in rows if r["taluka"] == "Umri")
        assert loha["expected"] >= 3.0
        assert loha["observed"] == 0
        assert loha["flagged"] is True
        assert umri["flagged"] is False
