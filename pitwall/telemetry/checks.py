"""Deep checks of every Grand Prix in the store. Timing is compared with the official result, and the feeds with each other.

A finding is a `problem` when something is wrong and nobody has looked at it yet. The ones that were looked at stand in KNOWN with their reason
and stay visible as `known`. A `note` is a peculiarity of the feed that is counted but breaks nothing.
"""
import numpy as np
import pandas as pd

from .plan import epoch, spans

STAMP = 1.      # seconds a lap may start before or after the end of the lap before. The middle error is 0.05 s
SECTORS = .01   # seconds between the sum of the sectors and the lap
CLOCK = 1.2     # seconds between the official winning time and the timing of the laps
PENALTY = 1.    # seconds an official gap may differ from the measured one after taking off whole penalties of 5 seconds
LAP_ONE = 2.    # seconds between lights out and the stamp of lap 1
WRONG_START = "The feed stamps lap 1 with the restart after a red flag, so this start time is too late"
KNOWN = {
    ("laps complete", 2023, 14): "The feed lacks the last lap of seven finishers. Jolpica has it, the collector asks for it",
    ("laps complete", 2026, 22): "The feed lacks lap 22 of eight cars. Jolpica has it, the collector asks for it",
    ("start times in order", 2023, 19): WRONG_START + ". Only this car, which stopped on lap 1",
    ("start times in order", 2023, 20): WRONG_START + ". Only these two cars, which spent the stoppage one lap behind the others",
    ("start times in order", 2024, 4): WRONG_START + ", for every car",
    ("lap 1 starts at lights out", 2024, 4): WRONG_START + ". The first stamp that is left is that of lap 2",
    ("lap 1 starts at lights out", 2024, 8): WRONG_START + ". OpenF1 has no time for lap 1 at all, Jolpica has it",
    ("winning time", 2025, 6): "OpenF1 has a wrong time for lap 1, between 5.2 s too long and 21.6 s too short. The laps of Jolpica add up to the official time exactly",
    ("sectors add up", 2024, 22): "Some laps between 38 and 50 have a sector that is half a second short",
    ("order at the flag", 2026, 9): "Sainz is classified with 51 laps although the feed timed 52, so his official time belongs to another lap",
}
CHECKS = {
    "right race": "The session is a race on the day of the official result, and a circuit has the same key in every season",
    "laps complete": "Every car has each lap that the classification counts",
    "no lap twice": "No car has the same lap twice",
    "no lap after the flag": "No lap is longer than the race, and only a car that stopped has one lap more than it is credited with",
    "start times in order": "Every lap of a car starts after the lap before",
    "lap 1 starts at lights out": f"The first stamp lies within {LAP_ONE:.0f} s of the winner's finish minus the official race time",
    "start times fit the lap times": f"A lap starts within {STAMP:.0f} s of the end of the lap before",
    "sectors add up": f"The three sectors add up to the lap time within {SECTORS} s",
    "winning time": f"The laps of the winner add up to the official race time within {CLOCK} s",
    "order at the flag": f"The cars crossed the line in the official order, after adding penalties of 5, 10, ... 60 s. Gaps agree within {PENALTY:.0f} s",
    "retirements": "Nobody who retired has laps after the stop, and nobody who finished stops early",
    "tyres cover the race": "The stints of a car follow each other without a gap from lap 1 to its last lap",
    "tyre changes at the stop": "A new stint starts on the lap that leaves the pits",
    "stops have a record": "Every lap that leaves the pits has a pit stop record on the lap before",
    "values present": "Lap times and sector times that the feed left out",
    "telemetry on the line": "The speed of a whole recorded lap adds up to the length of the circuit within 3%",
}


def tables(q):
    return {t: q(f'SELECT * FROM "{t}"') for t in ("sessions", "races", "results", "laps", "stints", "pit", "neutral")}


def listed(items, most=8):
    items = list(items)
    return ", ".join(map(str, items[:most])) + (f" and {len(items) - most} more" if len(items) > most else "")


class Report:
    """Findings of one race, and how many things were compared, so that silence is not mistaken for a check that never ran."""

    def __init__(self, race):
        self.race, self.found, self.compared = race, [], {}

    def add(self, check, level, count, detail):
        if level == "problem" and (check, *self.race[:2]) in KNOWN:
            level, detail = "known", f"{detail}. {KNOWN[(check, *self.race[:2])]}"
        self.found.append(dict(season=self.race[0], round=self.race[1], race=self.race[2], check=check, level=level, count=int(count), detail=detail))


def flag(laps, results, number):
    """The last timed lap of a car within its official count, as (lap, end in seconds since 1970)."""
    g = laps[(laps.driver_number == number) & (laps.lap_number <= results.laps.get(number, 0)) & laps.end.notna()]
    return (int(g.lap_number.iloc[-1]), float(g.end.iloc[-1])) if len(g) else (0, np.nan)


def race(row, t, span):
    """All checks of one Grand Prix."""
    r = Report((int(row.season), int(row.round), row.race))
    k = int(row.session_key)
    m = t["laps"][t["laps"].session_key == k].sort_values(["driver_number", "lap_number"]).copy()
    e = t["results"][(t["results"].season == row.season) & (t["results"]["round"] == row.round)].set_index("driver_number")
    code, distance = e.code, int(e.laps.max())
    m["start"] = epoch(m.date_start)
    m["end"] = m.start + m.lap_duration
    r.compared["laps stored"] = len(m)

    s = t["sessions"][t["sessions"].session_key == k]
    keys = t["circuit_keys"]
    if len(s) != 1 or s.session_name.iloc[0] != "Race" or abs((pd.Timestamp(s.date_start.iloc[0]).tz_localize(None).normalize() - pd.Timestamp(row.date)).days) > 1 or len(keys[keys.circuit == row.circuit].circuit_key.unique()) != 1 or len(keys[keys.circuit_key == s.circuit_key.iloc[0]].circuit.unique()) != 1:
        r.add("right race", "problem", 1, "the session does not fit the official race")

    have = m.groupby("driver_number").lap_number.agg(lambda v: set(v))
    lack = {c: sorted(set(range(1, int(n) + 1)) - have.get(d, set())) for d, c, n in zip(e.index, code, e.laps)}
    lack = {c: v for c, v in lack.items() if v}
    if lack:
        r.add("laps complete", "problem", sum(map(len, lack.values())), listed(f"{c} lap {listed(v)}" for c, v in lack.items()))
    twice = m.duplicated(["driver_number", "lap_number"]).sum()
    if twice:
        r.add("no lap twice", "problem", twice, f"{twice} laps")
    if (m.lap_number > distance).any():
        r.add("no lap after the flag", "problem", (m.lap_number > distance).sum(), f"laps beyond {distance}")
    extra = {d: max(v) - int(e.laps.get(d, 0)) for d, v in have.items() if max(v) > e.laps.get(d, 0) and e.status.get(d) != "Disqualified"}
    odd = {d: n for d, n in extra.items() if n > 1}
    if odd:
        r.add("no lap after the flag", "problem", len(odd), listed(f"{code[d]} {n} laps more than counted" for d, n in odd.items()))
    ran = [d for d in extra if d not in odd and e.classified[d] and e.status[d] == "Lapped"]
    if ran:
        r.add("no lap after the flag", "note", len(ran), f"classified cars with one lap more than they are credited with: {listed(code[d] for d in ran)}")

    pair = m.driver_number.eq(m.driver_number.shift(-1)) & (m.lap_number.shift(-1) == m.lap_number + 1)
    step = (m.start.shift(-1) - m.start)[pair]
    r.compared["steps"] = len(step)
    if (step <= 0).any():
        r.add("start times in order", "problem", (step <= 0).sum(), listed(f"{code[d]} lap {n + 1}" for d, n in m.loc[step[step <= 0].index, ["driver_number", "lap_number"]].to_numpy()) + " starts before the lap before it")
    error = (step - m.lap_duration[step.index]).dropna()
    late = span["stamp"] - span["lights"]
    if abs(late) > LAP_ONE:
        r.add("lap 1 starts at lights out", "problem", 1, f"lights out was at {pd.Timestamp(span['lights'], unit='s'):%H:%M:%S} UTC, the first stamp is {late:.1f} s later")
    wide = error[(error.abs() > STAMP) & (step[error.index] > 0)]
    if len(wide):
        worst = m.loc[wide.abs().idxmax()]
        r.add("start times fit the lap times", "note", len(wide), f"{len(wide)} of {len(error)} laps, at most {wide.abs().max():.1f} s ({code[worst.driver_number]} lap {int(worst.lap_number)}). One wrong stamp counts twice")

    full = m[["duration_sector_1", "duration_sector_2", "duration_sector_3", "lap_duration"]].dropna()
    off = (full.iloc[:, :3].sum(axis=1) - full.lap_duration).abs() > SECTORS
    r.compared["sector sums"] = len(full)
    if off.any():
        r.add("sectors add up", "problem", off.sum(), f"{off.sum()} of {len(full)} laps, at most {(full.iloc[:, :3].sum(axis=1) - full.lap_duration).abs().max():.2f} s")
    gone = m.lap_duration.isna()
    unfinished = m.lap_number > m.driver_number.map(e.laps).fillna(0)
    parts = m[["duration_sector_1", "duration_sector_2", "duration_sector_3"]].isna().any(axis=1) & ~gone & (m.lap_number > 1) & (m.source == "openf1")
    if (gone & ~unfinished).any() or parts.any():
        r.add("values present", "note", (gone & ~unfinished).sum() + parts.sum(), "; ".join([f"no lap time for {(gone & ~unfinished).sum()} counted laps"] * bool((gone & ~unfinished).any()) + [f"no sector time for {parts.sum()} laps after lap 1"] * bool(parts.any())))
    if (m.source == "jolpica").any():
        r.add("values present", "note", (m.source == "jolpica").sum(), f"{(m.source == 'jolpica').sum()} laps come from Jolpica. Their lap times are recorded, their start times are worked out from the race start and the lap times")

    # ------------------------------------------------ the flag
    won = e.sort_values("position").index[0]
    ends = {d: flag(m, e, d) for d in e.index}
    total = m[(m.driver_number == won) & (m.lap_number <= distance)].lap_duration
    if total.notna().all() and np.isfinite(e.race_time_ms[won]):
        wrong = total.sum() - e.race_time_ms[won] / 1000
        r.compared["winning time error"] = round(float(wrong), 3)
        if abs(wrong) > CLOCK:
            r.add("winning time", "problem", 1, f"{wrong:+.1f} s against the official time")
    timed = [d for d in e.index if e.classified[d] and e.status[d] != "Disqualified" and np.isfinite(e.race_time_ms[d]) and ends[d][0] == e.laps[d] and np.isfinite(ends[d][1])]
    add = pd.Series({d: (e.race_time_ms[d] - e.race_time_ms[won]) / 1000 - (ends[d][1] - ends[won][1]) for d in timed}, dtype=float)
    whole = (5 * (add / 5).round()).where(lambda v: v.between(0, 60), 0.)
    r.compared["gaps at the flag"], r.compared["penalties"] = len(add), {code[d]: int(v) for d, v in whole[whole > 0].items()}
    bad = add[(add - whole).abs() > PENALTY]
    if len(bad):
        r.add("order at the flag", "problem", len(bad), listed(f"{code[d]} is {v:.1f} s off" for d, v in bad.items()))
    fine = [d for d in timed if d not in bad.index]
    final = sorted(fine, key=lambda d: (-e.laps[d], ends[d][1] + whole[d]))
    official = sorted(fine, key=lambda d: e.position[d])
    swapped = [code[a] for a, b in zip(final, official) if a != b and abs(ends[a][1] + whole[a] - ends[b][1] - whole[b]) > PENALTY]
    if swapped:
        r.add("order at the flag", "problem", len(swapped), f"the order cannot be explained by penalties: {listed(swapped)}")
    out = e[(e.status == "Disqualified")]
    if len(out):
        r.add("order at the flag", "note", len(out), f"disqualified after the race: {listed(out.code)}")

    stopped = [d for d in e.index if not e.classified[d] and e.status[d] not in ("Disqualified", "Did not start", "Withdrew")]
    r.compared["retired"] = {code[d]: int(e.laps[d]) for d in stopped}
    early = [code[d] for d in e.index if e.classified[d] and e.status[d] in ("Finished", "Lapped") and e.laps[d] < .85 * distance]
    if early:
        r.add("retirements", "problem", len(early), f"finished with too few laps: {listed(early)}")

    # ------------------------------------------------ tyres and stops
    n = t["stints"][t["stints"].session_key == k].sort_values(["driver_number", "stint_number"])
    outs = m[m.is_pit_out_lap.fillna(False).astype(bool) & (m.lap_number > 1)]
    if len(n):
        broken, empty = [], int((n.lap_end < n.lap_start).sum())
        for d, g in n.groupby("driver_number"):
            a, b = g.lap_start.to_numpy(), g.lap_end.to_numpy()
            if a[0] != 1 or (a[1:] != b[:-1] + 1).any() or b[-1] < e.laps.get(d, 0) or (g.tyre_age_at_start < 0).any():
                broken.append(code.get(d, d))
        without = [code[d] for d in e.index if e.laps[d] > 0 and d not in set(n.driver_number)]
        r.compared["stints"] = len(n)
        if broken or without:
            r.add("tyres cover the race", "problem", len(broken) + len(without), f"{listed(broken + without)}")
        if empty or (n.compound == "UNKNOWN").any():
            r.add("tyres cover the race", "note", empty + (n.compound == "UNKNOWN").sum(), "; ".join([f"{empty} stints of no lap, such as a change on the grid"] * bool(empty) + [f"{(n.compound == 'UNKNOWN').sum()} stints of an unknown compound"] * bool((n.compound == "UNKNOWN").any())))
        real = n[n.lap_end >= n.lap_start]
        late = real[real.groupby("driver_number").cumcount() > 0]
        leaves = outs.groupby("driver_number").lap_number.agg(set)
        shift = [0 if a in leaves.get(d, set()) else 1 if a + 1 in leaves.get(d, set()) else 9 for d, a in zip(late.driver_number, late.lap_start)]
        lead = {d: (sorted(g.lap_start), sorted(leaves.get(d, set()))) for d, g in late.groupby("driver_number")}
        early = sum(len(a) == len(b) and all(y - x == 1 for x, y in zip(a, b)) for a, b in lead.values() if a)
        r.compared["tyre changes"] = len(late)
        if early > len(lead) / 2:
            r.add("tyre changes at the stop", "note", early, f"the whole tyre feed of this race is one lap early: a new stint starts on the lap that enters the pits, for {early} of {len(lead)} cars. The recorded age is one lap too high after every stop. The pages correct it")
        elif shift.count(1) + shift.count(9):
            r.add("tyre changes at the stop", "note", shift.count(1) + shift.count(9), f"{shift.count(1) + shift.count(9)} of {len(shift)} tyre changes are not on the lap that leaves the pits")
    p = t["pit"][t["pit"].session_key == k]
    if len(p):
        pairs, at = set(zip(p.driver_number, p.lap_number)), epoch(p.date)
        off = outs[[(d, x - 1) not in pairs for d, x in zip(outs.driver_number, outs.lap_number)]]
        near = [bool(((p.driver_number == d).to_numpy() & (np.abs(at - x) < 90)).any()) for d, x in zip(off.driver_number, off.start)]
        r.compared["stops"] = len(outs)
        if len(off):
            r.add("stops have a record", "note", len(off), f"{len(off)} of {len(outs)} stops: {sum(near)} have a record with a wrong lap number, {len(near) - sum(near)} have none")
        before, red = int((at < span["lights"] - 60).sum()), int((p.lane_duration > 600).sum())
        if before:
            r.add("stops have a record", "note", before, f"{before} records were made before the start")
        if red:
            r.add("stops have a record", "note", red, f"{red} records last over ten minutes: the cars were parked in the pit lane under a red flag")
    red = t["neutral"][(t["neutral"].session_key == k) & (t["neutral"].kind == "RED")]
    r.compared["red flags"] = [f"{a:%H:%M:%S} to {b:%H:%M:%S}" if pd.notna(b) else f"{a:%H:%M:%S}" for a, b in zip(red.start, red["end"])]
    return r


def telemetry_length(q, outlines):
    """Speed added up over whole recorded laps, against the length of the circuit. A lap with a wrong start stamp fails here."""
    laps = q("""SELECT l.session_key, l.driver_number, l.lap_number, l.date_start, l.lap_duration, r.season, r."round", r.race, r.circuit FROM laps l JOIN races r USING (session_key)
                WHERE l.lap_number > 1 AND l.lap_duration IS NOT NULL AND NOT coalesce(l.is_pit_out_lap, false) AND l.session_key IN (SELECT DISTINCT session_key FROM car_data)""")
    out = []
    for (key, d), g in laps.groupby(["session_key", "driver_number"]):
        c = q("SELECT date, speed FROM car_data WHERE session_key = ? AND driver_number = ? AND speed IS NOT NULL ORDER BY date", int(key), int(d))
        if len(c) < 2:
            continue
        t, v = epoch(c.date), c.speed.to_numpy(float) / 3.6
        way, hole = np.r_[0, np.cumsum(np.diff(t) * (v[1:] + v[:-1]) / 2)], np.r_[0, np.cumsum(np.diff(t) > 2)]
        for x in g.itertuples():
            a = epoch(pd.Series([x.date_start]))[0]
            b = a + x.lap_duration
            if a < t[0] or b > t[-1] or hole[np.searchsorted(t, a) - 1] != hole[min(np.searchsorted(t, b), len(t) - 1)]:
                continue
            official = next((n for y, n in reversed(outlines[x.circuit]["official_m"]) if y <= x.season), None)
            if official:
                out.append(dict(season=int(x.season), round=int(x.round), race=x.race, driver_number=int(d), lap=int(x.lap_number), error=float((np.interp(b, t, way) - np.interp(a, t, way)) / official - 1)))
    return pd.DataFrame(out, columns=["season", "round", "race", "driver_number", "lap", "error"])


def every_race(q):
    """Reports of all races, oldest first."""
    from ..circuit import outlines
    t = tables(q)
    calendar = t["races"].dropna(subset=["session_key"]).sort_values(["season", "round"])
    t["circuit_keys"] = calendar.astype({"session_key": "int64"}).merge(t["sessions"][["session_key", "circuit_key"]], on="session_key")
    where = spans(t["laps"], t["results"], calendar)
    out = {(int(r.season), int(r.round)): race(r, t, where[int(r.season), int(r.round)]) for r in calendar.itertuples()}
    for key, g in telemetry_length(q, outlines()["circuits"]).groupby(["season", "round"]):
        far = g[g.error.abs() > .03]
        out[key].compared["telemetry laps"] = len(g)
        out[key].compared["telemetry length error"] = [round(float(v), 4) for v in np.percentile(g.error, [0, 50, 100])]
        if len(far):
            out[key].add("telemetry on the line", "problem" if len(far) > .05 * len(g) else "note", len(far), f"{len(far)} of {len(g)} whole laps are more than 3% too long or too short")
    return out


def restart_2024(q):
    """Monaco 2024: red flag on lap 1. Which times are measured, which are worked out, and how well two ways of working them out agree."""
    laps = q("SELECT l.*, x.code FROM laps l JOIN races r USING (session_key) JOIN results x ON x.season = r.season AND x.\"round\" = r.\"round\" AND x.driver_number = l.driver_number WHERE r.season = 2024 AND r.\"round\" = 8 AND l.lap_number <= 3 ORDER BY l.lap_number, l.date_start")
    won = q("SELECT x.driver_number, x.race_time_ms, x.laps, r.session_key FROM results x JOIN races r ON x.season = r.season AND x.\"round\" = r.\"round\" WHERE x.season = 2024 AND x.\"round\" = 8 AND x.position = 1").iloc[0]
    rest = q("SELECT sum(lap_duration) s, count(lap_duration) n FROM laps WHERE session_key = ? AND driver_number = ? AND lap_number > 1", int(won.session_key), int(won.driver_number)).iloc[0]
    one, two = (laps[laps.lap_number == k].set_index("code") for k in (1, 2))
    lights = two.date_start.min() - pd.Timedelta(seconds=float(won.race_time_ms / 1000 - rest.s))
    return dict(cars=len(one), restarted=len(two), out_on_lap_1=sorted(set(one.index) - set(two.index)), stamp_of_lap_1=str(one.date_start.min()), same_stamp=bool(one.date_start.nunique() == 1), lap_1_times_in_openf1=int(one.lap_duration.notna().sum()),
                lights_out=str(lights.round("ms")), stamp_too_late_s=round((one.date_start.min() - lights).total_seconds(), 1), lap_1_of_the_leader_s=round(float(won.race_time_ms / 1000 - rest.s), 3), laps_added_up=int(rest.n),
                false_lap_1_s=[round(float(v), 1) for v in ((two.date_start - one.date_start.min()).dt.total_seconds().min(), (two.date_start - one.date_start.min()).dt.total_seconds().max())],
                second_lap_starts=[str(two.date_start.min()), str(two.date_start.max())])
