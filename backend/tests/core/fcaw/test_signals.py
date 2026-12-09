"""Task 3.1: shared signal cache. Each signal is computed once per case and reused across FCAW functions;
a status change or assignment invalidates it."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.config import REPO_ROOT
from app.core.fcaw.profiles import load_profiles
from app.core.fcaw.signals import PAIRWISE, SignalCache
from app.db.models import Grievance, GrievanceStatus, StatusEvent
from app.domain.loader import load_domain

DOMAIN = load_domain("district", REPO_ROOT)
PROFILES, TIERS = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")
CAT = next(c for c in DOMAIN.categories.values() if not c.sensitive)
NOW = datetime(2026, 12, 5, 10, tzinfo=timezone.utc)
CHECKS = {"evidence_present": True, "timestamps_ok": True, "geo_ok": True, "geo_km": 0.3, "consistent": True,
          "llm_failed": False, "llm_confidence": 0.9, "paperwork_only": False, "reused": [], "speed_ratio": 0.6,
          "red_flags": [], "label": "recommendation"}


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        for gid in ("NS-000001", "NS-000002"):
            s.add(Grievance(id=gid, domain="district", category_id=CAT.category_id,
                            department_id=CAT.responsible_department_id, officer_id="D001-O5",
                            description="pothole near the school", description_redacted="pothole near the school",
                            english_text="pothole near the school", language="en", taluka="Loha",
                            locality="Loha Town", priority="MEDIUM", status=GrievanceStatus.IN_PROGRESS,
                            intake_confidence=0.8, submitted_at=NOW - timedelta(days=2), due_at=NOW + timedelta(days=3),
                            signals_json=json.dumps({"routing_confidence": {"auditor_agreement": 0.9,
                                                                            "precedent_agreement": 0.8}}),
                            closure_checks_json=json.dumps(CHECKS)))
        s.commit()
        yield s


def _delay_model():
    from app.core.models.delay import DelayModel

    return DelayModel(min_cases=5).fit([{"category_id": CAT.category_id, "duration_days": d, "resolved": True}
                                        for d in (2, 3, 4, 6, 8, 9, 12)])


def cache(session):
    return SignalCache(session, DOMAIN, PROFILES, TIERS, delay_model=_delay_model(), now=NOW)


def test_signals_computed_once_across_functions(session):
    sc = cache(session)
    for fn in ("priority", "delay_risk", "closure_risk", "root_cause", "routing_confidence"):
        res = sc.score_case(fn, "NS-000001")
        assert res.label == "recommendation"
    counts = sc.for_case("NS-000001").compute_count
    assert counts and max(counts.values()) == 1
    assert counts["severity"] == 1 and counts["affected_citizens"] == 1  # shared by priority and root_cause


def test_invalidated_on_status_change(session):
    sc = cache(session)
    first = sc.for_case("NS-000001")
    assert sc.for_case("NS-000001") is first
    session.add(StatusEvent(grievance_id="NS-000001", from_status="IN_PROGRESS", to_status="PROVISIONALLY_CLOSED",
                            actor="HUMAN", note="x"))
    session.commit()
    assert sc.for_case("NS-000001") is not first


def test_invalidated_on_assignment(session):
    sc = cache(session)
    first = sc.for_case("NS-000001")
    g = session.get(Grievance, "NS-000001")
    g.officer_id = "D001-O1"
    session.add(g)
    session.commit()
    assert sc.for_case("NS-000001") is not first


def test_every_profile_signal_available(session):
    sc = cache(session)
    case = sc.for_case("NS-000001")
    for fn, profile in PROFILES.items():
        names = profile.weights if hasattr(profile, "weights") else profile
        for name in names:
            if fn in PAIRWISE:
                assert name in sc.pair("NS-000001", "NS-000002")
            else:
                value = case.get(name)
                assert value is None or 0.0 <= value <= 1.0, (fn, name, value)
                assert value is not None or name in case.missing, (fn, name)


def test_internal_signal_withheld_from_public_vector(session):
    sc = cache(session)
    shown = sc.public("closure_risk", "NS-000001")
    assert "officer_reliability" not in shown["contributions"] and shown["withheld_signals"] == 1
