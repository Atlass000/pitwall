"""What the archive holds, and car telemetry lap by lap. A hole in the data stays a hole: it is listed, and no channel is drawn across it."""
import json
from functools import lru_cache, wraps

import duckdb
import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Path, Query

from . import circuit
from .checks import Code, Round, Season
from .config import REPORTS, STORE
from .telemetry import coverage as c

router = APIRouter(prefix="/api/v1", tags=["data"])
GET = "DOWNLOAD_TELEMETRY.cmd fetches it"
NOTE = "Roughly 4 samples per second. Distance is integrated from speed. Track position is interpolated from GPS samples."


def fresh(f):
    """Remember answers only as long as the database file stays the same, so that a download shows up without a restart."""
    @lru_cache(maxsize=64)
    def kept(_, *args):
        return f(*args)

    @wraps(f)
    def call(*args):
        from .api import DB
        return kept(DB.stat().st_mtime_ns if DB.exists() else 0, *args)
    return call


def kind():
    """Synthetic stores are marked by a file, see etl.py and scripts/make_synthetic.py."""
    return "simulated" if (STORE / "SYNTHETIC.txt").exists() else "measured"


def exceptions():
    """What scripts/verify_data.py found in the real races. A synthetic store has none of them."""
    file = REPORTS / "coverage_v7.json"
    if kind() == "simulated":
        return []
    return json.loads(file.read_text(encoding="utf8")).get("exceptions", []) if file.exists() else []


@fresh
def sessions():
    from .api import query
    try:
        return c.matrix(query)
    except duckdb.CatalogException as e:
        raise HTTPException(503, "This race data was made by an older version and has no list of sessions. Run python -m pitwall.etl.") from e


@fresh
def lap_table():
    from .api import query
    return c.telemetry(query)


@router.get("/coverage")
def coverage():
    """Every session of the calendar against every endpoint, counted by state."""
    from .api import query
    rows = sessions()
    stored = query("SELECT source, count(*) answers, sum(bytes) bytes, max(retrieved_utc) newest FROM manifest GROUP BY 1 ORDER BY 1")
    races = [dict(season=r["season"], round=r["round"], race=r["meeting"], endpoints={e: dict(state=s["state"], note=s["note"]) for e, s in r["endpoints"].items()}) for r in rows if r["kind"] == "race"]
    return dict(kind=kind(), states=c.STATES, endpoints=list(c.ENDPOINTS), seasons=c.summary(rows), races=races, stored=json.loads(stored.to_json(orient="records")),
                note="Counted from the stored answers of the providers. Files derived from them are not counted again. A race counts as complete only when its content was checked against the official result.")


@router.get("/coverage/{season}/{rd}")
def weekend(season: Season, rd: Round):
    """One race weekend: the state of every session, and what is there for every car of the race."""
    return one_weekend(season, rd) | dict(exceptions=[x for x in exceptions() if (x["season"], x["round"]) == (season, rd)])


@fresh
def one_weekend(season, rd):
    from .api import event, query
    e = event(season, rd)
    key = int(e.session_key)
    mine = [r for r in sessions() if (r["season"], r["round"]) == (season, rd)]
    cars = query('SELECT code, driver, driver_number, laps FROM results WHERE season = ? AND "round" = ? ORDER BY driver_number', season, rd)
    counts = query("""SELECT driver_number, count(*) FILTER (lap_duration IS NOT NULL) timed, count(*) FILTER (source = 'jolpica') filled, count(*) FILTER (is_pit_out_lap AND lap_number > 1) stops FROM laps WHERE session_key = ? GROUP BY 1""", key)
    cars = cars.merge(counts, on="driver_number", how="left").fillna(dict(timed=0, filled=0, stops=0))
    for name, table in (("stints", "stints"), ("pit_records", "pit"), ("live_gaps", "intervals")):
        cars = cars.merge(query(f'SELECT driver_number, count(*) {name} FROM "{table}" WHERE session_key = ? GROUP BY 1', key), on="driver_number", how="left")
    t = one_race(season, rd)
    seen = {d["driver_number"]: d for d in t["drivers"]}
    body = json.loads(cars.fillna(dict(stints=0, pit_records=0, live_gaps=0)).to_json(orient="records"))
    for row in body:
        d = seen.get(row["driver_number"])
        row["telemetry"] = None if d is None else {k: d[k] for k in ("complete", "partial", "empty", "time_share", "channels", "stopped_on_lap", "outside")}
    return dict(season=season, round=rd, race=e.race, kind=kind(), sessions=mine, cars=body, telemetry={k: t[k] for k in ("state", "note")})


@router.get("/telemetry")
def telemetry_list(season: Season | None = None, rd: Round | None = None, fastest: int = Query(10, ge=1, le=200)):
    """Laps without a hole, for every car its `fastest` ones. A full race alone has 1,500 laps, so the list has to end somewhere."""
    from .api import query, records
    laps, _ = lap_table()
    if not len(laps):
        return []
    laps = laps[laps.finished & (laps.car_data_hole == 0) & (laps.location_hole == 0)]
    names = query('SELECT r.session_key, r.season, r."round", r.race, x.driver_number, x.code FROM races r JOIN results x ON x.season = r.season AND x."round" = r."round" WHERE r.session_key IS NOT NULL')
    out = laps.merge(names.astype({"session_key": "int64"}), on=["session_key", "driver_number"]).rename(columns=dict(seconds="lap_duration"))
    out = out[(season is None or out.season == season) & (rd is None or out["round"] == rd)] if season or rd else out
    out = out.sort_values(["season", "round", "code", "lap_duration"]).groupby(["season", "round", "code"]).head(fastest)
    return records(out[["season", "round", "race", "code", "lap_number", "lap_duration"]].sort_values(["season", "round", "code", "lap_number"]))


@router.get("/telemetry/{season}/{rd}")
def telemetry_race(season: Season, rd: Round):
    """How much of every lap of every car was sampled. The lists of a car run in step: lap, time, share and longest hole."""
    return one_race(season, rd)


@fresh
def one_race(season, rd):
    from .api import event, query
    e = event(season, rd)
    laps, cars = lap_table()
    mine = laps[laps.session_key == e.session_key] if len(laps) else laps
    body = dict(season=season, round=rd, race=e.race, kind=kind(), hole_s=c.GAP, feeds=c.FEEDS, drivers=[])
    if not len(mine) or not (mine.car_data_samples.sum() + mine.location_samples.sum()):
        return body | dict(state="missing", note=f"There is no car telemetry of this race in the archive. {GET}.")
    codes = query('SELECT driver_number, code, status FROM results WHERE season = ? AND "round" = ?', season, rd).set_index("driver_number")
    digits = lambda s, n: [None if v != v else round(float(v), n) for v in s]
    for number, g in mine.sort_values("lap_number").groupby("driver_number"):
        whole = (g.car_data_hole == 0) & (g.location_hole == 0) & g.seconds.notna()
        none = (g.car_data_samples == 0) & (g.location_samples == 0)
        own, total = cars[(cars.session_key == e.session_key) & (cars.driver_number == number)], g.seconds.sum()
        row = own[own.endpoint == "car_data"].iloc[0] if (own.endpoint == "car_data").any() else None
        body["drivers"].append(dict(
            code=codes.code.get(number), driver_number=int(number), complete=int((whole & ~none).sum()), partial=int((~whole & ~none).sum()), empty=int(none.sum()),
            time_share=round(float((g.seconds * g.car_data_share).sum() / total), 4) if total else 0.,
            channels={ch: round(float((g.seconds * g[ch]).sum() / total), 4) if total else 0. for f in c.FEEDS.values() for ch in f},
            outside=None if row is None else dict(before=int(row.before), after=int(row.after)),
            stopped_on_lap=None if g.finished.iloc[-1] else int(g.lap_number.iloc[-1]),  # samples after that are listed as `after` and never counted as coverage
            lap=g.lap_number.tolist(), time=digits(g.seconds, 3), finished=g.finished.tolist(), car=digits(g.car_data_share, 4), location=digits(g.location_share, 4), hole=digits(np.maximum(g.car_data_hole, g.location_hole), 1)))
    done, count = sum(d["complete"] for d in body["drivers"]), int(mine.seconds.notna().sum())
    return body | dict(state="complete" if done == count else "partial", note=f"{done} of {count} laps have both feeds without a hole. A hole is more than {c.GAP:.0f} seconds without a sample.")


def between(t, at, v):
    """Values of a stream at other times, but only where two samples stand close enough together. Elsewhere there is no value."""
    if len(at) < 2:
        return np.full(len(t), np.nan)
    i = np.clip(np.searchsorted(at, t), 1, len(at) - 1)
    ok = (at[i] - at[i - 1] <= c.GAP) & (t >= at[0] - c.GAP) & (t <= at[-1] + c.GAP)
    return np.where(ok, np.interp(t, at, v), np.nan)


@router.get("/telemetry/{season}/{rd}/{code}/{lap}")
def lap_trace(season: Season, rd: Round, code: Code, lap: int = Path(ge=1, le=1000)):
    """One lap of one car. In a hole every channel is null, and `gaps` says from where to where."""
    return one_lap(season, rd, code, lap)


@fresh
def one_lap(season, rd, code, lap):
    from .api import event, query
    e = event(season, rd)
    key = int(e.session_key)
    who = query('SELECT driver_number FROM results WHERE season = ? AND "round" = ? AND code = ?', season, rd, code)
    if who.empty:
        raise HTTPException(404, f"{code} did not take part in this race")
    number = int(who.driver_number[0])
    row = query("SELECT date_start, lap_duration FROM laps WHERE session_key = ? AND driver_number = ? AND lap_number = ?", key, number, lap)
    if row.empty:
        raise HTTPException(404, f"{code} has no lap {lap} in this race")
    laps, _ = lap_table()
    seen = laps[(laps.session_key == key) & (laps.driver_number == number)] if len(laps) else laps
    here = seen[seen.lap_number == lap] if len(seen) else seen
    if not len(laps) or not (laps.session_key == key).any():
        raise HTTPException(404, f"There is no car telemetry of this race in the archive. {GET}.")
    if here.empty or not here.car_data_samples.iloc[0]:
        some = seen[seen.car_data_samples > 0].lap_number if len(seen) else []
        raise HTTPException(404, f"No sample of this lap is in the archive. {code} has data from lap {some.min()} to lap {some.max()}." if len(some) else f"The archive has no telemetry of {code} in this race.")
    start, length, finished = row.date_start[0], float(here.seconds.iloc[0]), bool(here.finished.iloc[0])
    until = start + pd.Timedelta(seconds=length)
    car = query("SELECT date, speed, throttle, brake, n_gear gear, rpm, drs FROM car_data WHERE session_key = ? AND driver_number = ? AND date BETWEEN ? AND ? ORDER BY date", key, number, start, until)
    place = query("SELECT date, x, y FROM location WHERE session_key = ? AND driver_number = ? AND x IS NOT NULL AND date BETWEEN ? AND ? ORDER BY date", key, number, start - pd.Timedelta(seconds=2), until + pd.Timedelta(seconds=2))
    s, v = (car.date - start).dt.total_seconds().to_numpy(), car.speed.ffill().bfill().fillna(0).to_numpy(float) / 3.6
    official = next((m for y, m in reversed(circuit.outlines()["circuits"].get(e.circuit, {}).get("official_m", [])) if y <= season), None)
    # Start at the line, not at the first sample, which arrives up to 0.3 s later. The last sample is carried on to the line in the same way.
    edges = np.r_[0, s, length]
    step = np.diff(edges)
    pieces = step * np.r_[v[0], (v[1:] + v[:-1]) / 2, v[-1]]
    wide = step > c.GAP
    if wide.any() and official and finished:  # what the holes hide is what is missing to a whole lap, shared out by time and by the speed on both sides
        weight = np.maximum(pieces[wide], step[wide])
        pieces[wide] = max(official - pieces[~wide].sum(), 0) * weight / weight.sum()
    at = np.r_[0, np.cumsum(pieces)]
    metres, whole = at[1:-1], float(at[-1])
    gaps = [dict(from_s=round(float(edges[i]), 2), to_s=round(float(edges[i + 1]), 2), from_m=round(float(at[i]), 1), to_m=round(float(at[i + 1]), 1)) for i in np.nonzero(wide)[0]]
    # One empty point in the middle of every hole, so that a chart lifts its pen there.
    t = np.r_[s, [(g["from_s"] + g["to_s"]) / 2 for g in gaps]]
    d = np.r_[metres, [(g["from_m"] + g["to_m"]) / 2 for g in gaps]]
    order = np.argsort(t, kind="stable")
    lift = lambda a, n: [None if q != q else round(float(q), n) if n else int(q) for q in np.r_[a, np.full(len(gaps), np.nan)][order]]
    gs = (place.date - start).dt.total_seconds().to_numpy()
    where = {k: np.r_[between(s, gs, place[k].to_numpy(float) / 10), np.full(len(gaps), np.nan)][order] for k in ("x", "y")}
    note, lost = NOTE, sum(g["to_s"] - g["from_s"] for g in gaps)
    if gaps:
        note += f" {len(gaps)} {'hole' if len(gaps) == 1 else 'holes'} without data, {lost:.1f} s in all. The distance across is estimated from what is missing to a whole lap."
    return dict(code=code, lap=lap, lap_time=length if finished else None, finished=finished, length=round(whole, 1), official_length=official, t=t[order].round(3).tolist(), distance=d[order].round(1).tolist(),
                **{k: lift(car[k].to_numpy(float), 0) for k in ("speed", "throttle", "brake", "gear", "rpm", "drs")}, **{k: [None if q != q else round(float(q), 1) for q in a] for k, a in where.items()},
                gaps=gaps, complete=not gaps, share=round(1 - lost / length, 4) if length else 0., kind=kind(), distance_kind="estimated from speed", note=note)
