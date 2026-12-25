"""Causal race snapshots. One frame per completed leader lap, built only from laps finished by the cut.

cut(k) = moment the first car completes lap k, plus DELAY seconds. Nothing time-stamped after the cut is read.
Final results are used for labels only. Form features use races strictly before the event.
"""
import numpy as np
import pandas as pd

from .config import STORE
from .etl import load

DELAY = 30.0
# Planned distances known before each race. Never replaced by the distance actually run.
NOMINAL = dict(albert_park=58, americas=56, bahrain=57, baku=51, catalunya=66, hungaroring=70, imola=63,
               interlagos=71, jeddah=50, losail=57, madring=57, marina_bay=62, miami=57, monaco=78, monza=53,
               red_bull_ring=71, rodriguez=71, sepang=56, shanghai=56, silverstone=52, spa=44, suzuka=53,
               vegas=50, villeneuve=70, yas_marina=58, zandvoort=72)
FEATURES = ["pos", "gap", "gap_ahead", "gap_behind", "grid", "progress", "laps_left", "gap_per_lap", "pace3", "pace10",
            "last_lap", "stops", "stops_vs_field", "since_stop", "age_vs_leader", "form_driver", "form_team",
            "form_grid", "form_missing", "neutral", "gained", "stale", "field"]
FORM_RACES = 6


def scheduled(circuit, planned=None):
    """The published distance. A race may carry its own in `planned`, otherwise the circuit's is used."""
    return int(planned) if planned is not None and np.isfinite(planned) else NOMINAL[circuit]


def form_table(results):
    """Point-in-time form: mean of the previous FORM_RACES starts, before each event."""
    r = results.sort_values(["season", "round"]).copy()
    r["order"] = r.season * 100 + r["round"]
    n = r.groupby("order").driver_id.transform("size")
    r["score"] = 1 - (r.position - 1) / (n - 1)
    r["grid_score"] = 1 - (r.grid.where(r.grid > 0, n) - 1) / (n - 1)
    out = []
    past_driver, past_team, past_grid = {}, {}, {}
    for order, race in r.groupby("order", sort=True):
        for x in race.itertuples():
            d, t, g = past_driver.get(x.driver_id, []), past_team.get(x.constructor_id, []), past_grid.get(x.driver_id, [])
            team = np.mean(t[-2 * FORM_RACES:]) if t else np.nan
            out.append((order, x.driver_id, np.mean(d[-FORM_RACES:]) if d else team, team,
                        np.mean(g[-FORM_RACES:]) if g else team, float(not d)))
        for x in race.itertuples():
            past_driver.setdefault(x.driver_id, []).append(x.score)
            past_grid.setdefault(x.driver_id, []).append(x.grid_score)
            past_team.setdefault(x.constructor_id, []).append(x.score)
    f = pd.DataFrame(out, columns=["order", "driver_id", "form_driver", "form_team", "form_grid", "form_missing"])
    return f.fillna({"form_driver": .4, "form_team": .4, "form_grid": .4})


def race_arrays(laps, cars, either=False):
    """Lap-end times (s from first start), durations and pit-out flags as [car, lap] arrays.

    A lap ends when the next one starts. Its own start plus duration is used only if no next lap exists, and that depends on what comes later.
    With `either` the earlier of the two counts, because each of them is known at its own moment. See docs/DATA_LEAKAGE_AUDIT.md.
    """
    laps = laps[laps.driver_number.isin(cars)]
    n = int(laps.lap_number.max())
    index = {c: i for i, c in enumerate(cars)}
    start = np.full((len(cars), n + 2), np.nan)
    dur = np.full((len(cars), n + 1), np.nan)
    out = np.zeros((len(cars), n + 1), bool)
    seen = np.zeros((len(cars), n + 1), bool)
    zero = laps.date_start.min()
    i, k = laps.driver_number.map(index).to_numpy(), laps.lap_number.to_numpy(int)
    start[i, k] = (laps.date_start - zero).dt.total_seconds()
    dur[i, k] = laps.lap_duration
    out[i, k] = laps.is_pit_out_lap.fillna(False).astype(bool)
    seen[i, k] = True
    out[:, 1] = False
    end = np.where(np.isfinite(start[:, 1:]), start[:, 1:], np.nan)  # start of lap k+1 is the end of lap k
    fallback = start[:, :-1] + dur
    end = np.fmin(end, fallback) if either else np.where(np.isfinite(end), end, fallback)
    end[:, 0] = np.nan
    end[~seen] = np.nan
    dur = np.where(np.isfinite(dur), dur, end - start[:, :-1])
    return end, dur, out


def frames(entries, laps, circuit, form, upto=None, total=None, rule="v6"):
    """`total` is the scheduled distance, by default the circuit's. Return X [cut, car, feature], order [cut, car], alive mask and metadata for one race.

    `rule` says which cars still count as running. The frozen models were fitted with "v6": a car without a finished lap does not count.
    With "v7" its clock starts at lights out, a car once judged out stays out until it finishes another lap, and the end of a lap never waits
    for a later row (`either` above). See docs/PROTOCOL_V7_MODELS.md.
    """
    if rule not in ("v6", "v7"):
        raise ValueError(f"Unknown rule {rule}")
    entries = entries.sort_values("driver_number", ignore_index=True)
    cars = entries.driver_number.tolist()
    m = len(cars)
    grid = entries.grid.where(entries.grid > 0, m).to_numpy(float)
    f = entries[["driver_id"]].merge(form, on="driver_id", how="left")
    end, dur, out = race_arrays(laps, cars, either=rule == "v7")
    total = total or NOMINAL[circuit]
    last = end.shape[1] - 1
    X, orders, alive, cuts = [], [], [], []
    gone, before = np.zeros(m, bool), np.zeros(m, int)
    for k in range(1, last + 1):
        if not np.isfinite(end[:, k]).any():
            break
        cut = np.nanmin(end[:, k]) + DELAY
        if upto is not None and cut > upto:
            break
        known = np.isfinite(end) & (end <= cut)
        done = np.where(known.any(1), last - np.argmax(known[:, ::-1], axis=1), 0)
        crossing = np.where(done > 0, end[np.arange(m), done], np.inf)
        order = np.lexsort((grid, crossing, -done))
        pos = np.empty(m)
        pos[order] = np.arange(m)
        masked = np.where(known, end, np.inf)
        first = masked.min(0)
        gap = np.full(m, 300.0)
        gap[done > 0] = crossing[done > 0] - first[done[done > 0]]
        d = np.where(known, dur, np.nan)
        lead = order[0]
        lead_lap = d[lead, done[lead]] if np.isfinite(d[lead, done[lead]]) else 90.0
        stale = np.where(done > 0, (cut - crossing) / max(lead_lap, 60), 9.0)
        if rule == "v7":
            waiting = done == 0
            gap[waiting] = cut - first[1]  # at least this far behind
            stale[waiting] = cut / max(lead_lap, 60)
            gone = (gone & (done == before)) | (stale >= 2.1)
            before = done
        lo = max(1, k - 11)
        window = d[:, lo:k + 1]
        counts = np.isfinite(window).sum(0)
        with np.errstate(all="ignore"):
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ref = np.where(counts >= 3, np.nanmedian(window, axis=0), np.nan)
                rel = window / ref - 1
                # The one value read from the lap in progress: whether it began in the pit lane. A car has already left the
                # pits by then, so it is known at the cut. No time from that lap is used.
                pitted = out[:, lo:k + 1] | np.pad(out[:, lo + 1:k + 1], ((0, 0), (0, 1)))
                green = np.where(pitted, np.nan, rel)
                pace10 = np.nanmedian(green, axis=1)
                pace3 = np.nanmedian(green[:, -4:], axis=1)
                last_lap = d[np.arange(m), done] / ref[np.clip(done - lo, 0, ref.size - 1)] - 1
                quick = np.nanmin(ref)
                neutral = float(ref[-1] / quick > 1.12) if np.isfinite(ref[-1]) and k > 1 else 0.0
        stopped = out & (np.arange(last + 1)[None] <= done[:, None])
        # a car starting an out-lap has stopped, visible once that out-lap is complete
        stops = stopped.sum(1)
        latest = np.where(stopped.any(1), last - np.argmax(stopped[:, ::-1], axis=1), 1)
        since = np.maximum(done - latest + 1, 0)
        ahead, behind = np.full(m, 60.0), np.full(m, 60.0)
        steps = np.clip(np.diff(gap[order]), 0, 60)
        ahead[order[1:]] = steps
        behind[order[:-1]] = steps
        ahead[lead] = 0
        left = max(total - k, 0)
        gap = np.clip(gap, 0, 300)
        x = np.column_stack([
            pos, gap, ahead, behind, grid - 1, np.full(m, min(k / total, 1)), np.full(m, left), gap / (left + 1),
            100 * np.nan_to_num(pace3), 100 * np.nan_to_num(pace10), 100 * np.clip(np.nan_to_num(last_lap), -1, 1), stops,
            stops - np.median(stops[done > 0]), since, since - since[lead], f.form_driver, f.form_team, f.form_grid,
            f.form_missing, np.full(m, neutral), grid - 1 - pos, np.clip(stale, 0, 9), np.full(m, m)])
        x[:, 8:11] = np.clip(x[:, 8:11], -10, 10)
        X.append(x)
        orders.append(pos + 1)
        alive.append(~gone if rule == "v7" else (done > 0) & (stale < 2.1))
        cuts.append(cut)
    pit_next = np.full((len(X), m), np.nan)
    for t in range(len(X)):  # label: does the car's next lap end in the pits?
        done = np.array([np.max(np.nonzero(np.isfinite(end[i]) & (end[i] <= cuts[t]))[0], initial=0) for i in range(m)])
        for i, h in enumerate(done):
            if h and h + 2 <= last and np.isfinite(end[i, h + 1]):
                pit_next[t, i] = float(out[i, h + 2])
    return dict(X=np.asarray(X, np.float32), order=np.asarray(orders), alive=np.asarray(alive), cut=np.asarray(cuts),
                pit_next=pit_next, total=total, codes=entries.code.tolist(), numbers=cars, teams=entries.constructor.tolist(),
                names=entries.driver.tolist())


def announced(total, laps, messages):
    """The distance as known at lights out. An aborted start or an extra formation lap has taken a lap off by then."""
    from .state import distance
    at = (messages.date - laps.date_start.min()).dt.total_seconds()
    m = messages[at > -4 * 3600]  # one session also carries messages of the day before
    return distance(total, list(zip(at[m.index], m.category, m.message))).known(0.)


def dataset(store=STORE, rule="v6", at_start=False):
    """Every archived race. `at_start` counts laps to go from the distance known at lights out where race control messages exist (2025 and 2026)."""
    results, laps, races = load("results", store), load("laps", store), load("races", store)
    messages = dict(tuple(load("race_control", store).sort_values("date").groupby("session_key"))) if at_start else {}
    form = form_table(results)
    data = []
    by_key = dict(tuple(laps.groupby("session_key")))
    for r in races.dropna(subset=["session_key"]).sort_values(["season", "round"]).itertuples():
        entries = results[(results.season == r.season) & (results["round"] == r.round)]
        entries = entries[~entries.status.isin(["Did not start", "Withdrew"])]
        total = scheduled(r.circuit, getattr(r, "planned", None))
        if r.session_key in messages:
            total = announced(total, by_key[r.session_key], messages[r.session_key])
        race = frames(entries, by_key[r.session_key], r.circuit, form[form.order == r.season * 100 + r.round], total=total, rule=rule)
        final = entries.sort_values("driver_number")
        race.update(season=int(r.season), round=int(r.round), race=r.race, circuit=r.circuit, session_key=int(r.session_key),
                    date=r.date, final=final.position.to_numpy(), classified=final.classified.to_numpy(),
                    dnf=final.status.isin(["Retired", "Accident", "Undertray"]).to_numpy() | (final.status.eq("Lapped") & ~final.classified).to_numpy(),
                    grid=np.where(final.grid > 0, final.grid, len(final)),
                    form=final[["driver_id"]].merge(form[form.order == r.season * 100 + r.round], on="driver_id").drop(columns=["order", "driver_id"]).to_numpy(float))
        # The leader finishing the last lap ends the race, so that snapshot is not a forecast.
        distance = int(final.laps.max())
        for name in ("X", "order", "alive", "cut", "pit_next"):
            race[name] = race[name][:distance - 1]
        race["win"] = int(np.argmin(race["final"]))
        data.append(race)
    return data
