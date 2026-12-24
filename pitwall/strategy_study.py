"""Scores of the strategy work, written to reports/strategy_v7.json. python -m pitwall.strategy_study [forecast|compound|life|pairs|advice]

The plan and the choice rule are in docs/STRATEGY_V7.md and were committed before the first run.
"""
import json
import sys

import numpy as np

from . import horizon
from .config import REPORTS
from .etl import load
from .features import dataset
from .predict import paired

FILE = REPORTS / "strategy_v7.json"
FOLDS = ((12, 17), (17, 22), (22, 30), (30, 38), (38, 46))


def choose(errors):
    """`errors` = {name: one error per race}, simple to complex. Best mean first, then the simplest that is not measurably worse."""
    names = list(errors)
    best = min(names, key=lambda n: np.mean(errors[n]))
    for n in names:
        if n == best or paired(errors[n], errors[best])["low"] <= 0:
            return n, best


def log_loss(y, p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def calibration(y, p, bins=10):
    """Average gap between said and seen, and the table behind it. Bins hold equally many cases."""
    edges = np.unique(np.quantile(p, np.linspace(0, 1, bins + 1)))
    k = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, max(len(edges) - 2, 0))
    rows = [(int((k == b).sum()), float(p[k == b].mean()), float(y[k == b].mean())) for b in np.unique(k)]
    return dict(error=float(sum(n * abs(a - b) for n, a, b in rows) / len(p)), said=[r[1] for r in rows], seen=[r[2] for r in rows], cases=[r[0] for r in rows])


# ---------------------------------------------------------------- 1. stop within the next laps
def by_race(d, y, p, **kw):
    """Mean log loss per horizon on laps that still allow a stop."""
    w, m = horizon.within(y, **kw), d["alive"] & (horizon.room(d) > 0)[:, None]
    return [float(log_loss(w[..., h], p[..., h])[m & np.isfinite(w[..., h])].mean()) for h in range(len(horizon.HORIZONS))]


def quality(races, answers, preds, base):
    """Scores of one model against the chained table on the same races."""
    from sklearn.metrics import average_precision_score
    out = {}
    for h, n in enumerate(horizon.HORIZONS):
        Y, P, ap, rate = [], [], [], []
        for d, a, p in zip(races, answers, preds):
            w = horizon.within(a)[..., h]
            m = d["alive"] & (horizon.room(d) > 0)[:, None] & np.isfinite(w)
            y, q = w[m], p[..., h][m]
            Y.append(y)
            P.append(q)
            if y.sum():
                ap.append(float(average_precision_score(y, q)))
                rate.append(float(y.mean()))
        y, q = np.concatenate(Y), np.concatenate(P)
        mine, table = ([by_race(d, a, p)[h] for d, a, p in zip(races, answers, x)] for x in (preds, base))
        out[str(n)] = dict(cases=len(y), base_rate=float(y.mean()), log_loss=float(np.mean(mine)), table=float(np.mean(table)), vs_table=paired(mine, table), brier=float(np.mean([((a - b) ** 2).mean() for a, b in zip(Y, P)])),
                           pr_auc=float(average_precision_score(y, q)), pr_auc_per_race=float(np.mean(ap)), pr_auc_minus_rate=paired(ap, rate), calibration=calibration(y, q))
    return out


def forecast():
    data, laps = dataset(), dict(tuple(load("laps").groupby("session_key")))
    y = [horizon.answers(d, laps[d["session_key"]]) for d in data]
    clean = [horizon.answers(d, laps[d["session_key"]], drop_processions=True) for d in data]
    n = sum(d["season"] <= 2024 for d in data)
    parts, held = {name: [] for name in horizon.CANDIDATES}, []
    for a, b in FOLDS:
        for name, make in horizon.CANDIDATES.items():
            model = make().fit(data[:a], y[:a])
            parts[name] += [model.predict(d) for d in data[a:b]]
        held += range(a, b)
        print("fold", a, {k: round(float(np.mean([by_race(data[i], y[i], p) for i, p in zip(held, v)])), 4) for k, v in parts.items()}, flush=True)
    loss = {k: np.array([by_race(data[i], y[i], p) for i, p in zip(held, v)]) for k, v in parts.items()}
    chosen, best = choose({k: v.mean(1) for k, v in loss.items()})
    out = dict(kind="predicted", horizons=list(horizon.HORIZONS), chosen=chosen, best_mean=best,
               folds=dict(races=len(held), log_loss={k: dict(zip(map(str, horizon.HORIZONS), v.mean(0).tolist()), mean=float(v.mean())) for k, v in loss.items()},
                          chosen_vs={k: paired(loss[chosen].mean(1), v.mean(1)) for k, v in loss.items() if k != chosen},
                          quality=quality([data[i] for i in held], [y[i] for i in held], parts[chosen], parts["table_chained"])))
    models = {k: make().fit(data[:n], y[:n]) for k, make in horizon.CANDIDATES.items() if k in (chosen, "table_chained", "v6_trees_chained")}
    for season in (2025, 2026):
        ix = [i for i, d in enumerate(data) if d["season"] == season]
        p = {k: [m.predict(data[i]) for i in ix] for k, m in models.items()}
        races, ans = [data[i] for i in ix], [y[i] for i in ix]
        score = lambda name, a, **kw: [float(np.mean(by_race(d, b, q, **kw))) for d, b, q in zip(races, a, p[name])]
        q = quality(races, ans, p[chosen], p["table_chained"])
        out[str(season)] = dict(note="used season, development score", races=len(ix), quality=q, vs_v6_chained=paired(score(chosen, ans), score("v6_trees_chained", ans)),
                                retired_as_no=paired(score(chosen, ans, retired_as_no=True), score("table_chained", ans, retired_as_no=True)),
                                without_processions=paired(score(chosen, [clean[i] for i in ix]), score("table_chained", [clean[i] for i in ix])))
    last = [(d["X"][:, 0, horizon.I["laps_left"]] <= 1)[:, None] & d["alive"] for d in data]
    out["last_lap"] = dict(cases=int(sum(m.sum() for m in last)), stops_in_the_archive=int(sum(np.nansum(a[..., 0][m]) for a, m in zip(y, last))), chance_given=0.)
    return out


PARTS = dict(forecast=forecast)


def main(names):
    out = json.loads(FILE.read_text()) if FILE.exists() else {}
    for n in names:
        out[n] = PARTS[n]()
        FILE.write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    main(sys.argv[1:] or tuple(PARTS))
