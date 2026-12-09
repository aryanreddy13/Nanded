"""Delay-risk model: Kaplan-Meier time-to-resolution, stratified by category, in numpy.

Open cases are right-censored (we know they took *at least* this long), never dropped or counted as
resolved. KaplanMeier mirrors lifelines' KaplanMeierFitter API (fit / survival_function_at_times /
median_survival_time_), so lifelines can be swapped back in. Outputs are recommendations (RULE-7).
"""
import math
from collections import defaultdict
from collections.abc import Iterable

import numpy as np

ALL = "__all__"


class KaplanMeier:
    def fit(self, durations: Iterable[float], event_observed: Iterable[int | bool]) -> "KaplanMeier":
        d = np.asarray(list(durations), dtype=float)
        e = np.asarray(list(event_observed), dtype=bool)
        if d.shape != e.shape:
            raise ValueError("durations and event_observed must have the same length")
        if (d < 0).any() or not np.isfinite(d).all():
            raise ValueError("durations must be finite and >= 0")
        times = np.unique(d[e])
        at_risk = np.array([(d >= t).sum() for t in times], dtype=float)
        deaths = np.array([((d == t) & e).sum() for t in times], dtype=float)
        self.timeline_ = times
        self.survival_ = np.cumprod(1.0 - deaths / at_risk) if len(times) else np.array([])
        below = np.nonzero(self.survival_ <= 0.5)[0]
        self.median_survival_time_ = float(times[below[0]]) if len(below) else math.inf
        self.n_ = len(d)
        return self

    def survival_function_at_times(self, times: Iterable[float]) -> np.ndarray:
        t = np.asarray(list(times), dtype=float)
        idx = np.searchsorted(self.timeline_, t, side="right") - 1  # last event time <= t
        return np.where(idx >= 0, self.survival_[np.clip(idx, 0, None)] if len(self.survival_) else 1.0, 1.0)


class DelayModel:
    """Per-category KM, falling back to the pooled curve when a category has fewer than min_cases."""

    def __init__(self, min_cases: int = 20):
        self.min_cases = min_cases
        self.curves: dict[str, KaplanMeier] = {}

    def fit(self, cases: Iterable[dict]) -> "DelayModel":
        """cases: dicts with category_id, duration_days (to resolution, or to now if open), resolved."""
        groups: dict[str, list[tuple[float, bool]]] = defaultdict(list)
        for c in cases:
            row = (float(c["duration_days"]), bool(c["resolved"]))
            groups[c["category_id"]].append(row)
            groups[ALL].append(row)
        for key, rows in groups.items():
            if key == ALL or len(rows) >= self.min_cases:
                d, e = zip(*rows)
                self.curves[key] = KaplanMeier().fit(d, e)
        return self

    def stratum(self, category_id: str) -> str:
        return category_id if category_id in self.curves else ALL

    def breach_probability(self, category_id: str, days_open: float, sla_days: float) -> float:
        """P(still unresolved at the SLA deadline | unresolved after days_open)."""
        km = self.curves.get(self.stratum(category_id))
        if km is None:
            return 0.5  # no history at all: maximally uncertain
        s_open, s_sla = km.survival_function_at_times([days_open, max(sla_days, days_open)])
        if s_open <= 0:
            return 1.0  # every similar case was resolved by now; this one is an outlier
        return float(min(1.0, s_sla / s_open))
