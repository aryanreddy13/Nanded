import math

import pytest
from pydantic import ValidationError

from app.config import REPO_ROOT
from app.core.fcaw.profiles import Profile, Tiers, load_profiles
from app.core.fcaw.scorer import score

PROFILES, TIERS = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")


def test_spec_profiles_loaded():
    assert set(PROFILES) == {"duplicate", "priority", "delay_risk", "closure_risk", "routing_confidence", "root_cause"}
    assert PROFILES["duplicate"].weights == {"semantic": 0.45, "geo": 0.35, "time": 0.20}


def test_profile_weights_sum_to_one_or_raise():
    with pytest.raises(ValidationError):
        Profile(function="x", weights={"a": 0.5, "b": 0.4})
    with pytest.raises(ValidationError):
        Profile(function="x", weights={"a": 1.2, "b": -0.2})


def test_score_contributions_sum_to_score():
    r = score("duplicate", {"semantic": 0.9, "geo": 1.0, "time": 0.5}, PROFILES, TIERS)
    assert math.isclose(sum(r.contributions.values()), r.score)
    assert math.isclose(r.score, 0.45 * 0.9 + 0.35 * 1.0 + 0.20 * 0.5)
    assert r.label == "recommendation"
    assert "semantic" in r.explanation and "geo" in r.explanation


def test_signals_clipped_and_missing_raises():
    r = score("duplicate", {"semantic": 1.7, "geo": -1, "time": 0.0}, PROFILES, TIERS)
    assert r.signals == {"semantic": 1.0, "geo": 0.0, "time": 0.0}
    with pytest.raises(ValueError, match="time"):
        score("duplicate", {"semantic": 1, "geo": 1}, PROFILES, TIERS)


def test_tier_boundaries():
    t = Tiers(medium=0.35, high=0.6, critical=0.8)
    assert [t.tier(x) for x in (0.3499, 0.35, 0.5999, 0.6, 0.7999, 0.8)] == ["Low", "Medium", "Medium", "High", "High", "Critical"]


def test_overrides_recorded():
    r = score("priority", {"severity": 1, "affected_citizens": 0, "vulnerable_site": 0, "days_open": 0}, PROFILES, TIERS,
              overrides=["RULE-1: sensitive -> human review"])
    assert r.policy_overrides == ["RULE-1: sensitive -> human review"]


def test_missing_signal_dropped_and_weights_renormalised():
    r = score("routing_confidence", {"classifier_conf": 0.99, "auditor_agreement": 0.9}, PROFILES, TIERS,
              missing=["precedent_agreement"])
    assert r.dropped_signals == ["precedent_agreement"]
    assert math.isclose(r.score, (0.99 + 0.9) / 2, rel_tol=1e-6)
    assert math.isclose(sum(r.weights.values()), 1.0) and "precedent_agreement" not in r.weights
    assert math.isclose(sum(r.contributions.values()), r.score)
    assert "dropped precedent_agreement" in r.explanation


def test_all_signals_missing_raises():
    with pytest.raises(ValueError):
        score("duplicate", {}, PROFILES, TIERS, missing=["semantic", "geo", "time"])
