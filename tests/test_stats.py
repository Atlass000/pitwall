"""Each estimator is checked against a hand calculation or an independent implementation."""
import json

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sp

from pitwall.config import REPORTS
from pitwall.stats import data, hmm, kalman, overtaking, report, survival


def test_kaplan_meier_by_hand():
    k = survival.kaplan_meier([1, 2, 2, 3, 4], [1, 1, 0, 1, 0])
    np.testing.assert_allclose(k["s"], [1, .8, .6, .3])
    assert survival.median_life(k) == 3
    assert survival.restricted_mean(k, 4) == pytest.approx(1 + .8 + .6 + .3)


def test_kaplan_meier_matches_scipy():
    rng = np.random.default_rng(0)
    t, c = rng.integers(1, 40, 300), rng.random(300) < .6
    ours = survival.kaplan_meier(t, c)
    theirs = sp.ecdf(sp.CensoredData.right_censored(t, ~c)).sf
    np.testing.assert_allclose(ours["s"][1:], theirs.evaluate(ours["t"][1:]), atol=1e-12)
    band = theirs.confidence_interval(method="log-log")
    inside = ours["s"][1:] > 0
    np.testing.assert_allclose(ours["low"][1:][inside], band.low.evaluate(ours["t"][1:])[inside], atol=1e-9)


def test_competing_causes_add_up_to_everyone_who_left():
    rng = np.random.default_rng(1)
    t, cause = rng.integers(1, 30, 400), rng.integers(0, 3, 400)
    a = survival.aalen_johansen(t, cause, (1, 2))
    k = survival.kaplan_meier(t, cause > 0)
    np.testing.assert_allclose(a[1] + a[2], 1 - k["s"], atol=1e-12)


def test_rank_correlations_and_false_discovery_match_scipy():
    rng = np.random.default_rng(2)
    a, b = rng.integers(0, 12, 20), rng.integers(0, 12, 20)
    assert overtaking.spearman(a, b) == pytest.approx(sp.spearmanr(a, b).statistic)
    assert overtaking.kendall(a, b) == pytest.approx(sp.kendalltau(a, b).statistic)
    p = rng.random(30) ** 2
    np.testing.assert_allclose(data.benjamini_hochberg(p), sp.false_discovery_control(p))


def test_hidden_markov_filter_matches_enumeration():
    m = dict(start=np.array([.7, .3]), trans=np.array([[.9, .1], [.3, .7]]), mean=np.array([0, 1.]), sd=np.array([.5, .8]))
    x = np.array([.1, .9, 1.2, -.2])
    paths = np.array(np.meshgrid(*[[0, 1]] * 4, indexing="ij")).reshape(4, -1).T
    weight = np.array([m["start"][p[0]] * np.prod([m["trans"][a, b] for a, b in zip(p, p[1:])]) * np.prod(sp.norm.pdf(x, m["mean"][p], m["sd"][p])) for p in paths])
    exact = np.array([[weight[paths[:, t] == s].sum() for s in (0, 1)] for t in range(4)]) / weight.sum()
    np.testing.assert_allclose(hmm.smooth(x, m), exact, atol=1e-10)
    np.testing.assert_allclose(hmm.forward(x, m)[-1], exact[-1], atol=1e-10)


def test_kalman_smoother_equals_the_joint_gaussian_answer():
    rng = np.random.default_rng(3)
    n, F, Q, H, R = 12, np.array([[1, .5], [0, 1.]]), np.diag([.02, .1]), np.array([[1., 0]]), np.array([[.3]])
    m0, P0 = np.array([0., 1.]), np.eye(2)
    y = rng.normal(size=(n, 1)).cumsum(0)
    ms, Ps, ll = kalman.linear_filter(y, F, Q, H, R, m0, P0)
    s, S = kalman.rts(ms, Ps, [F] * (n - 1), [Q] * (n - 1))
    # Same answer from one big Gaussian over all states.
    A = np.eye(2 * n)
    for k in range(1, n):
        A[2 * k:2 * k + 2, 2 * k - 2:2 * k] = -F
    inv = np.linalg.inv(A)
    noise = np.zeros((2 * n, 2 * n))
    for k in range(n):
        noise[2 * k:2 * k + 2, 2 * k:2 * k + 2] = Q if k else P0
    cov, mean = inv @ noise @ inv.T, inv[:, :2] @ m0
    G = np.kron(np.eye(n), H)
    V = G @ cov @ G.T + R[0, 0] * np.eye(n)
    gain = cov @ G.T @ np.linalg.inv(V)
    np.testing.assert_allclose(s.ravel(), mean + gain @ (y.ravel() - G @ mean), atol=1e-9)
    np.testing.assert_allclose(np.concatenate([np.diag(v) for v in S]), np.diag(cov - gain @ G @ cov), atol=1e-9)
    assert ll == pytest.approx(sp.multivariate_normal(G @ mean, V).logpdf(y.ravel()))


def test_ljung_box_tells_noise_from_a_trend():
    noise = np.random.default_rng(4).normal(size=2000)
    assert kalman.ljung_box(noise)[1] > .01
    assert kalman.ljung_box(np.convolve(noise, np.ones(4), "valid"))[1] < 1e-6


def test_race_bootstrap_resamples_races_not_rows():
    # Rows inside a race are copies, so the interval must match the one from the race means alone.
    v = np.random.default_rng(5).normal(size=30)
    f = pd.DataFrame(dict(race=np.repeat(np.arange(30), 50), v=np.repeat(v, 50)))
    low, high = data.race_bootstrap(f, "race", lambda d: d.v.mean(), 2000)
    assert high - low == pytest.approx(2 * 1.96 * v.std() / np.sqrt(30), rel=.1)


def test_retirement_words():
    assert [data.classify_reason(v) for v in ("Engine", "Collision", "Illness", "", None, "Something new")] == ["mechanical", "accident", "other", None, None, "unlisted"]


def test_report_values_are_plain_json():
    assert report.plain(dict(a=np.float64(np.inf), b=np.arange(2), c=np.bool_(True), d=1.23456789)) == dict(a=None, b=[0, 1], c=True, d=1.23457)


def test_published_report_is_complete():
    r = json.loads((REPORTS / "statistics.json").read_text())
    assert set(r) == set(report.STUDIES)
    assert r["overtaking"]["significant_after_correction"] == []  # stated in docs/MATHEMATICS.md
    assert r["cautions"]["f1_four_state_minus_rule"]["value"] < 0
