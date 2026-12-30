"""What was known about each car at every lap of the replay: laps completed, visits to the pits and tyres.

The replay counts the leader's laps, a tyre record counts the car's own. A car that is a lap down starts its lap 35 when the leader is on
lap 36, and one tyre record in seven begins a lap before the stop. Read by the leader's lap, one set in ten was on show before the stop.
So everything here carries `known`, the first lap of the replay whose picture may show it.
"""
from functools import lru_cache

import numpy as np
from fastapi import APIRouter

from .checks import Round, Season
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


def on_car(season, rd, lap, car):
    """The set on a car at a lap of the replay, by the car's own laps. None without a record. `laps_on` counts this race only, `age` also what the set had done before."""
    k = known(season, rd)
    sets, done = [t for t in k["tyres"][car] if t["known"] <= lap], k["done"][lap - 1][car]
    if not sets:
        return None
    now = sets[-1]
    on = max(done - now["start"] + 1, 0)
    return dict(compound=now["compound"], age=on + now["age"], laps_on=on, used=[str(t["compound"]) for t in sets], sets=len(sets), done=done)


def pace_so_far(season, rd, lap, car):
    """Median of the laps the car has finished, without lap 1 and out laps. Not a number when there is none."""
    from .api import event, query, race_frames
    done = known(season, rd)["done"][lap - 1][car]
    return float(query("SELECT median(lap_duration) p FROM laps WHERE session_key = ? AND driver_number = ? AND lap_number BETWEEN 2 AND ? AND NOT coalesce(is_pit_out_lap, false)",
                       int(event(season, rd).session_key), race_frames(season, rd)["numbers"][car], done).p[0])


def field_pace(season, rd, lap):
    """Median of all laps finished so far, without lap 1 as soon as there is another. Turns shares of a lap time into seconds."""
    from .api import event, query, race_frames
    d = race_frames(season, rd)
    done = dict(zip(d["numbers"], known(season, rd)["done"][lap - 1]))
    laps = query("SELECT driver_number, lap_number, lap_duration FROM laps WHERE session_key = ? AND lap_duration IS NOT NULL", int(event(season, rd).session_key))
    laps = laps[laps.lap_number <= laps.driver_number.map(done).fillna(0)]
    later = laps[laps.lap_number > 1]
    pace = float((later if len(later) else laps).lap_duration.median())
    return pace if pace == pace else float(d["cut"][0]) - 30  # no time recorded yet: the first lap of the leader


def wet_cars(season, rd, lap):
    """Cars running on wet-weather tyres at this lap, as far as the archive knows."""
    from .api import race_frames
    on = [on_car(season, rd, lap, int(i)) for i in np.flatnonzero(race_frames(season, rd)["alive"][lap - 1])]
    return sum(t is not None and t["compound"] in ("INTERMEDIATE", "WET") for t in on)


@router.get("/{season}/{rd}")
def replay(season: Season, rd: Round):
    return known(season, rd)
