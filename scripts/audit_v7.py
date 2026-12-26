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

ROOT = Path(os.getenv("AUDIT_CODE", Path(__file__).resolve().parent.parent))  # the code under test, for a branch that is not merged yet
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


# ---------------------------------------------------------------- stop within the next laps
AHEAD = (1, 2, 3, 5, 10)


def stop_inputs(X, alive, teams, total):
    """The 17 inputs of the stop model, from the snapshots above."""
    T, m, _ = X.shape
    out = np.zeros((T, m, 17))
    for t in range(T):
        fresh = [alive[t, i] and X[t, i, 11] > (X[t - 2, i, 11] if t >= 2 else 0) for i in range(m)]
        line = sorted(range(m), key=lambda i: X[t, i, 0] if alive[t, i] else 99)
        for q, i in enumerate(line):
            x = X[t, i]
            mate = next((j for j in range(m) if j != i and teams[j] == teams[i]), None)
            out[t, i] = [x[13], x[6], x[13] / total, x[3], x[2], sum(fresh) / max(alive[t].sum(), 1), x[5], x[8], x[19], max(x[19] - X[t - 1, i, 19], 0) if t else x[19],
                         q > 0 and fresh[line[q - 1]], q + 1 < m and fresh[line[q + 1]], mate is not None and fresh[mate], x[11], x[11] == 0, x[12], x[0]]
    return out


def stop_truth(X, entries, laps, distance):
    """[lap, car, 10]: does the car stop at the end of its j-th next lap? NaN when a retirement hides it."""
    end, _, out = ends_of(laps[laps.driver_number.isin(entries.driver_number)])
    broken = (entries.status.isin(["Retired", "Accident", "Undertray"]) | (entries.status.eq("Lapped") & ~entries.classified)).tolist()
    y = np.full((distance - 1, len(entries), 10), np.nan)
    for k in range(1, distance):
        cut = min(e[k] for e in end.values() if k in e) + 30
        for i, c in enumerate(entries.driver_number):
            e = end.get(c, {})
            done, final = max((a for a, t in e.items() if t <= cut), default=0), max(e, default=0)
            for j in range(1, 11):
                stop = done + j + 1 in out.get(c, ())
                y[k - 1, i, j - 1] = 1. if stop else 0. if done + j < final or not broken[i] else np.nan
    return y


def within(y, n):
    part = y[..., :n]
    return np.where((part == 1).any(-1), 1., np.where(np.isnan(part).any(-1), np.nan, 0.))


def everything():
    """Own snapshots of all 93 races, in order."""
    results, laps, races = table("results"), table("laps"), table("races").dropna(subset=["session_key"])
    for r in races.sort_values(["season", "round"]).itertuples():
        e = starters(results, r.season, r.round)
        mine, n = laps[laps.session_key == r.session_key], int(e.laps.max())
        X, alive = snapshots(e, mine, r.circuit, form_before(results, r.season, r.round), n)
        yield dict(season=r.season, round=r.round, X=X, alive=alive, e=e, y=stop_truth(X, e, mine, n), total=PLANNED[r.circuit])


def cells(X):
    return np.minimum(X[..., 13] // 5, 8).astype(int), np.minimum(X[..., 5] * 5, 4).astype(int), X[..., 19].astype(int)


def stops():
    """Log loss of the stored stop model against a table of tyre age, race share and caution, chained lap by lap."""
    from pitwall.config import load_model
    model = load_model("stop_horizon.pkl")
    races = list(everything())
    past = [d for d in races if d["season"] <= 2024]
    first = []
    for d in past:  # one lap ahead, for cars whose next lap was timed
        y = d["y"][..., 0].copy()
        d["one"] = y
        first.append(np.nanmean(np.where(d["alive"], y, np.nan)))
    n, hit = np.full((9, 5, 2), 40.), np.full((9, 5, 2), 40 * np.mean(first))
    for d in past:
        ok = np.isfinite(d["one"]) & d["alive"]
        for a, b, c, v in zip(*(q[ok] for q in cells(d["X"])), d["one"][ok]):
            n[a, b, c] += 1
            hit[a, b, c] += v
    rate = hit / n
    claimed, out = json.loads((ROOT / "reports" / "strategy_v7.json").read_text())["forecast"], {}
    for season in (2025, 2026):
        mine, base = {h: [] for h in AHEAD}, {h: [] for h in AHEAD}
        for d in (d for d in races if d["season"] == season):
            X, room = d["X"], np.maximum(d["X"][:, 0, 6] - 1, 0)
            x = stop_inputs(X, d["alive"], d["e"].constructor.tolist(), d["total"])
            p = np.stack([m.predict_proba(x.reshape(-1, 17))[:, 1].reshape(x.shape[:2]) for m in model.models], -1)
            stay, chain = np.ones(X.shape[:2]), []
            for j in range(10):
                z = X.copy()
                z[..., 13] += j
                z[..., 5] = np.minimum(z[..., 5] + j / d["total"], 1)
                stay = stay * (1 - rate[cells(z)] * (j + 1 <= room)[:, None])
                chain.append(1 - stay)
            use = d["alive"] & (room > 0)[:, None]
            for h, col in zip(AHEAD, range(5)):
                y = within(d["y"], h)
                ok = use & np.isfinite(y)
                for box, q in ((mine, p[..., :col + 1].max(-1)), (base, chain[h - 1])):
                    q = np.clip(q[ok], 1e-4, 1 - 1e-4)
                    box[h].append(float(-(y[ok] * np.log(q) + (1 - y[ok]) * np.log(1 - q)).mean()))
        out[season] = {h: dict(claimed=claimed[str(season)]["quality"][str(h)]["log_loss"], rebuilt=float(np.mean(mine[h])), table_claimed=claimed[str(season)]["quality"][str(h)]["table"], table_rebuilt=float(np.mean(base[h]))) for h in AHEAD}
    return out


# ---------------------------------------------------------------- the next compound
DRY = ["SOFT", "MEDIUM", "HARD"]


def cautions():
    """(session, kind, start, end) from the messages alone."""
    rows = []
    for key, g in table("race_control").sort_values("date").groupby("session_key"):
        on = {}

        def shut(kind, t, on=on, key=key):
            if kind in on:
                rows.append((key, kind, on.pop(kind), t))
        for m in g.itertuples():
            text = str(m.message).upper()
            if m.category == "SafetyCar":
                kind = "VSC" if "VSC" in text or "VIRTUAL" in text else "SC"
                if "DEPLOYED" in text:
                    if kind == "SC":
                        shut("VSC", m.date)
                    on.setdefault(kind, m.date)
                elif "ENDING" in text or "IN THIS LAP" in text:
                    shut(kind, m.date)
            elif m.flag == "RED" or text.startswith("RED FLAG"):
                shut("SC", m.date)
                shut("VSC", m.date)
                on.setdefault("RED", m.date)
            elif "RED" in on and (text == "SESSION STARTED" or m.flag == "GREEN"):
                shut("RED", m.date)
            elif m.flag == "CHEQUERED":
                for kind in list(on):
                    shut(kind, m.date)
        for kind in list(on):
            shut(kind, g.date.max())
    return rows


def compound():
    """Which dry set comes next: counts by present set, need of a second compound and share of the race left. 2026, from earlier races only."""
    results, races = table("results"), table("races").dropna(subset=["session_key"])
    stints, laps, windows = table("stints"), table("laps"), cautions()
    lap = {(a, b, c): (t, d) for a, b, c, t, d in zip(laps.session_key, laps.driver_number, laps.lap_number, laps.date_start, laps.lap_duration)}
    rows = []
    for r in races.sort_values(["season", "round"]).itertuples():
        field = results[(results.season == r.season) & (results["round"] == r.round)].set_index("driver_number")
        red = [(a, b) for k, kind, a, b in windows if k == r.session_key and kind == "RED"]
        for car, g in stints[(stints.session_key == r.session_key) & (stints.lap_end >= stints.lap_start)].sort_values("stint_number").groupby("driver_number"):
            if car not in field.index or not field.laps[car]:
                continue
            sets = []
            for s in g.itertuples():
                old = sets[-1] if sets else None
                if old and s.compound == old["c"] and s.tyre_age_at_start > 0 and s.tyre_age_at_start == old["age"] + old["raw"] - old["from"] + 1:
                    old.update(raw=s.lap_end, age=s.tyre_age_at_start, **{"from": s.lap_start})
                else:
                    sets.append(dict(c=s.compound, start=s.lap_start, raw=s.lap_end, age=s.tyre_age_at_start, **{"from": s.lap_start}))
            for a, b in zip(sets, sets[1:]):
                last = min(a["raw"], field.laps[car])
                if a["c"] not in DRY or b["c"] not in DRY or last < a["start"]:
                    continue
                t, d = lap.get((r.session_key, car, last), (pd.NaT, np.nan))
                stop = t + pd.Timedelta(seconds=(d if d == d else 120) + 20)
                if any(t < e and stop > s for s, e in red):
                    continue
                used = set(g.compound[g.lap_start <= last])
                left = (PLANNED[r.circuit] - last) / PLANNED[r.circuit]
                rows.append((r.season * 100 + r.round, DRY.index(a["c"]), DRY.index(b["c"]), len(used & set(DRY)) < 2 and used <= set(DRY), sum(left >= v for v in (.25, .45, .65))))
    f = np.array(rows, int)
    loss, right, plain = [], 0, 0
    for race in sorted({r for r in f[:, 0] if r > 202600}):
        past, now = f[f[:, 0] < race], f[f[:, 0] == race]
        common = np.bincount(past[:, 2], minlength=3) + 1.
        again = ((past[:, 1] == past[:, 2]).sum() + 1) / (len(past) + 3)
        one = []
        for _, a, b, must, share in now:
            q = np.where(np.arange(3) == a, 0, common)
            q = q / q.sum() * (1 - again)
            q[a] = again
            c = np.bincount(past[(past[:, 1] == a) & (past[:, 3] == must) & (past[:, 4] == share), 2], minlength=3)
            p = (c + 12 * q) / (c.sum() + 12)
            one.append(-np.log(p[b]))
            right += p.argmax() == b
            plain += q.argmax() == b
        loss.append(np.mean(one))
    n = int((f[:, 0] > 202600).sum())
    c = json.loads((ROOT / "reports" / "strategy_v7.json").read_text())["compound"]["2026"]
    return dict(stops=dict(claimed=c["stops"], rebuilt=n), log_loss=dict(claimed=c["log_loss"]["counts"], rebuilt=float(np.mean(loss))), right=dict(claimed=c["hit_rate"]["counts"], rebuilt=right / n), other_common=dict(claimed=c["hit_rate"]["other_common"], rebuilt=plain / n))


# ---------------------------------------------------------------- driver fingerprint
def lda(X, who):
    """Linear discriminant directions with Ledoit-Wolf shrinkage of the scatter within a driver."""
    from scipy.linalg import eigh
    names = sorted(set(who))
    who = np.array(who)
    centre = {n: X[who == n].mean(0) for n in names}
    S = np.zeros((X.shape[1],) * 2)
    for n in names:  # shrunk scatter of each driver, weighted by how often he raced
        Z = X[who == n]
        sd = Z.std(0)
        sd = np.where(sd == 0, 1, sd)
        Z = (Z - Z.mean(0)) / sd
        N, p = Z.shape
        C = Z.T @ Z / N
        mu = np.trace(C) / p
        delta = ((C - mu * np.eye(p)) ** 2).sum() / p
        beta = min((((Z ** 2).T @ (Z ** 2)).sum() / N - (C ** 2).sum()) / (p * N), delta)
        a = beta / delta if delta else 0
        S += N / len(X) * sd[:, None] * ((1 - a) * C + a * mu * np.eye(p)) * sd
    total = X.mean(0)
    B = sum((who == n).mean() * np.outer(centre[n] - total, centre[n] - total) for n in names)
    v, w = eigh(B, S)
    return w[:, np.argsort(v)[::-1][:len(names) - 1]]


def fingerprint():
    """Team-mate test of the chosen method and the car's share of pace and qualifying. The table of inputs comes from pitwall.fingerprint, all else is own code.

    Race pace is also worked out from the raw laps, to check that table."""
    from pitwall.fingerprint import FEATURES, race_table
    t = race_table().reset_index(drop=True)
    pair = t.groupby(["order", "team"])
    two = pair.code.transform("size") == 2
    F = t[FEATURES].to_numpy(float)
    M = np.full(F.shape, np.nan)
    for i in pair.indices.values():
        if len(i) == 2:
            M[i[0]], M[i[1]] = F[i[0]] - F[i[1]], F[i[1]] - F[i[0]]
    code, order, claimed = t.code.to_numpy(), t.order.to_numpy(), json.loads((ROOT / "reports" / "fingerprint_v7.json").read_text())

    def rights(known, asked):
        K, fill = M[known], np.nan_to_num(np.nanmedian(M[known], 0))
        Z = np.where(np.isfinite(K), K, fill)
        mean, sd = Z.mean(0), Z.std(0) + 1e-9
        scaled = lambda x: np.clip((np.where(np.isfinite(x), x, fill) - mean) / sd, -4, 4)
        who, n = code[known], pd.Series(code[known]).value_counts()
        ok = np.isin(who, n[n >= 3].index)
        W = lda(scaled(K)[ok], who[ok])
        Z, home = scaled(K) @ W, {}
        for c in n[n >= 3].index:
            home[c] = Z[who == c].mean(0)
        rows = []
        for (o, team), i in t[asked & two].groupby(["order", "team"]).groups.items():
            a, b = i
            if code[a] in home and code[b] in home:
                za, zb = (scaled(M[[j]]) @ W for j in (a, b))
                d = lambda z, c: ((z - home[c]) ** 2).sum()
                right = d(za, code[a]) + d(zb, code[b]) < d(za, code[b]) + d(zb, code[a])
                rows.append((o, "-".join(sorted((code[a], code[b]))) + team, float(right)))
        return rows
    races, out = sorted(set(order)), {}
    tests = {"Unseen races": [np.isin(order, races[k::10]) for k in range(10)], "Unseen circuits": [(t.circuit == c).to_numpy() for c in sorted(set(t.circuit))]}
    for name, masks in tests.items():
        r = pd.DataFrame([x for m in masks for x in rights(~m, m)], columns=["order", "pair", "right"]).query("order >= 202500")
        g = r.groupby("pair").right.agg(["sum", "size"]).to_numpy()
        b = g[np.random.default_rng(2).integers(0, len(g), (10000, len(g)))].sum(1)
        c = claimed["tests"]["LDA, mate"][name]
        out[name] = dict(claimed=c["mate"], rebuilt=float(r.right.mean()), meetings=len(r), claimed_pairs=c["mate_pairs"], rebuilt_pairs=np.quantile(b[:, 0] / b[:, 1], [.025, .975]).round(3).tolist())
    late = [dict(o=o, p=p, r=r) for y in (2025, 2026) for o, p, r in rights((order < y * 100), (order // 100 == y))]
    out["Unseen season"] = dict(claimed=claimed["tests"]["LDA, mate"]["Unseen season"]["mate"], rebuilt=float(np.mean([x["r"] for x in late])), meetings=len(late))
    # Raw race pace: median of green laps against the median of the cars on the same lap.
    laps = table("laps").merge(table("races")[["session_key", "season", "round"]].astype({"session_key": "int64"}, errors="ignore"), on="session_key")
    laps["out"] = laps.is_pit_out_lap.fillna(False).astype(bool)
    laps = laps.sort_values(["session_key", "driver_number", "lap_number"])
    laps["last"] = laps.groupby(["session_key", "driver_number"]).out.shift(-1).fillna(False).astype(bool)
    usual = laps.groupby(["session_key", "driver_number"]).lap_duration.transform("median")
    ok = laps[~laps.out & ~laps["last"] & (laps.lap_number > 1) & (laps.lap_duration / usual).between(.95, 1.04)].copy()
    ok["rel"] = 100 * (ok.lap_duration / ok.groupby(["session_key", "lap_number"]).lap_duration.transform("median") - 1)
    own = ok.groupby(["season", "round", "driver_number"]).rel.median().rename("own").reset_index()
    both = t.merge(own, on=["season", "round", "driver_number"])
    out["race pace, own against table"] = dict(correlation=float(both.pace.corr(both.own)), rows=len(both))
    for name, col, f in (("pace", "pace", t), ("quali", "quali", t), ("pace, own laps", "own", both)):
        g = f.dropna(subset=[col]).sort_values("code")
        rows = []
        for (_, team, a, b), d in ((k + (tuple(v.code)), v) for k, v in g.groupby(["order", "team"]) if len(v) == 2):
            rows.append((d.season.iloc[0], team, a, b, d[col].mean(), d[col].iloc[0] - d[col].iloc[1]))
        p = pd.DataFrame(rows, columns=["season", "team", "a", "b", "mid", "gap"])
        s = p.groupby(["season", "team", "a", "b"]).agg(mid=("mid", "mean"), vm=("mid", "var"), gap=("gap", "mean"), vg=("gap", "var"), n=("gap", "size")).query("n >= 5").reset_index()
        driver = max((s.gap ** 2 - s.vg / s.n).mean() / 2, 0)
        mid = s.mid - s.groupby("season").mid.transform("mean")
        car = (mid ** 2).sum() / (len(s) - s.season.nunique()) - (s.vm / s.n).mean() - driver / 2
        out["car share of " + name] = dict(claimed=claimed["variance"][col]["car_share"] if col != "own" else claimed["variance"]["pace"]["car_share"], rebuilt=float(car / (car + driver)), pairs=len(s))
    return out


# ---------------------------------------------------------------- points and titles since 1950
def past(name):
    return pd.read_parquet(STORE / "history" / f"{name}.parquet")


# (races in the first part, best of it, best of the second part) or how many results count. Own list.
COUNT = {1950: 4, 1951: 4, 1952: 4, 1953: 4, 1954: 5, 1955: 5, 1956: 5, 1957: 5, 1958: 6, 1959: 5, 1960: 6, 1961: 5, 1962: 5, 1963: 6, 1964: 6, 1965: 6, 1966: 5, 1967: (6, 5, 4), 1968: (6, 5, 5), 1969: (6, 5, 4),
         1970: (7, 6, 5), 1971: (6, 5, 4), 1972: (6, 5, 5), 1973: (8, 7, 6), 1974: (8, 7, 6), 1975: (8, 7, 5), 1976: (8, 7, 7), 1977: (9, 8, 7), 1978: (8, 7, 7), 1979: (7, 4, 4), 1980: (7, 5, 5)}


def keep(gains, rounds, year):
    """Total of [..., race] after dropped results."""
    rule = COUNT.get(year, 11 if 1981 <= year <= 1990 else None)
    top = lambda x, n: np.sort(x, -1)[..., ::-1][..., :n].sum(-1)
    if rule is None:
        return gains.sum(-1)
    if isinstance(rule, int):
        return top(gains, rule)
    return top(gains[..., rounds <= rule[0]], rule[1]) + top(gains[..., rounds > rule[0]], rule[2])


def points():
    """Season totals of drivers from the race results against the official table, for every season."""
    r = pd.concat([past("results"), past("sprint")])
    official, bad, n = past("driver_standings"), [], 0
    for year, g in r.groupby("year"):
        w = g.assign(points=g.points.fillna(0)).pivot_table(index="driver_id", columns="round", values="points", aggfunc="sum", fill_value=0.)
        ours = dict(zip(w.index, keep(w.to_numpy(), w.columns.to_numpy(), year)))
        for x in official[official.year == year].itertuples():
            n += 1
            if abs((x.points if x.points == x.points else 0) - ours.get(x.driver_id, 0)) > .01:
                bad.append((int(year), x.driver_id, x.points, ours.get(x.driver_id)))
    named = {f"{y} {d}": float(official[(official.year == y) & (official.driver_id == d)].points.iloc[0]) for y, d in ((1964, "john-surtees"), (1988, "ayrton-senna"), (1988, "alain-prost"), (2008, "lewis-hamilton"))}
    return dict(entrants=n, wrong=bad, claimed="1683 of 1683", known_totals=named)


def title():
    """The title simulation against the points-gap rule, 1958 to 2003, every season and round. Own features, own fit, own draws."""
    from scipy.optimize import minimize
    r = past("results")
    r = r[r.started].drop_duplicates(["race_id", "driver_id"]).sort_values(["race_id", "position_display_order"]).reset_index(drop=True)
    q = past("qualifying")
    best = q[["time_millis", "q1_millis", "q2_millis", "q3_millis"]].min(axis=1)
    gap = (100 * (best / best.groupby(q.race_id).transform("min") - 1)).groupby([q.race_id, q.driver_id]).min()
    r["place"] = r.groupby("race_id").cumcount()
    r["score"] = 1 - r.place / (r.groupby("race_id").driver_id.transform("size") - 1)
    g = pd.Series(gap.reindex(pd.MultiIndex.from_frame(r[["race_id", "driver_id"]])).to_numpy(), index=r.index)
    r["q"] = g.fillna(g.groupby(r.race_id).transform("max")).fillna(3).clip(0, 7)
    r["pts"], r["bad"] = r.points.fillna(0), r.kind.isin(["accident", "mechanical"])
    r["make"] = r.constructor_id.astype(str) + "/" + r.engine_manufacturer_id.astype(str)
    log = dict(d={}, p={}, t={}, tp={})
    mean = lambda k, key, n, other: np.mean(log[k][key][-n:]) if key in log[k] else other
    rows, year, sums = [], None, {}
    for (y, _), race in r.groupby(["year", "race_id"]):
        if y != year:
            year, sums = y, {}
        top = max(sums.values(), default=0) or 1
        for x in race.itertuples():
            team, pace = mean("t", x.constructor_id, 12, .4), mean("tp", x.constructor_id, 8, 2.5)
            rows.append([mean("d", x.driver_id, 6, team), team, mean("p", x.driver_id, 5, pace), pace, sums.get(x.driver_id, 0) / top])
        for x in race.itertuples():
            for k, key, v in (("d", x.driver_id, x.score), ("t", x.constructor_id, x.score), ("p", x.driver_id, x.q), ("tp", x.constructor_id, x.q)):
                log[k].setdefault(key, []).append(v)
            sums[x.driver_id] = sums.get(x.driver_id, 0) + x.pts
    S = np.array(rows)
    champion = past("driver_standings").query("position_number == 1").set_index("year").driver_id
    rng, out = np.random.default_rng(0), []
    for y in range(1958, 2004):
        old = (r.year >= y - 8) & (r.year < y)
        mid, sd = S[old].mean(0), S[old].std(0)
        races = [(S[i] - mid) / sd for i in r[old].groupby("race_id").indices.values()]
        idx = r[old].index.to_numpy()
        races = [(S[idx[i]] - mid) / sd for i in r[old].groupby("race_id").indices.values()]

        def loss(w, races=races):
            v, d = w @ w, 2 * w
            for X in races:
                s = X @ w
                for k in range(min(6, len(s))):
                    e = np.exp(s[k:] - s[k:].max())
                    e /= e.sum()
                    v -= np.log(e[0]) / (k + 1)
                    d = d - (X[k] - e @ X[k:]) / (k + 1)
            return v, d
        w = minimize(loss, np.zeros(5), jac=True).x
        now, last = r[r.year == y], int(r[r.year == y]["round"].max())
        scale = np.array([8, 6, 4, 3, 2.] if y < 1960 else [10 if y > 1990 else 8 if y == 1960 else 9, 6, 4, 3, 2, 1.])
        all_points = past("results").query("year == @y").assign(p=lambda d: d.points.fillna(0)).pivot_table(index="driver_id", columns="round", values="p", aggfunc="sum", fill_value=0.).reindex(columns=range(1, last + 1), fill_value=0.)
        one = []
        for after in range(1, last):
            seen = r[(r.year < y) | ((r.year == y) & (r["round"] <= after))]
            run = now[now["round"] <= after].drop_duplicates("driver_id", keep="last")
            run = run[run["round"] >= after - 3]
            old_seen = seen[seen.year >= y - 6]
            so_far = all_points[range(1, after + 1)]
            top = max(so_far.sum(1).max(), 1)
            tail = lambda key, col, n, who, other: np.array([old_seen.loc[old_seen[key] == k, col].tail(n).mean() if (old_seen[key] == k).any() else o for k, o in zip(who, other)])
            m = len(run)
            team = tail("constructor_id", "score", 12, run.constructor_id, [.4] * m)
            tp = tail("constructor_id", "q", 8, run.constructor_id, [2.5] * m)
            X = np.column_stack([tail("driver_id", "score", 6, run.driver_id, team), team, tail("driver_id", "q", 5, run.driver_id, tp), tp, so_far.sum(1).reindex(run.driver_id).fillna(0) / top])
            fail = seen[seen.year >= y - 1].bad.tail(400).mean()
            makes, which = np.unique(run.make, return_inverse=True)
            level = (X - mid) / sd @ w + rng.normal(0, .3, (1000, m)) + rng.normal(0, .6, (1000, len(makes)))[:, which]
            names = run.driver_id.tolist() + [n for n in so_far.index if n not in set(run.driver_id)]
            got = np.repeat(so_far.reindex(names).fillna(0).to_numpy()[None], 1000, 0)
            tie = np.zeros((1000, len(names)))
            won = past_places(now, after, names)
            new = np.zeros((1000, len(names), last - after))
            for j in range(last - after):
                broke = rng.random((1000, m)) < fail
                rank = np.argsort(np.argsort(-(np.where(broke, -1e5, level) + rng.gumbel(size=(1000, m))), 1), 1)
                new[:, :m, j] = np.where(broke, 0, np.append(scale, 0)[np.minimum(rank, len(scale))])
                tie[:, :m] += (rank == 0) * 1e-3 + (rank == 1) * 1e-6
            total = keep(np.concatenate([got, new], 2), np.arange(1, last + 1), y) + tie + won + rng.random((1000, len(names))) * 1e-10
            p_sim = np.bincount(total.argmax(1), minlength=len(names)) / 1000
            have = keep(got[0], np.arange(1, after + 1), y)
            left = (last - after) * (scale[0] + (y == 1958 or y == 1959))
            p_gap = np.exp(25 * (have - have.max()) / left)
            p_gap /= p_gap.sum()
            i = names.index(champion[y]) if champion[y] in names else None
            mix = lambda p, i=i, n=len(names): .995 * (p[i] if i is not None else 0) + .005 / n
            one.append((-np.log(mix(p_gap)), -np.log(mix(p_sim))))
        out.append(np.mean(one, 0))
    out = np.array(out)
    d = out[:, 1] - out[:, 0]
    b = d[rng.integers(0, len(d), (20000, len(d)))].mean(1)
    c = json.loads((ROOT / "reports" / "championship_v7.json").read_text())["driver"]["groups"]["1958 to 2003, never scored before"]
    return dict(seasons=len(d), gap_rule=dict(claimed=c["Gap rule"]["nll"], rebuilt=float(out[:, 0].mean())), simulation=dict(claimed=c["Simulation"]["nll"], rebuilt=float(out[:, 1].mean())),
                difference=dict(claimed=c["Simulation"]["against_gap_rule"], rebuilt=float(d.mean()), interval=np.quantile(b, [.025, .975]).tolist(), better=int((d < 0).sum())))


def past_places(now, after, names):
    g = now[now["round"] <= after]
    count = lambda k: g[g.position_number == k].groupby("driver_id").size().reindex(names).fillna(0).to_numpy()
    return count(1) * 1e-3 + count(2) * 1e-6 + count(3) * 1e-9


# ---------------------------------------------------------------- energy of the engineering race
def energy():
    """78 laps of Monaco with one stop. The sums are made here from the lap table, drag and rolling work also from the speed trace alone."""
    from pitwall.engineering import race
    out = {}
    for era in ("2025", "2026"):
        r = race.run("monaco", era, 78, (39,))
        rows, car, body, k = r["laps"], r["car"], r["body"], r["lim"].k_eff
        total = lambda c, rows=rows: sum(x[c] for x in rows)
        burned = r["fuel_start_kg"] - r["final"]["fuel"]
        chem = burned * body.fuel_mj
        crank = chem * body.engine_eff
        end = .5 * r["final"]["mass"] * r["final"]["v"] ** 2 / 1e6
        lost = {c: total(c + "_mj") for c in ("driveline", "drag", "rolling", "cornering", "tyre_slip", "discs_front", "discs_rear")}
        # The generator gives and takes work at the crank or at the wheel. What it stored must come back or be lost as heat.
        batt = r["final"]["soc"] / 1e6 - r["lim"].swing_j / 2e6
        taken = total("deployed_mj") / 1.
        kinetic_stop = next(x for x in rows if x["stop"])
        v = r["traces"][78][:, 0]
        v = np.append(v, r["final"]["v"])
        mid, ds = (v[1:] + v[:-1]) / 2, r["line"].ds
        mass = car.mass + rows[-2]["fuel_kg"]
        drag = float((.5 * car.rho * car.cd_a * mid ** 2 * ds).sum() / 1e6)
        roll = float((car.crr * (mass * 9.80665 + .5 * car.rho * car.cl_a * mid ** 2) * ds).sum() / 1e6)
        out[era] = dict(race_s=total("time_s"), laps=len(rows), fuel_burned_kg=burned, chemical_mj=chem, crank_from_fuel_mj=crank, crank_in_table_mj=total("engine_mj"),
                        # crank work + net electric work = losses + kinetic energy at the end + what the pit limiter took. The last one is the remainder here.
                        losses_mj=sum(lost.values()), kinetic_end_mj=end, electric_out_at_shaft_mj=taken * k, battery_change_mj=batt, stop_on_lap=kinetic_stop["lap"],
                        last_lap_drag=dict(table=rows[-1]["drag_mj"], from_trace=drag), last_lap_rolling=dict(table=rows[-1]["rolling_mj"], from_trace=roll),
                        soc_mj=[min(x["soc_min_mj"] for x in rows), max(x["soc_max_mj"] for x in rows)], own_check=r_checks(race, r))
        harvested = total("mguk_brake_mj")
        out[era]["remainder_mj"] = crank + taken * k - harvested_at_shaft(rows, k) - sum(lost.values()) - harvested - end
    return out


def r_checks(race, r):
    c = race.checks(r)
    return dict(ok=c["ok"], lap_residual_j=c["lap_residual_j"], power_over_w=c["power_over_w"], grip_use=c["grip_use"])


def harvested_at_shaft(rows, k):
    """Work the generator took from the engine at part throttle, at the shaft: everything recharged that did not come from braking or the turbo."""
    return sum(x["recharge_mj"] / k - x["mguk_brake_mj"] for x in rows)


# ---------------------------------------------------------------- race simulators, scored here
def simulator():
    """The simulator of the app from real mid-race states, every fourth lap: win log loss against position and gap. The engine is theirs, states, chances and scores are made here."""
    from pitwall.config import load_model
    from pitwall.sim.race import simulate
    p, base = load_model("simulator.pkl"), load_model("race_frozen.pkl")["models"]["RankGap"]
    claimed, box = json.loads((ROOT / "reports" / "simulator.json").read_text())["scores"], {}
    races = table("races").set_index(["season", "round"])
    for d in everything():
        if d["season"] < 2025:
            continue
        won, a, b = int(np.argmin(d["e"].position)), [], []
        circuit = races.circuit[d["season"], d["round"]]
        for k in range(1, len(d["X"]), 4):
            X, alive = d["X"][k].astype(np.float32), d["alive"][k]
            finish = simulate(p, X, alive, circuit, draws=400, seed=k + 1000)  # another luck than in the study
            a.append(-np.log(max((float((finish[:, won] == 1).sum()) + .3 * alive[won]) / (400 + .3 * alive.sum()), 1e-4)))
            b.append(-np.log(max(rankgap_win(base, d["X"][[k]], d["alive"][[k]], 1.)[0, won], 1e-4)))
        box.setdefault(d["season"], []).append((np.mean(a), np.mean(b)))
    return {y: {n: dict(claimed=claimed[str(y)][n]["nll"], rebuilt=float(np.mean(v, 0)[j])) for j, n in enumerate(("Simulator", "RankGap"))} for y, v in box.items()}


def whole(shift=5):
    """The simulator of a whole race, 2025 and 2026: win, podium and order errors against the grid alone. Every race with parameters of earlier races."""
    from pitwall import planner, strategy
    from pitwall.config import InputError
    from pitwall.sim import facts, full
    F, box = facts.archive(), {}
    report = json.loads((ROOT / "reports" / "twin_v7.json").read_text())
    results = table("results")
    for i, f in enumerate(F):
        if f["season"] < 2025:
            continue
        assert all((g["season"], g["round"]) < (f["season"], f["round"]) for g in F[:i])
        e = starters(results, f["season"], f["round"])
        p = full.fit(F[:i], report["chosen"]["spread"], report["chosen"]["ease"])
        try:
            beta = planner.known_costs(strategy.parameters(f["season"], f["circuit"], f["round"]), f["typical"]).beta
        except InputError:
            beta = None
        r = full.run(full.Race(p, f["grid"], f["form"], laps=f["scheduled"], circuit=f["circuit"], draws=2000, seed=i + shift, beta=beta, rules=planner.rules_for(f["season"], f["circuit"], ())))
        place, true = r.places(), e.position.to_numpy()
        assert (np.sort(place, 1) == np.arange(1, len(e) + 1)).all() and (np.sort(true) == np.arange(1, len(e) + 1)).all()
        win = ((place == 1).mean(0) + .00075) / (1 + .00075 * len(e))
        pod = np.clip((place <= 3).mean(0), .00075, 1 - .00075)
        w, q, n = np.full(30, .3), np.full(30, .5), np.full(30, 1.5)
        for g in F[:i]:
            np.add.at(w, g["grid"].astype(int)[g["final"] == 1], 1)
            np.add.at(q, g["grid"].astype(int)[g["final"] <= 3], 1)
            np.add.at(n, g["grid"].astype(int), 1)
        at = np.where(e.grid > 0, e.grid, len(e)).argsort(kind="stable").argsort()
        b = w[at] / w[at].sum()  # counts, not rates: places 21 and 22 hardly exist before 2026, and a rate would favour them
        h = (q / n)[at]
        for _ in range(30):
            h = np.minimum(h * 3 / h.sum(), 1)
        y = true <= 3
        ll = lambda v, y=y: float(-np.where(y, np.log(np.clip(v, 1e-6, 1)), np.log(np.clip(1 - v, 1e-6, 1))).mean())
        box.setdefault(f["season"], []).append((-np.log(win[true == 1][0]), -np.log(b[true == 1][0]), ll(pod), ll(h), np.abs(place.mean(0) - true).mean(), np.abs(at + 1 - true).mean()))
    out = {}
    for y, v in box.items():
        c = next(b for k, b in report["scores"].items() if k.startswith(str(y)))["models"]
        m = np.mean(v, 0)
        out[y] = {k: dict(claimed=[c["Simulator"][k], c["Grid only"][k]], rebuilt=[float(m[2 * j]), float(m[2 * j + 1])]) for j, k in enumerate(("win", "podium", "order"))}
    return out


# ---------------------------------------------------------------- tyre sets and lap times shown before they happened
def early():
    """2025 and 2026, every running car at every lap: does the server name a tyre set before its out lap had begun, or use a lap time that was not finished?

    All car-laps go through the functions the pages use, 250 of them also through the pages. `old_rule` counts what the first look found: the leader's lap taken for the car's own."""
    from fastapi.testclient import TestClient

    from pitwall import api, routes_replay
    laps, stints, races = table("laps"), table("stints"), table("races").dropna(subset=["session_key"])
    n = dict(car_laps=0, old_rule_set=0, old_rule_lap=0, set_too_early=0, lap_too_early=0, tyre_age_ahead=0, pit_mark_too_early=0, gone_while_running=0)
    pick, asked, example = np.random.default_rng(4), dict(pages=0, wrong_set=0, wrong_pace=0), []
    with TestClient(api.app, base_url="http://127.0.0.1") as web:
        get = lambda path, **q: web.get("/api/v1" + path, params=q).json()
        for r in races[races.season >= 2025].itertuples():
            mine = laps[laps.session_key == r.session_key]
            d, body, circuit = api.race_frames(r.season, r.round), get(f"/races/{r.season}/{r.round}"), get(f"/circuit/cars/{r.season}/{r.round}")
            zero = mine.date_start.min()
            begin = {(a, b): (t - zero).total_seconds() for a, b, t in zip(mine.driver_number, mine.lap_number, mine.date_start) if pd.notna(t)}
            time_ = {(a, b): v for a, b, v in zip(mine.driver_number, mine.lap_number, mine.lap_duration) if v == v}
            _, _, out = ends_of(mine)
            over = {}
            for a, b in zip(mine.driver_number, mine.lap_number):
                v = [begin[a, b] + time_[a, b]] if (a, b) in begin and (a, b) in time_ else []
                v += [begin[a, b + 1]] if (a, b + 1) in begin else []
                if v:
                    over.setdefault(a, {})[b] = min(v)
            records = {c: g.sort_values("stint_number") for c, g in stints[stints.session_key == r.session_key].groupby("driver_number")}
            place = {c["code"]: i for i, c in enumerate(circuit["cars"])}
            for k in range(1, len(d["cut"]) + 1):
                cut = min(e[k] for e in over.values() if k in e) + 30
                for i, car in enumerate(d["numbers"]):
                    j = place[d["codes"][i]]
                    if circuit["pit"][k - 1][j]:
                        at = max((a for a, t in over.get(car, {}).items() if t <= cut - 30), default=0) + 1
                        n["pit_mark_too_early"] += at not in out.get(car, ()) and begin.get((car, at + 1), 0) > cut - 30
                    if not d["alive"][k - 1, i]:
                        continue
                    n["car_laps"] += 1
                    n["gone_while_running"] += circuit["behind"][k - 1][j] is None
                    done = max((a for a, t in over.get(car, {}).items() if t <= cut), default=0)
                    if car in records:
                        rec = records[car][records[car].lap_start <= k]
                        first = int(rec.lap_start.iloc[-1]) if len(rec) else 1
                        real = next((q for q in (first, first + 1, first - 1) if q in out.get(car, ())), first)
                        n["old_rule_set"] += len(rec) > 1 and begin.get((car, real), 0) > cut
                    n["old_rule_lap"] += any((car, q) in time_ for q in range(max(done + 1, 2), k + 1))
                    now = routes_replay.on_car(r.season, r.round, k, i)
                    n["lap_too_early"] += routes_replay.known(r.season, r.round)["done"][k - 1][i] > done
                    if now:
                        set_ = [t for t in routes_replay.known(r.season, r.round)["tyres"][i] if t["known"] <= k][-1]
                        if set_["start"] > 1 and begin.get((car, set_["start"]), 0) > cut:
                            n["set_too_early"] += 1
                            example.append((r.season, r.round, k, d["codes"][i]))
                        n["tyre_age_ahead"] += body["tyre_age"][k - 1][i] != now["age"]
                    if pick.random() < 250 / 52000 and now:
                        p, s = get(f"/plan/{r.season}/{r.round}", lap=k, code=d["codes"][i]), get("/strategy", season=r.season, rd=r.round, lap=k, code=d["codes"][i])
                        asked["pages"] += 1
                        asked["wrong_set"] += p["tyre"]["compound"] != now["compound"] or s.get("tyre", now["compound"]) != now["compound"] or p["tyre"]["age"] != now["age"]
                        v = [time_[car, q] for q in range(2, done + 1) if (car, q) in time_ and q not in out.get(car, ())]
                        shown = (p["advice"].get("inputs") or {}).get("pace_s")
                        asked["wrong_pace"] += shown is not None and abs(shown - np.median(v)) > .011
    return dict(n, asked=asked, examples=example[:6])


# ---------------------------------------------------------------- learned pit policies
def policies(folder=None, bend=None, everyone=True):
    """Places of the learned policy PPO, of three simple plans and of the reacting plan, with other luck than in the study. Games, scores, averages and the PPO network are computed here.

    Also checks that rewards add up, that no stop is made on the last lap and that every policy makes only legal stops. The networks lie in AUDIT_RL, they are not in the project."""
    import torch

    from pitwall.sim import env, facts, full, rl
    folder = Path(folder or os.environ["AUDIT_RL"])
    p = full.fit(facts.archive()[:46], *rl.full_study.settings())
    nets = []
    for s in range(5):
        w = [v.numpy().astype(float) for v in torch.load(folder / f"PPO_{s}.pt", weights_only=True).values()]
        nets.append(w)

    def forward(w, x):
        for a, b in zip(w[:-2:2], w[1:-2:2]):
            x = np.maximum(x @ a.T + b, 0)
        return x @ w[-2].T + w[-1]
    worst = [0.]

    def play(f, car, tyre, choose, seed):
        g = env.Pits(rl.start(f, car, tyre, p, seed, 300, bend=bend), car)
        r, paid = g.race, np.zeros(300)
        while r.on.any():
            mask = g.mask()
            a = np.where(g.done, 0, choose(g, mask))
            assert mask[np.arange(300), a].all() and not (a[(r.last - r.lap) == 0] > 0).any()
            paid += g.step(a)[0]
        worst[0] = max(worst[0], float(np.abs(paid - (g.first - g.phi)).max()))
        return r.places()[:, car].mean()
    rows = {}
    for n, (f, picks) in enumerate(rl.events()):
        for car, tyre, real in picks if everyone else picks[1:2]:
            seed = 8_000_000 + 1000 * n + car
            told = rl.start(f, car, tyre, p, 1, 1)
            menu = {"Dynamic programming, reacts": lambda g, m, q=rl.dynamic(told, car): q(g), "One stop at half distance": lambda g, m, q=rl.planned(rl.halfway(told, car)): q(g), "What the team did": lambda g, m, q=rl.planned(real): q(g)}
            for name, choose in menu.items():
                rows.setdefault(name, []).append((n, play(f, car, tyre, choose, seed)))
            for w in nets:
                rows.setdefault("PPO", []).append((n, play(f, car, tyre, lambda g, m, w=w: np.where(m, forward(w, g.observe().astype(float)), -1e9).argmax(1), seed)))
            r = full.run(rl.start(f, car, tyre, p, seed, 300, bend=bend))
            rows.setdefault("Usual habits of teams", []).append((n, r.places()[:, car].mean()))
    claimed = json.loads((ROOT / "reports" / "rl_v7.json").read_text())["comparison"]["results"]
    by = {k: pd.DataFrame(v, columns=["race", "place"]).groupby("race").place.mean() for k, v in rows.items()}
    ref, out = by["Dynamic programming, reacts"], dict(reward_error=worst[0])
    for k, v in by.items():
        d = (v - ref).to_numpy()
        b = d[np.random.default_rng(3).integers(0, len(d), (10000, len(d)))].mean(1)
        out[k] = dict(claimed=[claimed[k]["place"], claimed[k]["vs_dp"]["mean"]], rebuilt=[float(v.mean()), float(d.mean())], interval=np.quantile(b, [.025, .975]).round(3).tolist())
    return out


def levelled():
    """The same games with tyre wear that levels off, one car per race. Compare with "wear levels off" in reports/rl_v7.json."""
    out, r = policies(bend=20., everyone=False), json.loads((ROOT / "reports" / "rl_v7.json").read_text())["stress"]["results"]["wear levels off"]
    return {k: dict(claimed=[r[k][x] for x in ("mean", "low", "high")] if k in r else None, rebuilt=v["rebuilt"][1], interval=v["interval"]) for k, v in out.items() if k != "reward_error"}


CHECKS = dict(scores=scores, stops=stops, compound=compound, fingerprint=fingerprint, points=points, title=title, energy=energy, simulator=simulator, whole=whole, early=early, policies=policies, levelled=levelled)


if __name__ == "__main__":
    for name in sys.argv[1:] or list(CHECKS):
        print(name, json.dumps(CHECKS[name](), indent=1, default=float))
