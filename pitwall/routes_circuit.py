"""Circuit outlines and estimated car positions. The outlines need no timing data."""
from typing import Annotated

import numpy as np
from fastapi import APIRouter, HTTPException, Path

from . import circuit as c
from .checks import Round, Season
from .features import race_arrays
from .limits import remembered, shared

router = APIRouter(prefix="/api/v1/circuit", tags=["circuit"])
Name = Annotated[str, Path(pattern="^[a-z_]{3,20}$")]
SPEEDS = "Each car is placed by its gap in seconds, divided by the lap time of the first car, as if every car kept one speed all lap. Real cars are faster on straights and slower in corners. The gap comes from the car's own next time at the line, so this is a replay and not a live view. For the same reason a car that retires is shown as out from its last time at the line, up to a lap before it stopped."


def values(a, digits):
    return [[None if v != v else round(float(v), digits) for v in row] for row in a]


@shared(1)
def recorded():
    """The five minutes of recorded positions: track height, and how far off the estimate was. None without the private store."""
    from .api import DB, query
    name, key = c.GPS
    if not DB.exists():
        return None
    g = query("SELECT driver_number, date, x, y, z FROM location WHERE session_key = ? ORDER BY 1, 2", key)
    laps = query("SELECT * FROM laps WHERE session_key = ?", key)
    if g.empty or laps.empty:
        return None
    s = c.outlines()["circuits"][name]
    x, y, n, metres = np.array(s["x"]), np.array(s["y"]), len(s["x"]), s["length_m"]
    where, away = c.align(g[["x", "y"]].to_numpy(float) / c.UNITS, x, y)
    rms = float(np.sqrt((away ** 2).mean()))
    if rms > c.MAX_RMS:
        return None
    cars = sorted(laps.driver_number.unique())
    end, _, _ = race_arrays(laps, cars)
    t = (g.date - laps.date_start.min()).dt.total_seconds().to_numpy()
    moments, off, line = np.arange(t.min() + 1, t.max() - 1, 3.), [], []
    first, behind, _, _ = c.positions(end, end.shape[1] - 1)
    guess = np.array([c.progress(first, behind, m) for m in moments])
    for i, car in enumerate(cars):
        on = (g.driver_number == car).to_numpy()
        if on.any():
            real = np.unwrap(where[on], period=n) / n
            off.append((guess[:, i] - np.interp(moments, t[on], real) + .5) % 1 - .5)
            passed = end[i][(end[i] > t[on][0]) & (end[i] < t[on][-1])]
            line.append((np.interp(passed, t[on], real) + .5) % 1 - .5)
    off = np.abs(np.concatenate(off)) * metres
    off = off[np.isfinite(off)]
    z = c.profile(where, g.z.to_numpy(float) / c.UNITS, n)
    return dict(circuit=name, race="Australian Grand Prix 2025", minutes=round(float(np.ptp(t)) / 60, 1), fit_m=round(rms, 1), z=z.round(2).tolist(), range_m=round(float(z.max()), 1),
                line_m=round(float(np.median(np.concatenate(line))) * metres, 1), crossings=int(sum(map(len, line))), half_m=round(float(np.median(off))), most_m=round(float(np.percentile(off, 90))))


@router.get("")
@remembered(1)
def circuits():
    d = c.outlines()
    return dict(source=d["source"], circuits=[dict(id=k, **{f: v[f] for f in ("name", "length_m", "official_m", "direction")}) for k, v in d["circuits"].items()])


@router.get("/shape/{name}")
@remembered(32)
def shape(name: Name):
    s = c.outlines()["circuits"].get(name)  # the request picks an entry, it never forms a path
    if s is None:
        raise HTTPException(404, "There is no outline for this circuit, so none is drawn")
    r = recorded() if name == c.GPS[0] else None
    return dict(s, id=name, kind="estimated", source=c.outlines()["source"], height=r and {k: r[k] for k in ("z", "range_m", "fit_m", "line_m", "crossings", "race", "minutes")} | dict(kind="measured"))


def placed(season, rd):
    from .api import event, query, race_frames, records
    e = event(season, rd)
    key = int(e.session_key)
    laps = query("SELECT * FROM laps WHERE session_key = ?", key)
    cars = query('SELECT r.driver_number, r.code, r.driver, r.constructor, d.team_colour FROM results r LEFT JOIN drivers d ON d.session_key = ? AND d.driver_number = r.driver_number '
                 "WHERE r.season = ? AND r.\"round\" = ? AND r.status NOT IN ('Did not start', 'Withdrew') ORDER BY r.driver_number", key, season, rd)
    neutral = query('SELECT kind, "start", "end" FROM neutral WHERE session_key = ? ORDER BY "start"', key)
    end, _, out = race_arrays(laps, cars.driver_number.tolist())
    first, behind, gap, parked = c.positions(end, int(e.distance))
    for column in ("start", "end"):
        neutral[column] = (neutral[column] - laps.date_start.min()).dt.total_seconds().round(1)
    out = np.pad(out, ((0, 0), (0, 2)))
    for k in range(len(first)):  # on an out lap now. That a lap will end in the pits is not known while it is driven
        now = np.nan_to_num(np.floor(k + 1 - behind[k])).astype(int) + 1
        for i, lap in enumerate(now):
            parked[k, i] = np.isfinite(behind[k, i]) and out[i, lap]
    r = recorded()
    return dict(season=season, round=rd, race=e.race, circuit=e.circuit, timeline=race_frames(season, rd)["timeline"], laps=int(e.distance), kind="estimated", gap_kind="measured", method=SPEEDS, cars=records(cars),
                cuts=(first + 30).round(1).tolist(), neutral=records(neutral), behind=values(behind, 4), gap=values(gap, 1), pit=parked.tolist(),
                check=r and {k: r[k] for k in ("race", "minutes", "half_m", "most_m")})


@router.get("/cars/{season}/{rd}")
@remembered(128)  # about 40 kB a race
def cars(season: Season, rd: Round):
    return placed(season, rd)
