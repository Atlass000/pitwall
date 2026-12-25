"""Independent audit of version 7. Rebuilds the main numbers with code that shares nothing with the studies it checks.

    python scripts/audit_v7.py scores      win log loss of the frozen models on 2025 and 2026, own inputs and own forward pass

Only the stored weights are read through pitwall.config. Everything else is worked out here from the tables of PITWALL_STORE.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
STORE = Path(os.getenv("PITWALL_STORE", ROOT / "local" / "store"))
PLANNED = dict(albert_park=58, americas=56, bahrain=57, baku=51, catalunya=66, hungaroring=70, imola=63, interlagos=71, jeddah=50, losail=57, madring=57, marina_bay=62, miami=57, monaco=78, monza=53,
               red_bull_ring=71, rodriguez=71, sepang=56, shanghai=56, silverstone=52, spa=44, suzuka=53, vegas=50, villeneuve=70, yas_marina=58, zandvoort=72)


def table(name):
    return pd.read_parquet(STORE / "tables" / f"{name}.parquet")


def starters(results, season, rd):
    r = results[(results.season == season) & (results["round"] == rd) & ~results.status.isin(["Did not start", "Withdrew"])]
    return r.sort_values("driver_number").reset_index(drop=True)


# ---------------------------------------------------------------- own inputs, one car and one moment at a time
def form_before(results, season, rd):
    """Mean score of the last six starts of a driver, the last twelve of a team, before this race."""
    now = season * 100 + rd
    r = results.assign(o=results.season * 100 + results["round"])
    r = r[r.o < now].sort_values(["o", "position"], kind="stable")
    n = r.groupby("o").driver_id.transform("size")
    r = r.assign(s=1 - (r.position - 1) / (n - 1), g=1 - (r.grid.where(r.grid > 0, n) - 1) / (n - 1))
    drivers = {k: (v.s.tail(6).mean(), v.g.tail(6).mean()) for k, v in r.groupby("driver_id")}
    teams = {k: v.s.tail(12).mean() for k, v in r.groupby("constructor_id")}
    return drivers, teams


def ends_of(laps):
    """{car: {lap: seconds}} when each lap ended, {car: {lap: duration}} and {car: laps begun in the pit lane}. The next lap's start counts first, as version 6 had it."""
    zero = laps.date_start.min()
    end, dur, out = {}, {}, {}
    for car, g in laps.groupby("driver_number"):
        s = {int(k): (t - zero).total_seconds() for k, t in zip(g.lap_number, g.date_start) if pd.notna(t)}
        d = {int(k): float(v) for k, v in zip(g.lap_number, g.lap_duration) if v == v}
        e = {}
        for k in g.lap_number.astype(int):
            if k + 1 in s:
                e[k] = s[k + 1]
            elif k in s and k in d:
                e[k] = s[k] + d[k]
        end[car], out[car] = e, {int(k) for k, f in zip(g.lap_number, g.is_pit_out_lap) if f is not None and f == f and bool(f) and k > 1}
        dur[car] = {k: d.get(k, e[k] - s[k] if k in e and k in s else np.nan) for k in g.lap_number.astype(int)}
    return end, dur, out


def snapshots(entries, laps, circuit, form, distance):
    """[lap, car, 23 inputs] and who still runs, for laps 1 to distance - 1."""
    end, dur, out = ends_of(laps[laps.driver_number.isin(entries.driver_number)])
    cars, m, total = entries.driver_number.tolist(), len(entries), PLANNED[circuit]
    grid = [g if g > 0 else m for g in entries.grid]
    drivers, teams = form
    X, alive = [], []
    for k in range(1, distance):
        cut = min(e[k] for e in end.values() if k in e) + 30
        seen = {c: {a: t for a, t in end.get(c, {}).items() if t <= cut} for c in cars}
        done = {c: max(seen[c], default=0) for c in cars}
        cross = {c: seen[c][done[c]] if done[c] else np.inf for c in cars}
        rank = sorted(range(m), key=lambda i: (-done[cars[i]], cross[cars[i]], grid[i], i))
        lead = cars[rank[0]]
        first = {}
        for c in cars:
            for a, t in seen[c].items():
                first[a] = min(first.get(a, np.inf), t)
        gap = {c: cross[c] - first[done[c]] if done[c] else 300. for c in cars}
        d = {c: {a: dur[c].get(a, np.nan) for a in seen[c]} for c in cars}
        leadlap = d[lead].get(done[lead], np.nan)
        leadlap = max(leadlap if leadlap == leadlap else 90., 60)
        lo = max(1, k - 11)
        ref = {}
        for a in range(lo, k + 1):
            v = [d[c][a] for c in cars if a in d[c] and d[c][a] == d[c][a]]
            ref[a] = np.median(v) if len(v) >= 3 else np.nan
        quick = np.nanmin(list(ref.values()))
        neutral = float(k > 1 and ref[k] == ref[k] and ref[k] / quick > 1.12)
        places = {cars[i]: p for p, i in enumerate(rank)}
        stops = {c: sum(a <= done[c] for a in out.get(c, ())) for c in cars}
        since = {c: max(done[c] - max([a for a in out.get(c, ()) if a <= done[c]], default=1) + 1, 0) for c in cars}
        middle = np.median([stops[c] for c in cars if done[c]])
        left, rows = max(total - k, 0), []
        for i, c in enumerate(cars):
            def recent(a0, c=c):
                v = [d[c][a] / ref[a] - 1 for a in range(max(lo, a0), k + 1) if a in d[c] and d[c][a] == d[c][a] and ref[a] == ref[a]
                     and a not in out.get(c, ()) and not (a + 1 <= k and a + 1 in out.get(c, ()))]
                return np.median(v) if v else 0.
            p = places[c]
            step = lambda q: float(np.clip(gap[cars[rank[q]]] - gap[cars[rank[q - 1]]], 0, 60))
            last = d[c].get(done[c], np.nan) / ref.get(max(done[c], lo), np.nan) - 1 if done[c] else np.nan
            who = drivers.get(entries.driver_id[i])
            team = teams.get(entries.constructor_id[i], np.nan)
            f = [who[0] if who else team, team, who[1] if who else team]
            f = [v if v == v else .4 for v in f]
            g = float(np.clip(gap[c], 0, 300))
            stale = (cut - cross[c]) / leadlap if done[c] else 9.
            rows.append([p, g, 0. if p == 0 else step(p), step(p + 1) if p + 1 < m else 60., grid[i] - 1, min(k / total, 1), left, g / (left + 1),
                         np.clip(100 * recent(k - 3), -10, 10), np.clip(100 * recent(lo), -10, 10), np.clip(100 * np.clip(last if last == last else 0, -1, 1), -10, 10), stops[c], stops[c] - middle, since[c], since[c] - since[lead],
                         *f, float(who is None), neutral, grid[i] - 1 - p, min(max(stale, 0), 9), m])
            rows[-1] = [float(v) for v in rows[-1]]
        X.append(rows)
        alive.append([done[c] > 0 and (cut - cross[c]) / leadlap < 2.1 for c in cars])
    return np.array(X), np.array(alive)


# ---------------------------------------------------------------- own forward pass of the network, plain numpy
def sigmoid(v):
    return 1 / (1 + np.exp(-v))


def gelu(v):
    from scipy.special import erf
    return v * .5 * (1 + erf(v / np.sqrt(2)))


def network(w, x, alive):
    """x [lap, car, input] already scaled. Returns the five outputs."""
    h = gelu(x @ w["inp.0.weight"].T + w["inp.0.bias"])
    n = h.shape[-1]
    ih, hh, bi, bh = w["gru.weight_ih_l0"], w["gru.weight_hh_l0"], w["gru.bias_ih_l0"], w["gru.bias_hh_l0"]
    state, states = np.zeros(h.shape[1:]), []
    for row in h:
        a, b = row @ ih.T + bi, state @ hh.T + bh
        r, z = sigmoid(a[:, :n] + b[:, :n]), sigmoid(a[:, n:2 * n] + b[:, n:2 * n])
        new = np.tanh(a[:, 2 * n:] + r * b[:, 2 * n:])
        state = (1 - z) * new + z * state
        states.append(state)
    s = np.array(states)
    q, k, v = np.split(s @ w["att.in_proj_weight"].T + w["att.in_proj_bias"], 3, -1)
    heads = lambda t: t.reshape(*t.shape[:2], 4, n // 4).transpose(0, 2, 1, 3)
    e = np.einsum("thqd,thkd->thqk", heads(q), heads(k)) / np.sqrt(n // 4)
    e = np.where(alive[:, None, None, :], e, -np.inf)
    e = np.exp(e - e.max(-1, keepdims=True))
    a = np.einsum("thqk,thkd->thqd", e / e.sum(-1, keepdims=True), heads(v)).transpose(0, 2, 1, 3).reshape(s.shape)
    a = a @ w["att.out_proj.weight"].T + w["att.out_proj.bias"] + s
    a = (a - a.mean(-1, keepdims=True)) / np.sqrt(a.var(-1, keepdims=True) + 1e-5) * w["norm.weight"] + w["norm.bias"]
    return a @ w["head.1.weight"].T + w["head.1.bias"] + x @ w["skip.weight"].T + w["skip.bias"]


def shares(z, alive, T):
    z = np.where(alive, z / T, -np.inf)
    e = np.exp(z - z.max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


def gru_win(model, X, alive, T):
    z = X.astype(np.float32).astype(float)
    for c in (1, 2, 3, 7, 21):
        z[..., c] = np.log1p(z[..., c])
    z = np.clip((z - model.mean) / model.std, -5, 5)
    return shares(np.mean([network({k: np.asarray(v, float) for k, v in s.items()}, z, alive)[..., 0] for s in model.states], 0), alive, T)


def rankgap_win(model, X, alive, T):
    pos, gap, left, late = X[..., 0], X[..., 1], X[..., 6], X[..., 5]
    b = np.stack([pos / 5, pos / 5 * late, np.log(1 + gap), gap / np.sqrt(left + 1) / 5, np.log(1 + gap) * late, pos == 0, (pos == 0) * late], -1)
    return shares((b - model.mean) / model.std @ model.w, alive, T)


def scores():
    from pitwall.config import load_model
    b = load_model("race_frozen.pkl")
    claimed = json.loads((ROOT / "reports" / "race_model.json").read_text())["tests"]
    results, laps, races = table("results"), table("laps"), table("races").dropna(subset=["session_key"])
    out, rows = {}, []
    for season in (2025, 2026):
        loss = {"GRU": [], "RankGap": []}
        for r in races[races.season == season].sort_values("round").itertuples():
            e = starters(results, season, r.round)
            X, alive = snapshots(e, laps[laps.session_key == r.session_key], r.circuit, form_before(results, season, r.round), int(e.laps.max()))
            won = int(np.argmin(e.position))
            for name, f in (("GRU", gru_win), ("RankGap", rankgap_win)):
                p = f(b["models"][name], X, alive, b["temperature"][name])
                loss[name].append(float(-np.log(np.maximum(p[:, won], 1e-4)).mean()))
            rows.append(dict(season=season, round=int(r.round), GRU=loss["GRU"][-1], RankGap=loss["RankGap"][-1]))
        out[season] = {k: dict(claimed=claimed[str(season)][k]["nll"], rebuilt=float(np.mean(v)), worst_race=max(abs(a - c["nll"]) for a, c in zip(v, claimed[str(season)][k]["by_race"]))) for k, v in loss.items()}
        d = np.array(loss["GRU"]) - np.array(loss["RankGap"])
        boot = d[np.random.default_rng(1).integers(0, len(d), (20000, len(d)))].mean(1)
        out[season]["difference"] = dict(mean=float(d.mean()), low=float(np.quantile(boot, .025)), high=float(np.quantile(boot, .975)), claimed=claimed[str(season)]["GRU"]["vs_baseline"])
    return out


CHECKS = dict(scores=scores)

if __name__ == "__main__":
    for name in sys.argv[1:] or list(CHECKS):
        print(name, json.dumps(CHECKS[name](), indent=1, default=float))
