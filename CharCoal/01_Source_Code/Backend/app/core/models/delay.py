"""Delay-risk model: Kaplan-Meier time-to-resolution, stratified by category, in numpy.

Open cases are right-censored (we know they took *at least* this long), never dropped or counted as
resolved. KaplanMeier mirrors lifelines' KaplanMeierFitter API (fit / survival_function_at_times /
median_survival_time_), so lifelines can be swapped back in. Outputs are recommendations (RULE-7).
"""
import json
import math
import random
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timedelta

import numpy as np
from pydantic import BaseModel

ALL = "__all__"


class DelayEstimate(BaseModel):
    """ETA and SLA-breach probability for an open grievance. A recommendation (RULE-7), never a deadline."""
    expected_days: float      # conditional median total time to resolution
    eta_low: date             # conditional 25th percentile
    eta_high: date            # conditional 75th percentile
    p_miss: float             # P(unresolved at SLA | unresolved now)
    label: str = "recommendation"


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

    def conditional_quantile(self, q: float, given: float) -> float:
        """Smallest event time t >= given with S(t)/S(given) <= 1 - q; the last observed time when never reached
        (heavily censored tail)."""
        s_given = float(self.survival_function_at_times([given])[0])
        if s_given <= 0 or not len(self.timeline_):
            return float(given)
        for t, s in zip(self.timeline_, self.survival_):
            if t >= given and s / s_given <= 1 - q:
                return float(t)
        return float(max(given, self.timeline_[-1]))

    def survival_function_at_times(self, times: Iterable[float]) -> np.ndarray:
        t = np.asarray(list(times), dtype=float)
        idx = np.searchsorted(self.timeline_, t, side="right") - 1  # last event time <= t
        return np.where(idx >= 0, self.survival_[np.clip(idx, 0, None)] if len(self.survival_) else 1.0, 1.0)


class DelayModel:
    """Per-category KM, falling back to the pooled curve when a category has fewer than min_cases (default 10:
    the district history has ~27 cases per category, 20 pooled most of them and lost the category signal)."""

    def __init__(self, min_cases: int = 10):
        self.min_cases = min_cases
        self.curves: dict[str, KaplanMeier] = {}
        self.category_median: dict[str, float] = {}
        self.department_median: dict[str, float] = {}

    def fit(self, cases: Iterable[dict]) -> "DelayModel":
        """cases: dicts with category_id, duration_days (to resolution, or to now if open), resolved, and
        optionally department_id (for the department delay-history signal)."""
        groups: dict[str, list[tuple[float, bool]]] = defaultdict(list)
        depts: dict[str, list[float]] = defaultdict(list)
        for c in cases:
            row = (float(c["duration_days"]), bool(c["resolved"]))
            groups[c["category_id"]].append(row)
            groups[ALL].append(row)
            if c.get("department_id"):
                depts[c["department_id"]].append(row)
        for key, rows in groups.items():
            if key == ALL or len(rows) >= self.min_cases:
                d, e = zip(*rows)
                self.curves[key] = KaplanMeier().fit(d, e)
        self.category_median = {k: _km_median(rows) for k, rows in groups.items() if k != ALL}
        self.department_median = {k: _km_median(rows) for k, rows in depts.items()}
        return self

    def predict(self, category_id: str, days_open: float, sla_days: float, submitted_at: datetime) -> DelayEstimate:
        km = self.curves.get(self.stratum(category_id))
        start = submitted_at.date() if isinstance(submitted_at, datetime) else submitted_at
        if km is None:
            mid = max(float(days_open), float(sla_days))
            return DelayEstimate(expected_days=mid, eta_low=start + timedelta(days=days_open),
                                 eta_high=start + timedelta(days=math.ceil(mid * 1.5)), p_miss=0.5)
        lo, mid, hi = (km.conditional_quantile(q, days_open) for q in (0.25, 0.5, 0.75))
        return DelayEstimate(expected_days=mid, eta_low=start + timedelta(days=math.floor(lo)),
                             eta_high=start + timedelta(days=math.ceil(hi)),
                             p_miss=self.breach_probability(category_id, days_open, sla_days))

    def to_json(self) -> str:
        return json.dumps({"min_cases": self.min_cases,
                           "curves": {k: {"t": km.timeline_.tolist(), "s": km.survival_.tolist(), "n": km.n_}
                                      for k, km in self.curves.items()},
                           "category_median": self.category_median, "department_median": self.department_median})

    @classmethod
    def from_json(cls, raw: str) -> "DelayModel":
        d = json.loads(raw)
        m = cls(min_cases=d["min_cases"])
        for k, c in d["curves"].items():
            km = KaplanMeier()
            km.timeline_, km.survival_, km.n_ = np.asarray(c["t"], float), np.asarray(c["s"], float), c["n"]
            below = np.nonzero(km.survival_ <= 0.5)[0]
            km.median_survival_time_ = float(km.timeline_[below[0]]) if len(below) else math.inf
            m.curves[k] = km
        m.category_median, m.department_median = d.get("category_median", {}), d.get("department_median", {})
        return m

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


def _km_median(rows: list[tuple[float, bool]]) -> float:
    """KM median; when the curve never reaches 0.5 (mostly open), the longest observed duration."""
    d, e = zip(*rows)
    km = KaplanMeier().fit(d, e)
    return float(km.median_survival_time_) if math.isfinite(km.median_survival_time_) else float(max(d))


def cases_from_history(cases, as_of: date) -> list[dict]:
    """Resolved: duration to resolution. Open: duration to as_of, censored (resolved=False), never dropped."""
    out = []
    for c in cases:
        end = c.resolution_date or as_of
        out.append({"category_id": c.category_id, "department_id": c.department_id, "sla_days": c.sla_days,
                    "duration_days": max(0, (end - c.submission_date).days), "resolved": c.resolution_date is not None})
    return out


def concordance_index(durations, predicted, events) -> float:
    """Harrell's C: over comparable pairs (i resolved, d_i < d_j), share where the prediction orders them the
    same way; prediction ties count 1/2."""
    d, p, e = (np.asarray(list(x), dtype=float) for x in (durations, predicted, events))
    num = den = 0.0
    for i in range(len(d)):
        if not e[i]:
            continue
        later = d > d[i]
        den += later.sum()
        num += (p[later] > p[i]).sum() + 0.5 * (p[later] == p[i]).sum()
    return float(num / den) if den else 0.5


def mean_holdout_c_index(rows: list[dict], frac: float = 0.2, seeds: Iterable[int] = range(5)) -> float:
    vals = [holdout_c_index(rows, frac, s) for s in seeds]
    return float(sum(vals) / len(vals))


def holdout_c_index(rows: list[dict], frac: float = 0.2, seed: int = 0) -> float:
    rng = random.Random(seed)
    idx = list(range(len(rows)))
    rng.shuffle(idx)
    cut = max(1, int(len(idx) * frac))
    test, train = [rows[i] for i in idx[:cut]], [rows[i] for i in idx[cut:]]
    m = DelayModel().fit(train)
    predicted = [m.predict(r["category_id"], 0, r.get("sla_days", 1), date(2000, 1, 1)).expected_days for r in test]
    return concordance_index([r["duration_days"] for r in test], predicted, [r["resolved"] for r in test])


def delay_risk_signals(model: DelayModel, category, officer_load: tuple[int, int] | None, days_open: float,
                       precedents_breached: tuple[int, int] | None) -> dict[str, float]:
    """FCAW delay_risk inputs, each in [0, 1]. Absent evidence (no officer, no precedents) is reported as 0 here;
    the caller passes such names as `missing` to the scorer so they are dropped, not counted."""
    def rel(value, values):
        top = max(values, default=0.0)
        return float(value) / top if top > 0 else 0.0
    dept = model.department_median.get(category.responsible_department_id, 0.0)
    comp = model.category_median.get(category.category_id, 0.0)
    open_n, cap = officer_load or (0, 0)
    breached, n = precedents_breached or (0, 0)
    sla = max(1, category.sla_days)
    return {
        "dept_delay_history": rel(dept, model.department_median.values()),
        "current_workload": min(1.0, open_n / cap) if cap else 0.0,
        "complexity": rel(comp, model.category_median.values()),
        "sla_remaining": min(1.0, max(0.0, days_open / sla)),  # 1 - remaining/sla
        "similar_cases": breached / n if n else 0.0,
    }


def blend_p_miss(km_p_miss: float, delay_risk_score: float, weight: float) -> float:
    return float(min(1.0, max(0.0, weight * km_p_miss + (1 - weight) * delay_risk_score)))
