import math

import numpy as np
import pytest

from app.core.models.delay import DelayModel, KaplanMeier


def test_km_textbook_example():
    # durations, event=1 resolved, 0 censored (still open)
    km = KaplanMeier().fit([1, 2, 2, 3, 4, 5], [1, 1, 0, 1, 0, 1])
    s = km.survival_function_at_times([0, 1, 2, 3, 4, 5, 10])
    assert np.allclose(s, [1, 5 / 6, 2 / 3, 4 / 9, 4 / 9, 0, 0])
    assert km.median_survival_time_ == 3


def test_km_all_censored_never_drops():
    km = KaplanMeier().fit([3, 5, 8], [0, 0, 0])
    assert np.allclose(km.survival_function_at_times([1, 10]), [1, 1])
    assert math.isinf(km.median_survival_time_)


def test_km_rejects_bad_input():
    with pytest.raises(ValueError):
        KaplanMeier().fit([1, -2], [1, 1])
    with pytest.raises(ValueError):
        KaplanMeier().fit([1, 2], [1])


def cases(cat, durations, events, sla=5):
    return [{"category_id": cat, "duration_days": d, "resolved": bool(e), "sla_days": sla} for d, e in zip(durations, events)]


def test_delay_model_stratified_by_category():
    data = cases("FAST", [1, 1, 2, 2, 2, 3] * 3, [1] * 18) + cases("SLOW", [8, 9, 10, 12, 15, 20] * 3, [1] * 18)
    m = DelayModel(min_cases=10).fit(data)
    assert m.breach_probability("SLOW", days_open=0, sla_days=5) > 0.9
    assert m.breach_probability("FAST", days_open=0, sla_days=5) < 0.1


def test_delay_model_conditional_on_days_open():
    m = DelayModel(min_cases=5).fit(cases("C", [1, 2, 3, 4, 6, 7, 8, 9, 10, 12], [1] * 10))
    assert m.breach_probability("C", days_open=5, sla_days=5) == pytest.approx(1.0)
    assert 0 < m.breach_probability("C", days_open=0, sla_days=5) < 1


def test_delay_model_sparse_category_uses_global_and_unknown_is_global():
    data = cases("BIG", list(range(1, 31)), [1] * 30) + cases("TINY", [100, 100], [1, 1])
    m = DelayModel(min_cases=10).fit(data)
    assert m.stratum("TINY") == "__all__" and m.stratum("NEW") == "__all__" and m.stratum("BIG") == "BIG"
    assert m.breach_probability("NEW", 0, 5) == m.breach_probability("TINY", 0, 5)


def test_open_cases_are_censored_not_resolved():
    resolved_only = DelayModel(min_cases=1).fit(cases("C", [2, 2, 2], [1, 1, 1]))
    with_open = DelayModel(min_cases=1).fit(cases("C", [2, 2, 2], [1, 1, 1]) + cases("C", [30, 30, 30], [0, 0, 0]))
    assert with_open.breach_probability("C", 0, 5) > resolved_only.breach_probability("C", 0, 5)


# ---- Task 2.4: history input, predictions, ETA, concordance, persistence, FCAW blend

from datetime import date, datetime, timedelta, timezone  # noqa: E402

from sqlmodel import Session, SQLModel, create_engine, select  # noqa: E402

from app.config import REPO_ROOT  # noqa: E402
from app.core.fcaw.profiles import load_profiles  # noqa: E402
from app.core.models.delay import (  # noqa: E402
    DelayEstimate, blend_p_miss, cases_from_history, concordance_index, delay_risk_signals, holdout_c_index, mean_holdout_c_index,
)
from app.db.models import HistoricalCase  # noqa: E402
from app.db.seed import seed_domain  # noqa: E402
from app.domain.loader import load_domain  # noqa: E402

DOMAIN = load_domain("district", REPO_ROOT)
PROFILES, TIERS = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")


@pytest.fixture(scope="module")
def history():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed_domain(s, DOMAIN)
        return list(s.exec(select(HistoricalCase)))


def test_cases_from_history_censors_open(history):
    as_of = max(c.submission_date for c in history) + timedelta(days=1)
    rows = cases_from_history(history, as_of)
    assert len(rows) == len(history)
    open_rows = [r for r, c in zip(rows, history) if c.resolution_date is None]
    assert open_rows and all(not r["resolved"] for r in open_rows)  # open = censored, never dropped
    c0 = next(c for c in history if c.resolution_date is None)
    r0 = rows[history.index(c0)]
    assert r0["duration_days"] == (as_of - c0.submission_date).days and r0["department_id"] == c0.department_id


def test_p_miss_increases_with_days_open():
    m = DelayModel(min_cases=5).fit(cases("C", [1, 1, 2, 2, 3, 4, 6, 8, 9, 12] * 2, [1] * 20))
    t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
    ps = [m.predict("C", days_open=d, sla_days=5, submitted_at=t0).p_miss for d in (0, 2, 4)]
    assert ps == sorted(ps) and ps[0] < ps[-1]


def test_eta_range_ordered_and_labelled():
    m = DelayModel(min_cases=5).fit(cases("C", list(range(1, 21)), [1] * 20))
    t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
    e = m.predict("C", days_open=0, sla_days=5, submitted_at=t0)
    assert isinstance(e, DelayEstimate) and e.label == "recommendation"
    assert t0.date() <= e.eta_low <= (t0 + timedelta(days=e.expected_days)).date() <= e.eta_high
    later = m.predict("C", days_open=10, sla_days=5, submitted_at=t0)
    assert later.expected_days >= 10  # conditional on still being open after 10 days


def test_concordance_index_basics():
    assert concordance_index([1, 2, 3], [1, 2, 3], [1, 1, 1]) == 1.0
    assert concordance_index([1, 2, 3], [3, 2, 1], [1, 1, 1]) == 0.0
    assert concordance_index([1, 2, 3], [5, 5, 5], [1, 1, 1]) == 0.5


def test_c_index_above_half(history):
    as_of = max(c.submission_date for c in history) + timedelta(days=1)
    c = mean_holdout_c_index(cases_from_history(history, as_of), frac=0.2, seeds=range(5))
    assert c > 0.5, c


def test_json_roundtrip():
    m = DelayModel(min_cases=5).fit(cases("C", list(range(1, 21)), [1] * 20))
    again = DelayModel.from_json(m.to_json())
    assert again.breach_probability("C", 2, 5) == m.breach_probability("C", 2, 5)


def test_delay_risk_signals_and_blend(history):
    as_of = max(c.submission_date for c in history) + timedelta(days=1)
    m = DelayModel().fit(cases_from_history(history, as_of))
    cat = next(c for c in DOMAIN.categories.values() if not c.sensitive)
    sig = delay_risk_signals(m, cat, officer_load=(9, 10), days_open=cat.sla_days, precedents_breached=(2, 5))
    assert set(sig) == set(PROFILES["delay_risk"].weights)
    assert all(0 <= v <= 1 for v in sig.values())
    assert sig["current_workload"] == pytest.approx(0.9) and sig["sla_remaining"] == pytest.approx(1.0)
    assert sig["similar_cases"] == pytest.approx(0.4)
    assert blend_p_miss(0.2, 0.6, weight=0.5) == pytest.approx(0.4)
