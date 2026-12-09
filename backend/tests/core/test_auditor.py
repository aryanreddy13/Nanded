from datetime import datetime, timezone

import pytest

from app.config import REPO_ROOT
from app.core.auditor import ConformalCalibrator, audit
from app.core.fcaw.profiles import load_profiles
from app.core.models.case_memory import Precedent
from app.core.routing import RouteInput, route
from app.domain.loader import load_domain
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.llm.schemas import AuditLLM

DOMAIN = load_domain("district", REPO_ROOT)
PROFILES, TIERS = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")
PLAIN = next(c for c in DOMAIN.categories.values() if not c.sensitive)
OTHER = next(c for c in DOMAIN.categories.values()
             if not c.sensitive and c.responsible_department_id != PLAIN.responsible_department_id)
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
ROUTE = route(RouteInput(category=PLAIN, taluka="Loha", description="road broken", now=NOW), DOMAIN, PROFILES, TIERS)


def prec(dept, n=5):
    return [Precedent(grievance_id=f"G{i}", category_id=PLAIN.category_id, department_id=dept, similarity=0.8,
                      resolution_days=3, outcome="Closed", citizen_feedback="Satisfied", sla_days=5, sensitive=False,
                      complaint_text="x") for i in range(n)]


def llm(**kw):
    base = dict(category_id=PLAIN.category_id, department_id=PLAIN.responsible_department_id, priority=ROUTE.priority,
                sensitive=False, confidence=0.95, reasoning_summary="matches road damage")
    base.update(kw)
    return FakeLLM({AuditLLM: [AuditLLM(**base)]})


IDENTITY = ConformalCalibrator()


def run(fake, precedents=None, calibrator=IDENTITY, classifier_conf=0.9):
    return audit(text="road broken near Loha", category=PLAIN, route=ROUTE, classifier_conf=classifier_conf,
                 precedents=precedents if precedents is not None else prec(PLAIN.responsible_department_id),
                 llm=fake, calibrator=calibrator, domain=DOMAIN, profiles=PROFILES, tiers=TIERS)


def test_agree_high_confidence_no_review():
    r = run(llm())
    assert r.agree and not r.needs_review and r.confidence >= 0.7 and r.label == "recommendation"
    assert r.routing_fcaw.function == "routing_confidence"


def test_department_disagreement_reviews():
    r = run(llm(department_id=OTHER.responsible_department_id))
    assert not r.agree and r.needs_review and "department" in r.disagreements


def test_category_disagreement_reviews():
    r = run(llm(category_id=OTHER.category_id))
    assert r.needs_review and "category" in r.disagreements


def test_sensitivity_mismatch_always_reviews():
    r = run(llm(sensitive=True, confidence=0.99))
    assert r.needs_review and "sensitivity" in r.disagreements


def test_one_level_priority_difference_tolerated():
    order = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    i = order.index(ROUTE.priority.value)
    neighbour = order[i - 1] if i > 0 else order[i + 1]
    assert not run(llm(priority=neighbour)).needs_review


def test_llm_failure_reviews():
    r = run(FakeLLM({}, raise_error=LLMError("timeout")))
    assert r.llm_failed and r.needs_review and not r.agree


def test_weak_precedents_lower_confidence():
    strong = run(llm())
    weak = run(llm(), precedents=prec(OTHER.responsible_department_id))
    assert weak.confidence < strong.confidence


def test_conformal_monotone_and_bounded():
    cal = ConformalCalibrator.fit([0.2, 0.4, 0.5, 0.7, 0.8, 0.9, 0.95], [False, False, True, True, True, True, True])
    xs = [0.0, 0.3, 0.5, 0.75, 1.0]
    ys = [cal.confidence(x) for x in xs]
    assert ys == sorted(ys) and all(0 <= y <= 1 for y in ys)


def test_conformal_save_load(tmp_path):
    cal = ConformalCalibrator.fit([0.5, 0.9], [True, True])
    cal.save(tmp_path / "c.json")
    assert ConformalCalibrator.load(tmp_path / "c.json").confidence(0.7) == cal.confidence(0.7)


def test_uncalibrated_is_identity():
    assert ConformalCalibrator().confidence(0.42) == pytest.approx(0.42)


def _fit(n_correct, n_wrong):
    import random

    rng = random.Random(0)
    scores = [rng.uniform(0.6, 1.0) for _ in range(n_correct)] + [rng.uniform(0.2, 0.7) for _ in range(n_wrong)]
    return ConformalCalibrator.fit(scores, [True] * n_correct + [False] * n_wrong)


def test_one_class_fit_is_skipped_and_returns_raw():
    cal = _fit(800, 0)
    assert not cal.applies and cal.status == "skipped (degenerate)"
    assert cal.confidence(0.63) == pytest.approx(0.63)  # never 0 because of a one-class fit


def test_small_fit_is_skipped():
    cal = _fit(30, 10)
    assert not cal.applies and cal.confidence(0.5) == pytest.approx(0.5)


def test_valid_fit_applies_and_is_monotone():
    cal = _fit(60, 20)
    assert cal.applies and cal.status == "applied"
    ys = [cal.confidence(x) for x in (0.3, 0.6, 0.8, 0.95)]
    assert ys == sorted(ys)


def test_counts_survive_save_load_and_legacy_file_is_skipped(tmp_path):
    cal = _fit(60, 20)
    cal.save(tmp_path / "c.json")
    again = ConformalCalibrator.load(tmp_path / "c.json")
    assert again.applies and again.confidence(0.8) == cal.confidence(0.8)
    (tmp_path / "legacy.json").write_text('{"nonconformity": [0.01, 0.02]}', encoding="utf-8")
    assert not ConformalCalibrator.load(tmp_path / "legacy.json").applies


def test_degenerate_calibration_logged(tmp_path, caplog):
    _fit(100, 0).save(tmp_path / "c.json")
    with caplog.at_level("WARNING"):
        ConformalCalibrator.load(tmp_path / "c.json")
    assert "calibration: skipped (degenerate)" in caplog.text


def test_audit_reports_calibration_status():
    r = run(llm(), calibrator=_fit(800, 0))
    assert r.calibration == "skipped (degenerate)" and "calibration: skipped (degenerate)" in r.reason


def weak(dept, sim):
    return [p.model_copy(update={"similarity": sim, "department_id": dept}) for p in prec(dept)]


def test_irrelevant_precedents_are_missing_not_disagreement():
    r = run(llm(), precedents=weak(OTHER.responsible_department_id, 0.22), classifier_conf=0.99)
    assert r.routing_fcaw.dropped_signals == ["precedent_agreement"]
    assert r.confidence == pytest.approx((0.99 + 0.95) / 2)
    assert "no relevant precedent" in r.reason and "0.22" in r.reason


def test_relevant_precedents_for_other_department_count_against():
    missing = run(llm(), precedents=weak(OTHER.responsible_department_id, 0.22), classifier_conf=0.99)
    against = run(llm(), precedents=weak(OTHER.responsible_department_id, 0.8), classifier_conf=0.99)
    assert against.routing_fcaw.dropped_signals == [] and against.routing_fcaw.signals["precedent_agreement"] == 0.0
    assert against.confidence < missing.confidence and against.needs_review


def test_no_precedents_at_all_is_missing():
    r = run(llm(), precedents=[], classifier_conf=0.99)
    assert r.routing_fcaw.dropped_signals == ["precedent_agreement"]


def test_floor_comes_from_domain_config():
    assert DOMAIN.precedent_similarity_floor == 0.35


def test_floor_depends_on_embedder():
    assert DOMAIN.similarity_floor("bm25") == 0.2
    assert DOMAIN.similarity_floor("gemini") == 0.35 and DOMAIN.similarity_floor("local") == 0.35


def test_bm25_floor_keeps_moderate_lexical_match_as_evidence():
    weakish = weak(PLAIN.responsible_department_id, 0.27)
    dense = run(llm(), precedents=weakish)
    r = audit(text="road broken near Loha", category=PLAIN, route=ROUTE, classifier_conf=0.9, precedents=weakish,
              llm=llm(), calibrator=IDENTITY, domain=DOMAIN, profiles=PROFILES, tiers=TIERS, similarity_floor=0.2)
    assert dense.routing_fcaw.dropped_signals == ["precedent_agreement"]
    assert r.routing_fcaw.dropped_signals == [] and r.routing_fcaw.signals["precedent_agreement"] == 1.0


def test_routing_samples_score_wrong_department_lower():
    """A proposed department the precedents do not support scores lower and is labelled wrong."""
    from app.core.auditor import RoutingSample, routing_samples

    class Mem:
        def similar(self, text, k=5):
            return prec(PLAIN.responsible_department_id, 5)

    samples = [RoutingSample(text="road broken", proposed_department_id=PLAIN.responsible_department_id, correct=True),
               RoutingSample(text="road broken", proposed_department_id=OTHER.responsible_department_id, correct=False)]
    scores, correct = routing_samples(Mem(), samples, PROFILES, TIERS)
    assert correct == [True, False]
    assert scores[0] > scores[1]


def test_calibration_with_wrong_routes_applies():
    scores = [0.9] * 40 + [0.3] * 12
    correct = [True] * 40 + [False] * 12
    cal = ConformalCalibrator.fit(scores, correct)
    assert cal.applies and cal.status == "applied"
    assert cal.confidence(0.95) >= cal.confidence(0.2)


def test_shipped_calibration_is_not_degenerate():
    """The committed calibration file includes labelled wrong routes (test set), so it actually applies."""
    cal = ConformalCalibrator.load(REPO_ROOT / "config" / "district" / "auditor_calibration.json")
    assert cal.n_wrong >= 10 and cal.applies


def test_calibration_never_raises_confidence_above_raw():
    cal = _fit(60, 20)
    for x in (0.1, 0.4, 0.65, 0.8, 0.99):
        assert cal.confidence(x) <= x + 1e-9


def test_score_reached_by_known_wrong_routes_is_capped():
    """If most labelled wrong routes score >= raw, confidence is pulled well below raw (-> human review)."""
    scores = [0.9] * 50 + [0.75] * 9 + [0.2] * 3
    cal = ConformalCalibrator.fit(scores, [True] * 50 + [False] * 12)
    assert cal.confidence(0.74) < 0.3          # 9 of 12 wrong routes score at least this
    assert cal.confidence(0.8) == pytest.approx(0.8)  # above every wrong route: raw stands
