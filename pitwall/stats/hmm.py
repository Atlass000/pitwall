"""Hidden Markov model: can green running and cautions be told apart from lap times alone?"""
import warnings

import numpy as np
import pandas as pd
from scipy.stats import norm

from ..etl import load
from .data import caution_windows, race_bootstrap

CAP = .8  # log ratio; a red-flag lap can last an hour and would otherwise own a state


def field_laps():
    """One row per race lap: field median pace against the race's fast laps, and the official label.

    truth = a caution window covers at least half of the field's median lap.
    """
    laps = load("laps")
    laps = laps[laps.session_key.isin(load("race_control").session_key) & laps.lap_duration.notna() & laps.date_start.notna()]
    g = laps.assign(end=laps.date_start + pd.to_timedelta(laps.lap_duration, unit="s")).groupby(["session_key", "lap_number"])
    f = g.agg(cars=("driver_number", "size"), pace=("lap_duration", "median"), start=("date_start", "median"), end=("end", "median")).reset_index()
    f = f[(f.cars >= 5) & (f.lap_number > 1)].reset_index(drop=True)
    f["x"] = np.log(f.pace / f.groupby("session_key").pace.transform(lambda s: s.quantile(.15))).clip(-.1, CAP)
    # Causal version: fast laps seen so far only.
    f["x_live"] = np.log(f.pace / f.groupby("session_key").pace.transform(lambda s: s.expanding().quantile(.15))).clip(-.1, CAP)
    cover = {k: np.zeros(len(f)) for k in ("SC", "VSC", "RED")}
    for w in caution_windows().itertuples():
        here = (f.session_key == w.session_key).to_numpy()
        both = (np.minimum(f.end, w.end) - np.maximum(f.start, w.start)).dt.total_seconds().clip(lower=0).to_numpy()
        cover[w.kind] += np.where(here, both, 0)
    length = (f.end - f.start).dt.total_seconds().to_numpy()
    for k in cover:
        f[k] = np.minimum(cover[k] / length, 1)
    f["truth"] = f[["SC", "VSC", "RED"]].sum(axis=1) >= .5
    f["kind"] = np.where(f.truth, f[["SC", "VSC", "RED"]].idxmax(axis=1), "GREEN")
    f["touched"] = f[["SC", "VSC", "RED"]].sum(axis=1) > 0
    return f


START = {2: ([.0, .3], [.03, .15]), 4: ([.0, .02, .1, .35], [.01, .02, .05, .15])}  # starting means and spreads of log slowdown


def fit_hmm(x, lengths, states=2):
    """Gaussian states by EM. No labels are used. States are returned from fastest to slowest; the slowest is read as caution."""
    from hmmlearn.hmm import GaussianHMM
    mean, sd = START[states]
    model = GaussianHMM(states, "diag", n_iter=300, tol=1e-4, init_params="", params="stmc", min_covar=1e-5)
    model.startprob_ = np.full(states, 1 / states)
    model.transmat_ = np.where(np.eye(states) > 0, .95, .05 / (states - 1))
    model.means_, model.covars_ = np.array(mean)[:, None], np.array(sd)[:, None] ** 2
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model.fit(np.asarray(x).reshape(-1, 1), lengths)
    order = np.argsort(model.means_[:, 0])
    return dict(start=model.startprob_[order], trans=model.transmat_[np.ix_(order, order)], mean=model.means_[order, 0], sd=np.sqrt(model.covars_.reshape(states, -1)[order, 0]))


def forward(x, m):
    """P(state | laps so far). The only version usable live."""
    b = norm.pdf(np.asarray(x)[:, None], m["mean"], m["sd"]) + 1e-300
    out = np.empty(b.shape)
    a = m["start"] * b[0]
    out[0] = a / a.sum()
    for t in range(1, len(b)):
        a = (out[t - 1] @ m["trans"]) * b[t]
        out[t] = a / a.sum()
    return out


def smooth(x, m):
    """P(state | whole race), forward-backward."""
    f = forward(x, m)
    out = f.copy()
    for t in range(len(f) - 2, -1, -1):
        ahead = f[t] @ m["trans"]
        out[t] = f[t] * (m["trans"] @ (out[t + 1] / ahead))
    return out


def score(truth, guess):
    tp, fp, fn = np.sum(truth & guess), np.sum(~truth & guess), np.sum(truth & ~guess)
    precision, recall = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    return np.array([precision, recall, 2 * tp / max(2 * tp + fp + fn, 1)])


def study(draws=1000):
    f = field_laps()
    keys = f.session_key.unique()
    for name in ("two", "two_live", "four", "four_live", "rule", "rule_live"):
        f[name] = False
    for key in keys:  # each race is scored by a model fitted on the others
        train, here = f[f.session_key != key], f.session_key == key
        lengths = train.groupby("session_key", sort=False).size().tolist()
        for states, name in ((2, "two"), (4, "four")):
            m = fit_hmm(train.x, lengths, states)
            f.loc[here, name] = smooth(f.x[here], m)[:, -1] > .5
            f.loc[here, name + "_live"] = forward(f.x_live[here], m)[:, -1] > .5
        cut = np.linspace(.03, .4, 38)
        for column, name in (("x", "rule"), ("x_live", "rule_live")):  # supervised comparator: one threshold chosen with the official labels
            best = cut[np.argmax([score(train.truth.to_numpy(), (train[column] > c).to_numpy())[2] for c in cut])]
            f.loc[here, name] = f[column][here] > best
    table = []
    for name, label in (("two", "HMM with 2 states"), ("four", "HMM with 4 states (added after the 2-state result)"), ("rule", "Single threshold tuned on official labels"),
                        ("two_live", "HMM with 2 states, laps so far only"), ("four_live", "HMM with 4 states, laps so far only"), ("rule_live", "Single threshold, laps so far only")):
        s = score(f.truth.to_numpy(), f[name].to_numpy())
        low, high = race_bootstrap(f, "session_key", lambda d: score(d.truth.to_numpy(), d[name].to_numpy()), draws)
        table.append(dict(method=label, **{k: dict(value=float(s[i]), low=float(low[i]), high=float(high[i])) for i, k in enumerate(("precision", "recall", "f1"))},
                          recall_by_kind={k: float(f[name][f.kind == k].mean()) for k in ("SC", "VSC", "RED")}))
    d_low, d_high = race_bootstrap(f, "session_key", lambda d: score(d.truth.to_numpy(), d.four.to_numpy())[2] - score(d.truth.to_numpy(), d.rule.to_numpy())[2], draws)
    m = fit_hmm(f.x, f.groupby("session_key", sort=False).size().tolist(), 4)
    wrong = f[f.four & ~f.truth]
    races = load("races").dropna(subset=["session_key"]).astype({"session_key": "int64"}).set_index("session_key")
    pick = 9947 if 9947 in keys else keys[0]
    show = f[f.session_key == pick]
    r = races.loc[pick]
    return dict(table=table, f1_four_state_minus_rule=dict(value=table[1]["f1"]["value"] - table[2]["f1"]["value"], low=float(d_low), high=float(d_high)), races=len(keys), laps=len(f), caution_laps=int(f.truth.sum()),
                laps_by_kind=f.kind.value_counts().to_dict(), false_alarms=dict(total=len(wrong), partly_covered=int(wrong.touched.sum()), races=wrong[~wrong.touched].session_key.map(races.race + " " + races.season.astype(str)).value_counts().head(6).to_dict()),
                model=dict(mean_slowdown_pct=[float(100 * np.expm1(v)) for v in m["mean"]], sd=m["sd"], stay=np.diag(m["trans"]), mean_laps_in_state=1 / (1 - np.diag(m["trans"]))),
                series=dict(race=f"{r.race} {r.season}", lap=show.lap_number.tolist(), slowdown_pct=100 * np.expm1(show.x.to_numpy()), caution_probability=smooth(show.x, m)[:, -1],
                            live_probability=forward(show.x_live, m)[:, -1], official=[k for k in show.kind]))
