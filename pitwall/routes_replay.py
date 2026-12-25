"""What was known about each car at every lap of the replay: laps completed, visits to the pits and tyres.

The replay counts the leader's laps, a tyre record counts the car's own. A car that is a lap down starts its lap 35 when the leader is on
lap 36, and one tyre record in seven begins a lap before the stop. Read by the leader's lap, one set in ten was on show before the stop.
So everything here carries `known`, the first lap of the replay whose picture may show it.
"""
from functools import lru_cache
from typing import Annotated

import numpy as np
from fastapi import APIRouter, Path

from .config import RULE
from .features import race_arrays

router = APIRouter(prefix="/api/v1/replay", tags=["replay"])


def completed(end, cut):
    """[snapshot, car] laps finished by the cut. end[car, k] is when the car finished lap k, in seconds."""
    ok = np.isfinite(end)[None] & (end[None] <= np.asarray(cut)[:, None, None])
    return np.where(ok.any(2), end.shape[1] - 1 - np.argmax(ok[:, :, ::-1], 2), 0)


def laps_down(end, done):
    """[snapshot, car] whole laps behind the first car, counted when the car last crossed the line."""
    first = np.nanmin(np.where(np.isfinite(end), end, np.inf), 0)[1:]
    at = np.take_along_axis(end.T, done, 0)
    return np.where(done > 0, np.maximum(np.searchsorted(first, np.where(done > 0, at, 0), "right") - done, 0), 0)


def first_seen(done, car, lap, flag):
    """First lap of the replay that shows this car with `lap` laps completed. What no snapshot shows is known at the flag."""
    seen = np.nonzero(done[:, car] >= lap)[0]
    return int(seen[0]) + 1 if len(seen) else flag


def pits(done, car, out, times, flag):
    """Visits to the pits. One is counted when the out lap is complete, as the forecasts do."""
    rows = []
    for lap in np.nonzero(out[car])[0].tolist():
        lane, still = times.get(lap - 1, (None, None))
        rows.append(dict(after=lap - 1, known=first_seen(done, car, lap, flag), lane=lane, still=still))
    return rows


def tyres(done, car, out, stints, flag):
    """Sets in the order they were used. `start` is the car's own first lap on the set."""
    rows = []
    for k, s in enumerate(stints):
        start = 1 if k == 0 else int(s["lap_start"])
        if k:  # a record that begins one lap early belongs to the out lap next to it
            start = next((lap for lap in (start, start + 1, start - 1) if 0 < lap < out.shape[1] and out[car, lap]), start)
        if rows and start <= rows[-1]["start"]:
            rows.pop()  # a set recorded for no lap at all, for example when a car stops at the end of lap 1
        rows.append(dict(start=start, known=0 if start == 1 else first_seen(done, car, start, flag), compound=s["compound"], age=int(s["tyre_age_at_start"]) if s["tyre_age_at_start"] == s["tyre_age_at_start"] else 0))
    return rows


def facts(end, out, cut, times, sets, flag):
    """times[car] = {lap that ended in the pits: (seconds in the lane, seconds standing)}, sets[car] = tyre records in order."""
    done, cars = completed(end, cut), range(len(end))
    return dict(done=done.tolist(), down=laps_down(end, done).tolist(), pits=[pits(done, i, out, times[i], flag) for i in cars], tyres=[tyres(done, i, out, sets[i], flag) for i in cars])


@lru_cache(maxsize=64)
def known(season, rd):
    from .api import event, query, race_frames
    e, d = event(season, rd), race_frames(season, rd)
    key = int(e.session_key)
    end, _, out = race_arrays(query("SELECT * FROM laps WHERE session_key = ?", key), d["numbers"], either=RULE == "v7")
    clean = lambda v: None if v is None or v != v else round(float(v), 1)
    times, sets = {n: {} for n in d["numbers"]}, {n: [] for n in d["numbers"]}
    for r in query("SELECT * FROM pit WHERE session_key = ? AND lap_number IS NOT NULL", key).to_dict("records"):  # older records have one duration only, the time in the lane
        times.setdefault(r["driver_number"], {})[int(r["lap_number"])] = clean(r.get("lane_duration", r.get("pit_duration"))), clean(r.get("stop_duration"))
    for r in query("SELECT driver_number, lap_start, compound, tyre_age_at_start FROM stints WHERE session_key = ? AND lap_start IS NOT NULL ORDER BY driver_number, stint_number", key).to_dict("records"):
        sets.setdefault(r["driver_number"], []).append(r)
    return dict(season=season, round=rd, kind="measured", codes=d["codes"], **facts(end, out, d["cut"], [times[n] for n in d["numbers"]], [sets[n] for n in d["numbers"]], int(e.distance)))


@router.get("/{season}/{rd}")
def replay(season: Annotated[int, Path(ge=2023, le=2026)], rd: Annotated[int, Path(ge=1, le=40)]):
    return known(season, rd)
