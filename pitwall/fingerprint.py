"""What a driver does with a car, race by race, from lap and sector times. Rules and limits: docs/DRIVER_FINGERPRINT.md

One row per car and race. No telemetry is used here, because whole laps of it exist for one race only (see telemetry_look.py).
"""
from functools import lru_cache

import numpy as np
import pandas as pd

from .etl import load
from .features import race_arrays

# Known in all four seasons. Every value is relative to the cars on the same lap, so circuit, weather, fuel and rule era cancel to a first order.
PACE = ["pace", "peak", "quali", "sector1", "sector2", "sector3"]
STYLE = ["quali_vs_race", "spread", "mistakes", "fade", "start", "close_share", "traffic_cost", "pass_rate", "hold_rate"]
CAR = ["trap", "speed1", "speed2"]  # speed traps: mostly wing and engine
FEATURES = PACE + STYLE + CAR
EXTRA = ["tyre_slope"]  # 2025 and 2026 only, so never part of a comparison between seasons
MEANING = dict(
    pace="Median clean lap against the field, %", peak="Fastest tenth of clean laps against the own median, %", quali="Best qualifying lap against the field, %",
    sector1="Sector 1 against the own whole lap, %", sector2="Sector 2 against the own whole lap, %", sector3="Sector 3 against the own whole lap, %",
    quali_vs_race="Qualifying gap minus race pace, %", spread="Lap to lap scatter of clean laps, %", mistakes="Green laps lost by more than 4%, share",
    fade="Pace in the last third minus the first third, %", start="Places gained on lap 1, against the usual for that grid slot", close_share="Clean laps begun within 1.5 s of a car ahead, share",
    traffic_cost="Pace close behind a car minus pace in free air, %",
    pass_rate="Passes on track per lap begun within 1.5 s, share",  # noqa: S106 - no password, the word is "pass"  # nosec B106
    hold_rate="Laps begun with a car within 1.5 s behind that kept the place, share",
    trap="Speed trap against the field, %", speed1="Speed at the first split against the field, %", speed2="Speed at the second split against the field, %",
    tyre_slope="Extra time lost per lap of tyre age against the field, %", wet_pace="Median green lap on wet tyres against the other cars on wet tyres, %")
CLOSE, FREE, ENOUGH = 1.5, 3., 15
# The feed stamps lap 1 with a restart in these races, or the race was stopped on it, so places gained on lap 1 mean something else.
NO_START = {(2023, 21), (2024, 4), (2024, 8)}
# A new name on the door is not a new team.
LINEAGE = dict(alphatauri="racing_bulls", rb="racing_bulls", alfa="sauber", audi="sauber")


def lineage(team):
    return LINEAGE.get(team, team)


def laps_used():
    """Every race lap with `clean` as the written rule has it, `wet`, and the reasons laps were left out, counted."""
    from .strategy import lap_table
    laps = lap_table()
    cols = ["session_key", "driver_number", "lap_number"]
    laps = laps.merge(load("laps")[[*cols, "duration_sector_1", "duration_sector_2", "duration_sector_3", "i1_speed", "i2_speed", "st_speed"]], on=cols, how="left")
    end = laps.date_start + pd.to_timedelta(laps.lap_duration, unit="s")
    caution = np.zeros(len(laps), bool)
    windows = load("neutral")
    for w in windows.itertuples():  # these exist for 2025 and 2026. Before that only `slow_field` can tell
        stop = w.end if pd.notna(w.end) else pd.Timestamp.max.tz_localize("UTC")
        caution |= ((laps.session_key == w.session_key) & (laps.date_start < stop) & (end > w.start)).to_numpy()
    s = load("stints").dropna(subset=["lap_start", "lap_end"])
    s = s[s.lap_end >= s.lap_start]
    t = pd.DataFrame([(x.session_key, x.driver_number, k, x.compound, x.stint_number, x.tyre_age_at_start + k - x.lap_start) for x in s.itertuples() for k in range(int(x.lap_start), int(x.lap_end) + 1)],
                     columns=[*cols, "compound", "stint", "age"]).drop_duplicates(cols, keep="last")
    laps = laps.merge(t, on=cols, how="left")
    laps["wet"] = laps.compound.isin(["INTERMEDIATE", "WET"])
    laps["green"] = ~(laps.out | laps["in"] | laps.slow_field | caution | (laps.lap_number == 1)) & laps.lap_duration.notna()
    laps["clean"] = laps.clean & laps.green & ~laps.wet
    # In the rain the whole field is slow, so `slow_field` would throw every wet lap away. The caution windows are enough here, because tyres and windows exist for the same races.
    laps["wet_green"] = laps.wet & ~(laps.out | laps["in"] | caution | (laps.lap_number == 1)) & laps.lap_duration.notna()
    why = np.select([laps.lap_duration.isna(), laps.lap_number == 1, laps.out | laps["in"], laps.slow_field | caution, laps.wet, ~laps.clean], ["no time", "lap 1", "pit lap", "caution or slow field", "wet tyres", "outlier"], "clean")
    return laps, pd.Series(why).value_counts().to_dict()


def against_field(laps, column, mask, least=5):
    """Percent off the median of the cars that did the same lap under the same rule. Laps with fewer than `least` such cars say nothing."""
    v = laps[column].where(mask)
    g = v.groupby([laps.session_key, laps.lap_number])
    return (100 * (v / g.transform("median") - 1)).where(g.transform("count") >= least)


def battles(end, green, clean):
    """Laps begun close behind the next car in the running order, and what came of them.

    A pass counts only if both cars ran a green lap without a stop, and the car ahead was not slowed by trouble of its own (`clean`).
    So places won in the pits, under a caution or from a broken car are never counted. Returns [cars, 4]: chances, passes, attacks faced, places lost.
    """
    out = np.zeros((end.shape[0], 4))
    for k in range(1, end.shape[1] - 1):
        t = end[:, k]
        order = [i for i in np.argsort(t) if np.isfinite(t[i])]
        for a, b in zip(order[1:], order):  # a runs behind b
            if t[a] - t[b] <= CLOSE and green[a, k + 1] and clean[b, k + 1] and np.isfinite(end[a, k + 1]) and np.isfinite(end[b, k + 1]):
                won = end[a, k + 1] < end[b, k + 1]
                out[a, 0] += 1
                out[a, 1] += won
                out[b, 2] += 1
                out[b, 3] += won
    return out


def ahead(end):
    """Seconds to the car that crossed the line before, lapped cars included, because they are in the way too. [car, lap] for the lap that begins there."""
    gap = np.full(end.shape, np.nan)
    times = np.sort(end[np.isfinite(end)])
    k = np.searchsorted(times, end, side="left") - 1
    ok = np.isfinite(end) & (k >= 0)
    gap[ok] = end[ok] - times[k[ok]]
    return np.where(np.isfinite(end) & ~ok, 99., gap)


def starts(results, first_lap):
    """Places gained on lap 1 minus what that grid slot usually gave in earlier races, pulled toward zero by ten races' worth."""
    total, n = np.zeros(31), np.full(31, 10.)
    out = {}
    for (season, rd), g in results.groupby(["season", "round"], sort=True):
        if (season, rd) in NO_START:
            continue
        now = []
        for x in g.itertuples():
            pos = first_lap.get((season, rd, x.driver_number))
            if pos is None or x.grid <= 0:
                continue
            slot = min(int(x.grid), 30)
            out[season, rd, x.driver_number] = x.grid - pos - total[slot] / n[slot]
            now.append((slot, x.grid - pos))
        for slot, v in now:
            total[slot] += v
            n[slot] += 1
    return out


def tyre_slopes(laps):
    """Per car: extra loss per lap of tyre age. Lap time (%) = stint + lap trend + wear of the compound, then the slope of what is left over."""
    out = {}
    d = laps[laps.clean & laps.compound.isin(["SOFT", "MEDIUM", "HARD"]) & laps.age.notna()]
    for key, g in d.groupby("session_key"):
        run = g.driver_number * 100 + g.stint
        g = g[run.groupby(run).transform("size") >= 6]
        run = g.driver_number * 100 + g.stint
        if len(g) < 100:
            continue
        within = lambda v: (v - v.groupby(run).transform("mean")).to_numpy(float)
        y, age = within(100 * g.lap_duration / g.lap_duration.median()), within(g.age)
        X = np.column_stack([within(g.age * (g.compound == c)) for c in ("SOFT", "MEDIUM", "HARD")] + [within(g.lap_number.astype(float) ** 2 / 100)])
        left = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
        for car, i in g.groupby(g.driver_number.to_numpy()).indices.items():
            if len(i) >= ENOUGH and age[i] @ age[i] > 100:
                out[key, car] = float(left[i] @ age[i] / (age[i] @ age[i]))
    return out


def qualifying():
    """Best lap in the first part of qualifying, where every car runs, against the field median. Source: F1DB."""
    from .history import table
    q = table("qualifying")
    q = q[q.year >= 2023]
    best = q.q1_millis.fillna(q.time_millis)
    gap = 100 * (best / best.groupby(q.race_id).transform("median") - 1)
    return {(int(y), int(r), int(n)): float(v) for y, r, n, v in zip(q.year, q["round"], q.driver_number, gap) if v < 7}


@lru_cache(maxsize=1)
def race_table():
    """One row per car and race with FEATURES and EXTRA, counts of the laps behind them, and team, team-mate and circuit."""
    laps, why = laps_used()
    laps["rel"] = against_field(laps, "lap_duration", laps.clean)
    for k in (1, 2, 3):
        laps[f"rel{k}"] = against_field(laps, f"duration_sector_{k}", laps.clean)
    for name, col in (("trap", "st_speed"), ("speed1", "i1_speed"), ("speed2", "i2_speed")):
        laps[name] = against_field(laps, col, laps.clean)
    res = load("results")
    res = res[~res.status.isin(["Did not start", "Withdrew"])]
    slope, quali = tyre_slopes(laps), qualifying()
    raw = dict(tuple(load("laps").groupby("session_key")))
    rows, first_lap = [], {}
    for (key, season, rd, circuit), g in laps.groupby(["session_key", "season", "round", "circuit"]):
        field = res[(res.season == season) & (res["round"] == rd)]
        cars = sorted(set(field.driver_number) & set(g.driver_number))
        end, _, _ = race_arrays(raw[key], cars)
        index = {c: i for i, c in enumerate(cars)}
        g = g[g.driver_number.isin(cars)]
        i, k = g.driver_number.map(index).to_numpy(), g.lap_number.to_numpy(int)
        green, clean = np.zeros(end.shape, bool), np.zeros(end.shape, bool)
        green[i, k], clean[i, k] = g.green, g.clean
        gap = ahead(end)
        g = g.assign(gap=gap[i, k - 1])
        fights = battles(end, green, clean)
        for pos, j in enumerate(np.argsort(end[:, 1]), 1):
            if np.isfinite(end[j, 1]):
                first_lap[season, rd, cars[j]] = pos
        for car, d in g.sort_values("lap_number").groupby("driver_number"):
            c = d[d.rel.notna()]
            if len(c) < ENOUGH:
                continue
            med = lambda v, n=5: float(v.median()) if v.notna().sum() >= n else np.nan
            third = d.lap_number.max() / 3
            early, late = c.rel[c.lap_number <= third], c.rel[c.lap_number > 2 * third]
            near, free = c.rel[c.gap <= CLOSE], c.rel[c.gap >= FREE]
            smooth = c.rel - c.rel.rolling(5, center=True, min_periods=3).median()
            running = d[d.green & ~d.wet]
            pace, f = float(c.rel.median()), fights[index[car]]
            q = quali.get((season, rd, car), np.nan)
            rows.append(dict(
                session_key=key, season=season, round=rd, circuit=circuit, driver_number=car, laps=len(c), chances=int(f[0]), passes=int(f[1]), attacks=int(f[2]), lost=int(f[3]),
                pace=pace, peak=float(c.rel.quantile(.1)) - pace, quali=q, quali_vs_race=q - pace, spread=1.48 * float(smooth.abs().median()), mistakes=float((running.lap_duration > running.own * 1.04).mean()),
                **{f"sector{s}": med(c[f"rel{s}"]) - pace for s in (1, 2, 3)}, trap=med(c.trap), speed1=med(c.speed1), speed2=med(c.speed2),
                fade=med(late) - med(early), close_share=float((c.gap <= CLOSE).mean()), traffic_cost=med(near) - med(free),
                pass_rate=(f[1] + 1) / (f[0] + 12), hold_rate=1 - (f[3] + 1) / (f[2] + 12),  # a few laps of battle say little, so both are pulled toward the usual rate
                tyre_slope=slope.get((key, car), np.nan)))
    out = pd.DataFrame(rows)
    begin = starts(res, first_lap)
    out["start"] = [begin.get(k, np.nan) for k in zip(out.season, out["round"], out.driver_number)]
    out = named(out)
    out.attrs["laps"] = why
    return out


def named(rows):
    res = load("results")
    out = rows.merge(res[["season", "round", "driver_number", "code", "driver", "constructor_id", "constructor"]], on=["season", "round", "driver_number"])
    out["team"] = out.constructor_id.map(lineage)
    out["order"] = out.season * 100 + out["round"]
    return out.sort_values(["order", "team", "code"], ignore_index=True)


@lru_cache(maxsize=1)
def wet_table(least=8):
    """Pace on intermediates and full wets, per car and race. The laps must be within 7% of the wet cars around them, so slides and slow punctures are left out."""
    laps, _ = laps_used()
    usual = laps.lap_duration.where(laps.wet_green).groupby([laps.session_key, laps.lap_number]).transform("median")
    laps["rel"] = against_field(laps, "lap_duration", laps.wet_green & ((laps.lap_duration / usual - 1).abs() < .07))
    g = laps[laps.rel.notna()].groupby(["session_key", "season", "round", "circuit", "driver_number"]).rel.agg(wet_pace="median", laps="size").reset_index()
    return named(g[g.laps >= least])


def views(t, columns=tuple(FEATURES)):
    """The same rows seen in three ways: against the field, against the team-mate, and the mean of the two cars (what a team shares)."""
    columns = list(columns)
    g = t.groupby(["order", "team"])
    size, total = g.code.transform("size"), g[columns].transform(lambda v: v.sum(min_count=2))
    pair = total.where(size == 2)
    return dict(field=t[columns], mate=2 * t[columns] - pair, car=pair / 2)
