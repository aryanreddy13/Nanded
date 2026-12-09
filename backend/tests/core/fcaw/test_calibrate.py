import math

import numpy as np
import pytest

from app.core.fcaw.calibrate import LogisticRegression, fcaw_weights_from_labels


def data(n=400, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.uniform(0, 1, size=(n, 3))
    logits = 6 * X[:, 0] + 2 * X[:, 1] + 0 * X[:, 2] - 4
    y = (rng.uniform(size=n) < 1 / (1 + np.exp(-logits))).astype(int)
    return X, y


def test_logreg_recovers_signal_ordering():
    X, y = data()
    m = LogisticRegression(l2=1e-3).fit(X, y)
    assert m.coef_[0] > m.coef_[1] > abs(m.coef_[2])
    p = m.predict_proba(X)
    assert p.shape == (400,) and ((p >= 0) & (p <= 1)).all()
    assert ((p > 0.5) == y).mean() > 0.75


def test_logreg_separable_data_stays_finite():
    X = np.array([[0.0], [0.1], [0.9], [1.0]])
    m = LogisticRegression(l2=1e-2).fit(X, [0, 0, 1, 1])
    assert np.isfinite(m.coef_).all() and m.predict_proba(np.array([[0.95]]))[0] > 0.9


def test_logreg_validates_input():
    with pytest.raises(ValueError):
        LogisticRegression().fit(np.zeros((3, 2)), [0, 1])
    with pytest.raises(ValueError):
        LogisticRegression().fit(np.zeros((3, 2)), [0, 0, 0])  # one class only


def test_fcaw_weights_nonnegative_sum_to_one_and_ordered():
    X, y = data()
    w = fcaw_weights_from_labels(["semantic", "geo", "time"], X, y)
    assert set(w) == {"semantic", "geo", "time"}
    assert math.isclose(sum(w.values()), 1.0) and all(v >= 0 for v in w.values())
    assert w["semantic"] > w["geo"] >= w["time"]
