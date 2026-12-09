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
