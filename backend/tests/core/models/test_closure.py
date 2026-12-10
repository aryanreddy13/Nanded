"""Task 3.4: closure verification checks and closure_risk signals (risk orientation: 1 = suspicious)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.config import REPO_ROOT
from app.core.fcaw.profiles import load_profiles
from app.core.fcaw.scorer import score
from app.core.models.closure import check_closure, closure_signals, haversine_km
from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
from app.db.models import Evidence, Grievance, GrievanceStatus
from app.domain.loader import load_domain
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import ClosureConsistencyLLM

DOMAIN = load_domain("district", REPO_ROOT)
PROFILES, TIERS = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")
CAT = next(c for c in DOMAIN.categories.values() if not c.sensitive and c.auto_resolution_allowed)
SENS = next(c for c in DOMAIN.categories.values() if c.sensitive)
LOC = next(l for l in DOMAIN.localities if l.taluka == "Loha")
SUB = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
NOW = SUB + timedelta(days=4)
VERDICT = ClosureConsistencyLLM(addresses_complaint=True, paperwork_only=False, confidence=0.9,
                                reasoning_summary="pothole filled")
GOOD = FakeLLM({ClosureConsistencyLLM: [VERDICT]})


def grievance(cat=CAT):
    return Grievance(id="NS-000001", domain="district", category_id=cat.category_id,
                     department_id=cat.responsible_department_id, officer_id="O1", description="potholes",
                     description_redacted="potholes", english_text="Big potholes near the bus stand", language="en",
                     taluka=LOC.taluka, locality=LOC.locality, priority="HIGH", status=GrievanceStatus.IN_PROGRESS,
                     sensitive=cat.sensitive, submitted_at=SUB, due_at=SUB + timedelta(days=cat.sla_days))


def ev(lat=LOC.lat, lon=LOC.lon, taken=SUB + timedelta(days=3)):
    return Evidence(grievance_id="NS-000001", officer_id="O1", sha256="a" * 64, taken_at=taken, lat=lat, lon=lon)


def run(action="Filled the potholes with asphalt and rolled the surface.", evidence=None, llm=GOOD, now=NOW, cat=CAT,
        median_days=4.0, reused=None):
    return check_closure(grievance(cat), action, [ev()] if evidence is None else evidence, llm=llm, domain=DOMAIN,
                         now=now, median_days=median_days, reused=reused or [])


def risk(checks, reliability=0.5, citizen=0.0):
    return score("closure_risk", closure_signals(checks, reliability, citizen, DOMAIN.closure), PROFILES, TIERS)


def test_valid_evidence_low_risk():
    c = run()
    assert c.red_flags == [] and c.geo_ok is True and c.consistent is True and c.label == "recommendation"
    assert risk(c).tier == "Low"


def test_paperwork_only_phrase_flags_marathi():
    c = run(action="संबंधित विभागाकडे अर्ज पाठवले आहे.")
    assert c.paperwork_only and "paperwork_only" in c.red_flags


def test_location_mismatch_raises_risk():
    far = (LOC.lat + 0.135, LOC.lon)  # ~15 km north
    assert haversine_km(LOC.lat, LOC.lon, *far) == pytest.approx(15, abs=0.5)
    c = run(evidence=[ev(*far)])
    assert c.geo_ok is False and "geo_mismatch" in c.red_flags
    assert risk(c).score > risk(run()).score


def test_very_fast_closure_raises_risk():
    fast = run(now=SUB + timedelta(hours=6))
    assert fast.speed_ratio < 0.25 and risk(fast).score > risk(run()).score


def test_fast_far_closure_is_high():
    c = run(evidence=[ev(LOC.lat + 0.135, LOC.lon, taken=SUB + timedelta(hours=2))], now=SUB + timedelta(hours=3))
    assert risk(c).tier in ("High", "Critical")


def test_llm_failure_counts_as_risk():
    c = run(llm=FakeLLM(raise_error=LLMError("down")))
    assert c.consistent is None and c.llm_failed
    assert risk(c).score > risk(run()).score


def test_no_evidence_and_reuse_are_red_flags():
    assert "no_evidence" in run(evidence=[]).red_flags
    assert "reused_evidence" in run(reused=[{"grievance_id": "NS-000009", "kind": "exact", "distance": 0}]).red_flags


def test_bad_timestamp_flagged():
    c = run(evidence=[ev(taken=SUB - timedelta(days=2))])
    assert c.timestamps_ok is False and "bad_timestamps" in c.red_flags


def test_sensitive_case_text_never_sent_to_llm():
    llm = FakeLLM({ClosureConsistencyLLM: [VERDICT]})
    c = run(cat=SENS, llm=llm)
    assert llm.calls == [] and c.consistent is None and not c.llm_failed


def test_policy_denies_provisional_close_on_red_flags():
    ctx = PolicyContext(category=CAT, status=GrievanceStatus.IN_PROGRESS, closure_risk_tier="Low",
                        closure_red_flags=["geo_mismatch"])
    d = evaluate(ProposedAction(kind=ActionKind.PROVISIONAL_CLOSE, actor="AI_SYSTEM", grievance_id="NS-000001",
                                confidence=0.9), ctx)
    assert not d.allowed and d.rule_id == "RULE-CLOSE-EVIDENCE"
    ok = evaluate(ProposedAction(kind=ActionKind.PROVISIONAL_CLOSE, actor="AI_SYSTEM", grievance_id="NS-000001",
                                 confidence=0.9), ctx.model_copy(update={"closure_red_flags": []}))
    assert ok.allowed


def test_taluka_only_complaint_still_checks_location():
    """Intake may keep only the taluka: the photo must then lie within the taluka's extent."""
    g = grievance()
    g.locality = None
    locs = [l for l in DOMAIN.localities if l.taluka == g.taluka]
    clat, clon = sum(l.lat for l in locs) / len(locs), sum(l.lon for l in locs) / len(locs)
    far = check_closure(g, "Filled the potholes with asphalt.", [ev(clat + 0.5, clon)], llm=GOOD, domain=DOMAIN,
                        now=NOW, median_days=4.0, reused=[])
    near = check_closure(g, "Filled the potholes with asphalt.", [ev(locs[0].lat, locs[0].lon)], llm=GOOD,
                         domain=DOMAIN, now=NOW, median_days=4.0, reused=[])
    assert far.geo_ok is False and "geo_mismatch" in far.red_flags
    assert near.geo_ok is True


def test_location_from_form_only_flagged():
    form_ev = Evidence(grievance_id="NS-000001", officer_id="O1", sha256="a" * 64,
                       taken_at=SUB + timedelta(days=3), lat=LOC.lat, lon=LOC.lon, location_source="form")
    c = run(evidence=[form_ev])
    assert "location from form only" in c.flags
    assert c.location_source == "form"
    assert c.red_flags == []


def test_exif_location_not_flagged_as_form_only():
    exif_ev = Evidence(grievance_id="NS-000001", officer_id="O1", sha256="a" * 64,
                       taken_at=SUB + timedelta(days=3), lat=LOC.lat, lon=LOC.lon, location_source="exif")
    c = run(evidence=[exif_ev])
    assert "location from form only" not in c.flags
    assert c.location_source == "exif"
