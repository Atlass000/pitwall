"""Exploratory: what the 40 whole laps of car telemetry show. Melbourne 2025, laps 10 to 14, a drying track, two or three laps per car.

This is a test of the method and not of the drivers. Nothing here enters the fingerprint. Only summaries are written, never samples.
python -m pitwall.telemetry_look     writes reports/telemetry_look_v7.json
"""
import json

import numpy as np
from scipy.signal import find_peaks

from .config import REPORTS
from .stats.data import benjamini_hochberg

STEP = 10.  # metres. At 3.7 samples a second a car on a straight moves about 20 m between two samples


def on_track(distance, length, values, points):
    """Values at the same shares of the lap. Every lap is stretched to one length, because speed added up over a lap is up to 1.3% short."""
    d, v = np.asarray(distance, float), np.asarray(values, float)
    ok = np.isfinite(v)
    return np.interp(points, d[ok] / length, v[ok]) if ok.sum() > 5 else np.full(len(points), np.nan)


def corners(speed, length, prominence=30.):
    """Slowest points of the median lap. A corner has to cost 30 km/h to count."""
    return find_peaks(-np.asarray(speed), prominence=prominence, distance=max(int(80 / length * len(speed)), 1))[0]


def measure(lap, apexes):
    """Per corner: where the brake came on and full throttle came back, in metres from the common apex, slowest speed, lowest gear and engine speed there."""
    out, n = [], len(lap["speed"])
    for i, a in enumerate(apexes):
        lo = apexes[i - 1] if i else 0
        hi = apexes[i + 1] if i + 1 < len(apexes) else n - 1
        near = slice(max(a - 6, 0), min(a + 7, n))
        braking = lap["brake"][lo:a + 1] > 50
        start = np.nan
        if braking.any():
            last = np.flatnonzero(braking)[-1]
            while last > 0 and braking[last - 1]:
                last -= 1
            start = (a - (lo + last)) * STEP
        full = np.flatnonzero(lap["throttle"][a:hi + 1] >= 95)
        out.append(dict(brake_before=start, full_after=full[0] * STEP if len(full) else np.nan, slowest=lap["speed"][near].min(), gear=lap["gear"][near].min(), rpm=lap["rpm"][near].min()))
    return out


def warp(a, b, window=8):
    """Dynamic time warping: mean difference after letting two traces slide against each other by up to `window` steps."""
    n, m = len(a), len(b)
    cost = np.full((n + 1, m + 1), np.inf)
    cost[0, 0] = 0
    for i in range(1, n + 1):
        for j in range(max(1, i - window), min(m, i + window) + 1):
            cost[i, j] = abs(a[i - 1] - b[j - 1]) + min(cost[i - 1, j], cost[i, j - 1], cost[i - 1, j - 1])
    return cost[n, m] / n


def beyond_chance(value, who, when, draws=5000, seed=1):
    """Do laps of one car resemble each other more than laps of any cars? Values are centred per lap number, because the track dried.
    Returns the share of variation between cars, what shuffled names give, and p. Names are shuffled within a lap number."""
    v, who, when = (np.asarray(x) for x in (value, who, when))
    ok = np.isfinite(v)
    v, who, when = v[ok].astype(float), who[ok], when[ok]
    for k in np.unique(when):
        v[when == k] -= v[when == k].mean()
    _, w = np.unique(who, return_inverse=True)
    size = np.bincount(w)
    if not (v @ v) or len(v) < 10:
        return None

    def share(x):
        return float((np.bincount(w, x) ** 2 / size).sum() / (x @ x))
    rng, own = np.random.default_rng(seed), share(v)
    at = [np.flatnonzero(when == k) for k in np.unique(when)]
    null = []
    for _ in range(draws):
        x = v.copy()
        for i in at:
            x[i] = v[rng.permutation(i)]
        null.append(share(x))
    return dict(share=own, shuffled=float(np.mean(null)), p=float((np.sum(np.array(null) >= own - 1e-12) + 1) / (draws + 1)), laps=len(v), cars=len(size))


def study(season=2025, rd=1):
    from .etl import load
    from .routes_data import one_lap, telemetry_list
    items = [i for i in telemetry_list(season=season, rd=rd, fastest=200)]
    res = load("results")
    team = res[(res.season == season) & (res["round"] == rd)].set_index("code").constructor.to_dict()
    tyres = load("stints")
    raw = [one_lap(season, rd, i["code"], i["lap_number"]) for i in items]
    length = 5278.
    points = np.arange(0, 1, STEP / length)
    laps = [{c: on_track(r["distance"], r["length"], r[c], points) for c in ("speed", "throttle", "brake", "gear", "rpm")} for r in raw]
    who, when = [i["code"] for i in items], [i["lap_number"] for i in items]
    S = np.array([x["speed"] for x in laps])
    apex = corners(np.median(S, 0), length)
    M = [measure(x, apex) for x in laps]
    tests = []
    for i, a in enumerate(apex):
        for c in ("brake_before", "full_after", "slowest", "gear", "rpm"):
            v = np.array([m[i][c] for m in M], float)
            r = beyond_chance(v, who, when)
            if r:
                within = [np.nanstd(v[np.array(who) == d], ddof=1) for d in set(who) if np.isfinite(v[np.array(who) == d]).sum() > 1]
                tests.append(dict(corner=i + 1, at_m=int(a * STEP), measure=c, median=float(np.nanmedian(v)), low=float(np.nanpercentile(v, 10)), high=float(np.nanpercentile(v, 90)), same_car=float(np.nanmedian(within)), **r))
    for t, q in zip(tests, benjamini_hochberg([t["p"] for t in tests])):
        t["q"] = float(q)
    whole = {}
    for name, f in (("full throttle, share of the lap", lambda x: (x["throttle"] >= 95).mean()), ("brake on, share of the lap", lambda x: (x["brake"] > 50).mean()), ("top speed, km/h", lambda x: x["speed"].max())):
        v = [f(x) for x in laps]
        whole[name] = dict(median=float(np.median(v)), low=float(np.percentile(v, 10)), high=float(np.percentile(v, 90)), **beyond_chance(v, who, when))
    # Whole traces: are two laps of one car closer than laps of two cars?
    centred = S - np.array([S[np.array(when) == k].mean(0) for k in when])
    n, close = len(S), []
    for i in range(n):
        for j in range(i + 1, n):
            kind = "same car" if who[i] == who[j] else "team-mates" if team[who[i]] == team[who[j]] else "different teams"
            close.append((i, j, kind, warp(centred[i][::3], centred[j][::3], 3)))
    D = np.full((n, n), np.inf)
    for i, j, _, d in close:
        D[i, j] = D[j, i] = d
    names = np.array(who)
    nearest = float((names[D.argmin(1)] == names).mean())
    rng = np.random.default_rng(2)
    null = []
    for _ in range(5000):
        x = names.copy()
        for k in set(when):
            at = np.flatnonzero(np.array(when) == k)
            x[at] = x[rng.permutation(at)]
        null.append((x[D.argmin(1)] == x).mean())
    trace = {k: dict(mean=float(np.mean([d for *_, t, d in close if t == k])), pairs=sum(t == k for *_, t, _ in close)) for k in ("same car", "team-mates", "different teams")}
    session = items and int(load("races").query("season == @season and round == @rd").session_key.iloc[0])
    st = tyres[tyres.session_key == session]
    num = res[(res.season == season) & (res["round"] == rd)].set_index("code").driver_number
    on = [next((s.compound for s in st[(st.driver_number == num[c])].itertuples() if s.lap_start <= k <= s.lap_end), None) for c, k in zip(who, when)]
    out = dict(kind="estimated", status="exploratory", race="Melbourne 2025", laps=n, cars=len(set(who)), lap_numbers={str(k): when.count(k) for k in sorted(set(when))}, tyres={str(k): on.count(k) for k in set(on)}, corners=len(apex), step_m=STEP,
               lap_time=beyond_chance([i["lap_duration"] for i in items], who, when), corner_tests=tests, found=sum(t["q"] < .05 for t in tests), tests=len(tests), whole_lap=whole,
               traces=dict(distance_km_h=trace, nearest_is_same_car=nearest, by_chance=float(np.mean(null)), p=float((np.sum(np.array(null) >= nearest - 1e-12) + 1) / 5001)))
    clean = json.loads(json.dumps(out, default=float), parse_float=lambda s: round(float(s), 4))
    (REPORTS / "telemetry_look_v7.json").write_text(json.dumps(clean, indent=1))
    return clean


if __name__ == "__main__":
    r = study()
    print(json.dumps({k: v for k, v in r.items() if k != "corner_tests"}, indent=1))
    for t in sorted(r["corner_tests"], key=lambda t: t["p"])[:12]:
        print(t)
