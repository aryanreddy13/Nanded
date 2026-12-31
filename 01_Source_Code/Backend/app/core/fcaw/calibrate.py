"""Fit FCAW weights from labelled outcomes with an L2-regularised logistic regression in numpy
(Newton / IRLS). Replaces scikit-learn; same fit / predict_proba / coef_ shape."""
import numpy as np


class LogisticRegression:
    def __init__(self, l2: float = 1.0, max_iter: int = 100, tol: float = 1e-8):
        self.l2, self.max_iter, self.tol = l2, max_iter, tol

    def fit(self, X, y) -> "LogisticRegression":
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        if X.ndim != 2 or len(X) != len(y):
            raise ValueError("X must be 2-D with one row per label")
        if len(np.unique(y)) < 2:
            raise ValueError("need both classes to fit")
        Xb = np.hstack([np.ones((len(X), 1)), X])
        w = np.zeros(Xb.shape[1])
        reg = self.l2 * np.eye(Xb.shape[1])
        reg[0, 0] = 0.0  # never penalise the intercept
        for _ in range(self.max_iter):
            p = 1.0 / (1.0 + np.exp(-np.clip(Xb @ w, -35, 35)))
            grad = Xb.T @ (p - y) + reg @ w
            hess = (Xb * (p * (1 - p))[:, None]).T @ Xb + reg
            step = np.linalg.solve(hess + 1e-9 * np.eye(len(w)), grad)
            w -= step
            if np.abs(step).max() < self.tol:
                break
        self.intercept_, self.coef_ = float(w[0]), w[1:]
        return self

    def predict_proba(self, X) -> np.ndarray:
        z = np.asarray(X, dtype=float) @ self.coef_ + self.intercept_
        return 1.0 / (1.0 + np.exp(-np.clip(z, -35, 35)))


def fcaw_weights_from_labels(signal_names: list[str], X, y, l2: float = 1.0) -> dict[str, float]:
    """Non-negative weights summing to 1, proportional to each signal's positive coefficient.
    Signals with no positive association get weight 0; if none do, fall back to equal weights."""
    coef = np.clip(LogisticRegression(l2=l2).fit(X, y).coef_, 0, None)
    total = coef.sum()
    if total <= 0:
        return {n: 1.0 / len(signal_names) for n in signal_names}
    return {n: float(c / total) for n, c in zip(signal_names, coef)}


MIN_LABELS = 20


def fit_weights(X, y, signal_names: list[str], prior: dict[str, float], l2: float = 1.0) -> dict[str, float]:
    """Calibrated weights for one FCAW function. Keeps the prior when the labels cannot support a fit (one class,
    fewer than MIN_LABELS, or no signal positively associated with the outcome)."""
    y = np.asarray(y, dtype=float)
    if len(y) < MIN_LABELS or len(np.unique(y)) < 2:
        return dict(prior)
    coef = np.clip(LogisticRegression(l2=l2).fit(X, y).coef_, 0, None)
    if coef.sum() <= 0:
        return dict(prior)
    return {n: float(c / coef.sum()) for n, c in zip(signal_names, coef)}


def merge_partial(prior: dict[str, float], fitted_observed: dict[str, float]) -> dict[str, float]:
    """Only some signals are observable in the labelled data: they share their prior total mass in the fitted
    proportions; unobservable signals keep their prior weights."""
    mass = sum(prior[n] for n in fitted_observed)
    out = dict(prior)
    for n, w in fitted_observed.items():
        out[n] = mass * w
    return out


def _auc(scores: np.ndarray, y: np.ndarray) -> float | None:
    pos, neg = scores[y == 1], scores[y == 0]
    if not len(pos) or not len(neg):
        return None
    ranks = np.empty(len(scores))
    order = np.argsort(scores, kind="mergesort")
    s_sorted = scores[order]
    i = 0
    while i < len(scores):  # average ranks for ties
        j = i
        while j + 1 < len(scores) and s_sorted[j + 1] == s_sorted[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[y == 1].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def evaluate(weights: dict[str, float], X, y, signal_names: list[str]) -> dict:
    """AUC (ranking) and Brier score (the FCAW score read as a probability) of a weight set on labelled data."""
    X, y = np.asarray(X, dtype=float), np.asarray(y, dtype=float)
    w = np.array([weights.get(n, 0.0) for n in signal_names])
    total = w.sum()
    s = X @ (w / total if total > 0 else w)
    auc = _auc(s, y)
    return {"auc": None if auc is None else round(auc, 4), "brier": round(float(np.mean((s - y) ** 2)), 4), "n": int(len(y))}
