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


def test_fit_weights_normalised_nonnegative():
    from app.core.fcaw.calibrate import fit_weights

    rng = np.random.default_rng(0)
    X = rng.random((300, 3))
    y = (X[:, 0] + 0.5 * X[:, 1] + rng.normal(0, 0.2, 300) > 0.8).astype(int)
    w = fit_weights(X, y, ["a", "b", "c"], prior={"a": 0.2, "b": 0.3, "c": 0.5})
    assert all(v >= 0 for v in w.values()) and sum(w.values()) == pytest.approx(1)


def test_fit_weights_recovers_dominant_signal():
    from app.core.fcaw.calibrate import fit_weights

    rng = np.random.default_rng(1)
    X = rng.random((400, 3))
    y = (X[:, 0] > 0.5).astype(int)
    w = fit_weights(X, y, ["a", "b", "c"], prior={"a": 1 / 3, "b": 1 / 3, "c": 1 / 3})
    assert max(w, key=w.get) == "a"


def test_degenerate_labels_keep_prior():
    from app.core.fcaw.calibrate import fit_weights

    prior = {"a": 0.7, "b": 0.3}
    X = np.random.default_rng(2).random((50, 2))
    assert fit_weights(X, np.zeros(50), ["a", "b"], prior=prior) == prior
    assert fit_weights(X[:5], np.array([0, 1, 0, 1, 0]), ["a", "b"], prior=prior) == prior  # too few labels


def test_partial_fit_keeps_unobserved_prior_mass():
    from app.core.fcaw.calibrate import merge_partial

    prior = {"a": 0.3, "b": 0.2, "c": 0.5}
    merged = merge_partial(prior, {"a": 0.25, "b": 0.75})  # only a, b observable
    assert merged["c"] == pytest.approx(0.5) and merged["b"] == pytest.approx(0.375) and sum(merged.values()) == pytest.approx(1)


def test_evaluate_auc_and_brier():
    from app.core.fcaw.calibrate import evaluate

    X = np.array([[0.9], [0.8], [0.2], [0.1]])
    m = evaluate({"a": 1.0}, X, np.array([1, 1, 0, 0]), ["a"])
    assert m["auc"] == pytest.approx(1.0) and m["n"] == 4 and m["brier"] == pytest.approx((0.01 + 0.04 + 0.04 + 0.01) / 4)
