"""Scores of the strategy work, written to reports/strategy_v7.json. python -m pitwall.strategy_study [forecast|compound|life|pairs|advice]

The plan and the choice rule are in docs/STRATEGY_V7.md and were committed before the first run.
"""
import json
import sys

import numpy as np

from . import horizon, tyres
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
                           pr_auc=float(average_precision_score(y, q)), pr_auc_per_race=float(np.mean(ap)), pr_auc_minus_rate={k: v for k, v in paired(ap, rate).items() if k in ("mean", "low", "high")}, calibration=calibration(y, q))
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


# ---------------------------------------------------------------- 2. the next compound
def order(d):
    return d.season * 100 + d["round"]


def walk(d, make, races):
    """Predictions for each race from a model fitted on the races before it."""
    return {r: make().fit(d[order(d) < r]).predict(d[order(d) == r]) for r in races}


def compound():
    from sklearn.metrics import average_precision_score
    c = horizon.changes()
    races = sorted(order(c).unique())
    first = [r for r in races if 202509 <= r < 202600]
    names = list(horizon.COMPOUNDS)
    out = dict(kind="predicted", source="2025 and 2026 only, both used seasons. 2023 and 2024 have no tyre records.", stops=len(c), races=len(races))
    truth = lambda r: np.array([horizon.DRY.index(k) for k in c.next[order(c) == r]])
    score = lambda p: [float(-np.log(np.clip(p[r][np.arange(len(p[r])), truth(r)], 1e-3, 1)).mean()) for r in p]
    for label, part in (("2025", first), ("2026", [r for r in races if r > 202600])):
        p = {n: walk(c, horizon.COMPOUNDS[n], part) for n in names}
        e = {n: score(v) for n, v in p.items()}
        if label == "2025":
            out["chosen"], out["best_mean"] = choose(e)
        chosen, y = out["chosen"], np.concatenate([truth(r) for r in part])
        q = np.concatenate([p[chosen][r] for r in part])
        out[label] = dict(note="chosen here" if label == "2025" else "development score", races=len(part), stops=len(y), log_loss={n: float(np.mean(v)) for n, v in e.items()},
                          hit_rate={n: float((np.concatenate([p[n][r] for r in part]).argmax(1) == y).mean()) for n in names},
                          chosen_vs={n: paired(e[chosen], e[n]) for n in names if n != chosen},
                          pr_auc={k: dict(value=float(average_precision_score(y == i, q[:, i])), base_rate=float((y == i).mean())) for i, k in enumerate(horizon.DRY)},
                          calibration_error=float(np.mean([calibration((y == i) * 1., q[:, i], 6)["error"] for i in range(3)])))
    return out


# ---------------------------------------------------------------- 3. how long a set stays on
def lives():
    """Sets of 2023 and 2024 without a compound, and sets of 2025 and 2026 with one."""
    from .features import scheduled
    from .stats.survival import stint_lives
    from .strategy import lap_table
    races = load("races").dropna(subset=["session_key"]).astype({"session_key": "int64"})
    totals = {r.session_key: scheduled(r.circuit, getattr(r, "planned", None)) for r in races.itertuples()}
    laps = lap_table()
    old = tyres.lives_without_compound(laps[laps.season <= 2024], totals)
    new = stint_lives()
    return old, new.assign(total=new.session_key.map(totals))


def life():
    old, new = lives()
    keys = sorted(old.assign(o=order(old)).o.unique())
    laps, share = (lambda: tyres.Life()), (lambda: tyres.Life(share=True))
    e = {"laps": [], "share": []}
    for a, b in FOLDS:
        train, test = old[order(old) < keys[a]], old[order(old).isin(keys[a:b])]
        for name, make in (("laps", laps), ("share", share)):
            e[name] += tyres.life_error(make().fit(train), test).tolist()
    scale, _ = choose(e)
    out = dict(kind="predicted", what="Laps a set stays on, as teams use it. This is not the lap at which the rubber fails, which nobody records.",
               folds=dict(races=len(e["laps"]), error={k: float(np.mean(v)) for k, v in e.items()}, share_vs_laps=paired(e["share"], e["laps"]), chosen=scale))
    models = {"one curve": lambda: tyres.Life(share=scale == "share"), "curve per compound": lambda: tyres.Life(share=scale == "share", by_compound=True)}
    races = sorted(order(new).unique())
    for label, part in (("2025", [r for r in races if 202509 <= r < 202600]), ("2026", [r for r in races if r > 202600])):
        e, cover = {n: [] for n in models}, {n: [] for n in models}
        for r in part:
            for n, make in models.items():
                m = make().fit(new[order(new) < r])
                e[n].append(float(tyres.life_error(m, new[order(new) == r]).iloc[0]))
                cover[n].append((m, new[order(new) == r]))
        if label == "2025":
            out["chosen"], _ = choose(e)
        out[label] = dict(races=len(part), sets=int(order(new).isin(part).sum()), error={k: float(np.mean(v)) for k, v in e.items()}, per_compound_vs_one=paired(e["curve per compound"], e["one curve"]),
                          came_off_before_stated_share=pooled(cover[out["chosen"]]))
    return out


def pooled(pairs):
    from .stats.survival import kaplan_meier, step
    u, seen = [], []
    for model, d in pairs:
        for r in d.itertuples():
            for a in (5, 10, 15, 20):
                if r.length > a:
                    u.append(1 - model.stay(a, r.total, int(r.length - a), r.compound)[-1])
                    seen.append(bool(r.ended))
    k = kaplan_meier(u, seen)
    return {str(q): float(1 - step(k, q)) for q in (.1, .5, .9)}


PARTS = dict(forecast=forecast, compound=compound, life=life)


def main(names):
    out = json.loads(FILE.read_text()) if FILE.exists() else {}
    for n in names:
        out[n] = PARTS[n]()
        FILE.write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    main(sys.argv[1:] or tuple(PARTS))
