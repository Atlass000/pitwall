"""What each archived race shows about the things the whole-race simulator needs. One record per race, never pooled here.

The simulator of a race may use the records of earlier races only, see `full.fit`.
"""
from functools import lru_cache

import numpy as np
from scipy.stats import theilslopes

from ..features import FEATURES, dataset
from ..tyres import aged, percent, straight

I = {n: i for i, n in enumerate(FEATURES)}
NEAR = 1.5     # seconds: close enough to try a pass
CROWD = .5     # when more than this share of the field leaves the pits together, it was a red flag or a procedure, not a choice
MIN_LAPS = 15  # clean laps a car needs before its pace counts


def runs(flag):
    """[(first, last), ...] of every unbroken run of True."""
    edge = np.diff(np.r_[0, np.asarray(flag, int), 0])
    return list(zip(np.flatnonzero(edge == 1), np.flatnonzero(edge == -1) - 1))


def crowd(pits, running):
    """Remove the laps on which most of the field left the pits together. [lap, car] in and out."""
    share = pits.sum(1) / np.maximum(running.sum(1), 1)
    return pits & (share <= CROWD)[:, None]


def overtakes(pos, pits, slow, running):
    """Places changed on the track: pairs that swap order over one lap, both running, neither near the pits, no caution. Arrays are [lap, car].

    The same function counts real and simulated races, so whatever it misses (two passes that cancel within a lap) it misses in both."""
    count = 0
    near = pits.copy()
    near[1:] |= pits[:-1]
    near[:-1] |= pits[1:]
    for k in range(1, len(pos)):
        if slow[k] or slow[k - 1]:
            continue
        ok = running[k] & running[k - 1] & ~near[k] & ~near[k - 1]
        a, b = pos[k - 1][ok], pos[k][ok]
        count += int(((a[:, None] < a[None]) & (b[:, None] > b[None])).sum())
    return count


def one(d, laps, results, neutral, losses):
    """Every measurement of one race. `d` is a record of features.dataset."""
    X, alive, T, m = d["X"], d["alive"], len(d["X"]), len(d["final"])
    cars = {c: i for i, c in enumerate(d["numbers"])}
    laps = laps[laps.driver_number.isin(cars)]
    distance = int(results.laps.max())
    out, inn, clean = (np.zeros((distance + 2, m), bool) for _ in range(3))
    time = np.full((distance + 2, m), np.nan)
    i, k = laps.driver_number.map(cars).to_numpy(), laps.lap_number.to_numpy(int)
    ok = k <= distance
    i, k = i[ok], k[ok]
    out[k, i], inn[k, i], clean[k, i], time[k, i] = laps.out[ok], laps["in"][ok], laps.clean[ok], laps.lap_duration[ok]
    seen = np.isfinite(time)
    slow = np.zeros(distance + 2, bool)
    field = laps[ok].groupby("lap_number").slow_field.first()
    slow[field.index.to_numpy(int)] = field.to_numpy(bool)
    slow[1] = False  # the standing start is always slow
    chosen = crowd(out, seen)
    # Pace: percent of the race's median lap, against the cars on the same lap.
    typical = np.nanmedian(np.where(clean, time, np.nan)) if clean.any() else np.nan
    rel = 100 * (np.where(clean, time, np.nan) / typical - 1)
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            by_lap = np.nanmedian(rel, 1, keepdims=True)
            pace = np.nanmedian(rel - by_lap, 0)
            pace[clean.sum(0) < MIN_LAPS] = np.nan
            noise = rel - by_lap - pace
            slow_ratio = np.nanmedian(time[slow]) / typical if slow.any() else np.nan
    # Fuel and track: how the field gets quicker from lap to lap, once the average tyre age is taken out.
    age, ages = np.zeros(m, int), np.zeros((distance + 2, m))
    for q in range(1, distance + 1):
        age = np.where(out[q], 0, age + (q > 1))
        ages[q] = age
    wear = straight(percent(aged(laps[ok]))) if clean.sum() > 300 else np.nan
    y = by_lap[:, 0] - (wear if np.isfinite(wear) else .05) * np.where(seen, ages, 0).sum(1) / np.maximum(seen.sum(1), 1)
    good = np.isfinite(y)
    trend = float(theilslopes(y[good], np.flatnonzero(good))[0]) if good.sum() > 20 else np.nan
    grid = np.argsort(np.argsort(d["grid"] + np.arange(m) * 1e-3))
    # Cautions with their kind, where race control was archived. A kind is the most serious one during the slow laps.
    cautions = []
    start = laps.date_start.min()
    lead_end = d["cut"] - 30.
    for a, b in runs(slow):
        kind = None
        if neutral is not None:
            t0, t1 = (lead_end[min(max(a - 2, 0), T - 1)], lead_end[min(b - 1, T - 1)])
            hit = [n.kind for n in neutral.itertuples() if (n.start - start).total_seconds() < t1 and (not hasattr(n.end, "year") or n.end != n.end or (n.end - start).total_seconds() > t0)]
            kind = next((x for x in ("RED", "SC", "VSC") if x in hit), "OTHER")
        cautions.append((int(a), int(b - a + 1), kind))
    gone = {int(i): int(max(results.laps.iloc[i] + 1, 1)) for i in np.flatnonzero(d["dnf"]) if results.laps.iloc[i] < distance}
    px, py = [], []
    for t in range(3, T - 1):  # lap t+1 is finished in snapshot t
        if slow[t + 1] or slow[t + 2]:
            continue
        order = np.argsort(np.where(alive[t], X[t, :, I["pos"]], 99))[:int(alive[t].sum())]
        for a, b in zip(order, order[1:]):
            if X[t, b, I["gap_ahead"]] < NEAR and alive[t + 1, a] and alive[t + 1, b] and X[t + 1, a, I["stops"]] == X[t, a, I["stops"]] and X[t + 1, b, I["stops"]] == X[t, b, I["stops"]]:
                px.append(X[t, a, I["pace10"]] - X[t, b, I["pace10"]])
                py.append(X[t + 1, b, I["pos"]] < X[t + 1, a, I["pos"]])
    # A plan is the share of the distance at which a car that saw the flag stopped, and whether the field was slow then.
    plans = [[(float((q - 1) / distance), bool(slow[q - 1] or slow[q])) for q in np.flatnonzero(chosen[:, c])] for c in range(m) if c not in gone]
    # Stops under caution: cars that could have stopped on the first two slow laps, by tyre age.
    react = []
    for q in {a + j for a, _, _ in cautions for j in (0, 1)}:
        if q < distance:
            react += [(int(ages[q, c]) / distance, bool(chosen[q + 1, c])) for c in range(m) if seen[q, c]]
    # Behind a safety car the gaps hold for two laps and then collapse. What is left of a gap after four laps, cars that did not stop.
    bunch = []
    for a, n, kind in cautions:
        if n >= 4 and kind in (None, "SC") and 4 <= a and a + 2 < T:
            was, now = X[a - 2, :, I["gap"]], X[a + 2, :, I["gap"]]
            ok = alive[a + 2] & (was > 15) & (was < 80) & (X[a + 2, :, I["stops"]] == X[a - 2, :, I["stops"]])
            bunch += (now / np.maximum(was, 1))[ok].tolist()
    first_lap = X[0, :, I["gap"]].astype(float) if d["cut"][0] < 600 else np.full(m, np.nan)
    pos = np.where(alive, X[..., I["pos"]], 99)
    return dict(season=d["season"], round=d["round"], circuit=d["circuit"], distance=distance, scheduled=d["total"], cars=m, grid=grid, final=d["final"], form=d["form"], pace=pace, typical=typical, wear=wear, bunch=bunch,
                noise=noise[np.isfinite(noise)][::7], trend=trend, slow_ratio=slow_ratio, slow=slow[1:distance + 1], cautions=cautions, known_kinds=neutral is not None, retired=gone,
                car_laps=int(results.laps.sum()), pass_x=np.array(px), pass_y=np.array(py, bool), plans=plans, react=react, first_gap=np.where(alive[0], first_lap, np.nan),
                stops=chosen.sum(0), overtakes=overtakes(pos, chosen[2:T + 2], slow[1:T + 1], alive), losses=losses, total_s=float(results.race_time_ms.min() / 1e3), margin=margin(results))


def margin(results):
    r = results[results.position <= 2].sort_values("position").race_time_ms.to_numpy(float)
    return float((r[1] - r[0]) / 1e3) if len(r) == 2 else np.nan


@lru_cache(maxsize=1)
def archive():
    """Records of every archived race in order of date. About a minute."""
    from ..etl import load
    from ..strategy import knowledge
    laps = dict(tuple(knowledge()["laps"].groupby("session_key")))
    stops = {k: (g.loss.to_numpy(), g.caution.to_numpy(bool)) for k, g in knowledge()["stops"].groupby("session_key")}
    neutral, results = dict(tuple(load("neutral").groupby("session_key"))), load("results")
    messages = set(load("race_control").session_key)
    out = []
    for d in dataset(rule="v7", at_start=True):
        r = results[(results.season == d["season"]) & (results["round"] == d["round"]) & ~results.status.isin(["Did not start", "Withdrew"])].sort_values("driver_number", ignore_index=True)
        key = d["session_key"]
        out.append(one(d, laps[key], r, neutral.get(key, load("neutral").iloc[:0]) if key in messages else None, stops.get(key, (np.zeros(0), np.zeros(0, bool)))) | dict(race=d["race"], codes=d["codes"], teams=d["teams"], session_key=key))
    return out
