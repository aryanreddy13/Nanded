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
