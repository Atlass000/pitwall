"""Read-only HTTP API and dashboard host. Binds to loopback by default. Run: python -m pitwall.api"""
import json
import logging
import re
from contextlib import asynccontextmanager, closing
from typing import Literal

import duckdb
import numpy as np
import pandas as pd
from fastapi import APIRouter, FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError, WebSocketRequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as AnyHTTPException

from . import __version__, research, routes_cfd, routes_circuit, routes_history, routes_sim, strategy
from . import season as season_mod
from . import state as race_state
from .checks import Code, Codes, Round, Season, refused, refused_body, refused_socket
from .config import MODELS, REPORTS, ROOT, STORE, InputError, forecasts_current, load_model
from .engineering import BOUNDS
from .features import FEATURES, form_table, frames, race_arrays, scheduled
from .limits import brief, costly, remembered, shared
from .live import router as live_router
from .ops import Guard, details, serve
from .ops import router as ops_router
from .predict import temper
from .serving import win

log = logging.getLogger("pitwall")
DB = STORE / "pitwall.duckdb"
TABLES = ("laps", "results", "stints", "pit", "weather", "race_control", "position", "intervals", "car_data", "location", "races", "drivers", "standings", "neutral")


NO_TIMING = "This page needs the race timing data, which is not included because of its licence. History, forecasts before the start, circuit outlines, the wing study, statistics and research work without it. See README.md."


def lap_state(d, lap):
    """The timeline row of a lap that still has racing ahead of it."""
    row = next((r for r in d["timeline"]["rows"] if r["lap"] == lap), None)
    if row is None or not row["forecast"]:
        first, last = race_state.snapshot_limits(d["timeline"]["rows"])
        raise HTTPException(422, f"Choose a lap from {first} to {last}. After that the race is over.")
    return row


def car_state(d, lap, code):
    """The same for a car that was running on that lap, with its index."""
    row = lap_state(d, lap)
    if code not in d["codes"]:
        raise HTTPException(404, f"{code} did not start this race. The cars are {', '.join(sorted(d['codes']))}.")
    i = d["codes"].index(code)
    if not d["alive"][lap - 1, i]:
        raise HTTPException(404, "That car was not running on that lap")
    return row, i


@shared(1)
def database(path):
    """One open handle for the whole process: opening the file takes 18 ms, asking an open one 0.3 ms.

    It reads this file and nothing else. It cannot write, open other files, load extensions or change these settings, whatever a query says."""
    try:
        con = duckdb.connect(path, read_only=True, config=dict(enable_external_access="false", autoinstall_known_extensions="false", autoload_known_extensions="false", threads="2", memory_limit="512MB"))
    except duckdb.Error as e:
        log.error("the race database does not open: %s", e)
        raise HTTPException(503, "The race database does not open. It is damaged, or a newer version wrote it. Rebuild it from the raw data (python -m pitwall.etl) or restore a backup.") from None
    if not con.execute("SELECT current_setting('lock_configuration')").fetchone()[0]:  # an older handle to the same file may still be closing
        con.execute("SET GLOBAL TimeZone = 'UTC'")  # otherwise timestamps follow the computer's own zone
        con.execute("SET GLOBAL lock_configuration = true")
    return con


def query(sql, *args):
    """Parameterised read-only queries only."""
    if not DB.exists():
        raise HTTPException(503, NO_TIMING)
    with closing(database(str(DB)).cursor()) as con:
        frame = con.execute(sql, list(args)).df()
    for c in frame.select_dtypes(["datetime", "datetimetz"]):
        frame[c] = pd.to_datetime(frame[c], utc=True)
    return frame


def records(frame):
    return json.loads(frame.to_json(orient="records", date_format="iso", date_unit="ms"))


@shared(1)
def archive_seasons():
    s = query("SELECT min(season) a, max(season) b FROM races")
    return int(s.a[0]), int(s.b[0])


def event(season, rd):
    r = query('SELECT r.*, (SELECT max(laps) FROM results x WHERE x.season = r.season AND x."round" = r."round") AS distance FROM races r WHERE season = ? AND "round" = ?', season, rd)
    if r.empty:
        raise HTTPException(404, "No such race in the archive")
    return r.iloc[0]


@shared(1)
def forecasts():
    f = pd.read_parquet(STORE / "published" / "forecasts.parquet")
    return {k: v for k, v in f.groupby(["season", "round"])}


@shared(1)
def bundle():
    return load_model("race_frozen.pkl")


@shared(128)  # 0.3 MB a race, so the whole archive takes about 30 MB
def race_frames(season, rd):
    e = event(season, rd)
    results = query("SELECT * FROM results")
    laps = query("SELECT * FROM laps WHERE session_key = ?", int(e.session_key))
    entries = results[(results.season == season) & (results["round"] == rd) & ~results.status.isin(["Did not start", "Withdrew"])]
    form = form_table(results)
    total = scheduled(e.circuit, e.get("planned"))
    d = frames(entries, laps, e.circuit, form[form.order == season * 100 + rd], total=total)
    d["start"] = laps.date_start.min()
    d["timeline"] = race_timeline(int(e.session_key), laps, d, int(e.distance), total)
    for name in ("X", "order", "alive", "cut", "pit_next"):  # the snapshot at the flag is a result, not a forecast
        d[name] = d[name][:int(e.distance) - 1]
    d["circuit"], d["pace"] = e.circuit, float(laps.lap_duration.median())
    d["finish"] = {str(c): int(v) for c, v in zip(entries.code, entries.position)}
    return d


def race_timeline(key, laps, d, completed, total):
    """States and distances of one archived race, in seconds from lights out."""
    end, _, _ = race_arrays(laps, d["numbers"])
    first = np.nanmin(np.where(np.isfinite(end), end, np.inf), 0)[1:completed + 1]
    first = first[np.isfinite(first)]
    since = lambda s: (pd.to_datetime(s, utc=True) - d["start"]).dt.total_seconds()
    m = query("SELECT date, category, message FROM race_control WHERE session_key = ? ORDER BY date", key)
    m = m[since(m.date) > -4 * 3600]  # one session also carries messages of the day before
    n = query('SELECT kind, "start", "end" FROM neutral WHERE session_key = ? ORDER BY "start"', key)
    return race_state.timeline(first, list(zip(since(m.date), m.category, m.message)), total, finished=len(first) == completed,
                               neutral=[(k, a, None if b != b else b) for k, a, b in zip(n.kind, since(n.start), since(n.end))])


@asynccontextmanager
async def lifespan(_):
    if not DB.exists() and not routes_history.DB.exists():
        raise RuntimeError("Database missing. Run SETUP.cmd or: python -m pitwall.history --download")
    if not DB.exists():
        log.warning("No race timing data: starting with history, forecasts, the wing study, statistics and research only")
    yield
    database.cache_clear()  # lets go of the file, which Windows would otherwise keep locked


app = FastAPI(title="PITWALL API", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=4)
app.add_middleware(Guard)
app.add_exception_handler(RequestValidationError, refused)
app.add_exception_handler(AnyHTTPException, refused_body)
app.add_exception_handler(WebSocketRequestValidationError, refused_socket)
api = APIRouter(prefix="/api/v1")


@app.exception_handler(FileNotFoundError)
async def missing_file(_, error):
    log.warning("missing file: %s", error)
    return JSONResponse({"detail": NO_TIMING if not DB.exists() else "A data file is missing. Run SETUP.cmd again."}, 503)


@app.exception_handler(InputError)
async def bad_value(_, error):
    return JSONResponse({"detail": str(error)}, 422)


@api.get("/health")
def health():
    ok = dict(database=DB.exists(), forecasts=(STORE / "published" / "forecasts.parquet").exists(), model=(MODELS / "race_frozen.pkl").exists())
    built = json.loads((STORE / "quality.json").read_text()).get("built_utc") if ok["database"] and (STORE / "quality.json").exists() else None
    return dict(forecasts_current=forecasts_current(), status="ok" if all(ok.values()) else "degraded", version=__version__, checks=ok, races=int(query("SELECT count(*) n FROM races").n[0]) if ok["database"] else 0,
                seasons=archive_seasons() if ok["database"] else None, data_built_utc=built, **details())


@api.get("/data")
@remembered(1)
def data_status():
    q = json.loads((STORE / "quality.json").read_text())
    q["sources"] = records(query('SELECT source, endpoint, count(*) responses, sum(records) records, sum(bytes) bytes, min(retrieved_utc) AS "first", max(retrieved_utc) AS "last" FROM manifest GROUP BY ALL ORDER BY 1, 2'))
    q["gp_vs_official"] = season_mod.reconcile()
    return q


@api.get("/races")
def races(season: Season | None = None, winners: bool = False):
    """The archive. Winners are left out unless asked for, so that a replay does not know its end."""
    r = query("""SELECT r.season, r."round", r.race, r.date, r.circuit, w.code winner, w.constructor team, w.laps FROM races r
                 JOIN results w ON w.season = r.season AND w."round" = r."round" AND w.position = 1 ORDER BY 1, 2""")
    f = forecasts()
    r["forecast"] = [(a, b) in f for a, b in zip(r.season, r["round"])]
    if not winners:
        r = r.drop(columns=["winner", "team", "laps"])
    return records(r if season is None else r[r.season == season])


@api.get("/races/{season}/{rd}/before")
@remembered(128)
def before_the_race(season: Season, rd: Round):
    """The grid and the forecast made on it. Nothing here depends on the race."""
    event(season, rd)
    grid = query('SELECT code, driver, constructor, driver_id, grid FROM results WHERE season = ? AND "round" = ?', season, rd)
    grid["grid"] = grid.grid.where(grid.grid > 0)
    grid = grid.sort_values(["grid", "code"], na_position="last", ignore_index=True)
    forecast = None
    try:
        rows = {r["driver"]: r for r in routes_history.race.plain(season, rd)["results"]}
        chance = [rows.get(n, {}) for n in grid.driver]
        if any(c.get("win") is not None for c in chance):
            forecast = dict(kind="predicted", known="on the grid, before the start", win=[c.get("win") for c in chance], podium=[c.get("podium") for c in chance])
    except (HTTPException, FileNotFoundError):
        pass  # the history archive is optional
    return dict(season=season, round=rd, kind="measured", grid=records(grid.drop(columns="driver_id")), forecast=forecast)


@api.get("/races/{season}/{rd}/result")
@remembered(128)
def race_result(season: Season, rd: Round):
    """The official classification, next to the order in which the cars crossed the line. Pages ask for it only at the flag."""
    e = event(season, rd)
    d = race_frames(season, rd)
    r = query('SELECT position, classified, code, driver, constructor, driver_number, grid, laps, status, points FROM results WHERE season = ? AND "round" = ? ORDER BY position', season, rd)
    laps = query("SELECT * FROM laps WHERE session_key = ?", int(e.session_key))
    end, _, _ = race_arrays(laps, d["numbers"])
    done = np.where(np.isfinite(end).any(1), end.shape[1] - 1 - np.argmax(np.isfinite(end)[:, ::-1], 1), 0)
    last = np.where(done > 0, end[np.arange(len(done)), done], np.inf)
    road = {d["numbers"][i]: (k, int(done[i]), round(float(last[i]), 1) if np.isfinite(last[i]) else None) for k, i in enumerate(np.lexsort((last, -done)), 1)}
    r["road"], r["timed_laps"], r["seconds"] = zip(*(road.get(n, (None, 0, None)) for n in r.driver_number))
    moved = r.classified & r.road.notna() & (r.position != r.road)
    return dict(season=season, round=rd, race=e.race, kind="measured", state=race_state.State.CLASSIFIED, classified_at=None, distance=int(e.distance), scheduled=d["timeline"]["scheduled"], results=records(r.drop(columns="driver_number")),
                changed=r.code[moved].tolist(), note="Penalties and later rulings can change the order after the flag. The archive does not say when the classification was published.")


def untimed(d):
    """[lap, code] pairs of cars without a finished lap so far. In the first two laps such a car is late, for example after a stop on lap 1, and may still be racing."""
    waiting = d["X"][:2, :, FEATURES.index("stale")] == 9
    return [[int(k) + 1, d["codes"][i]] for k, i in zip(*np.nonzero(waiting & ~d["alive"][:2]))]


@api.get("/races/{season}/{rd}")
def race(season: Season, rd: Round):
    return Response(race_json(season, rd), media_type="application/json")


@shared(128)  # about 0.2 MB a race. Stored as text, because the same lists as Python objects take ten times as much
def race_json(season, rd):
    return json.dumps(race_body(season, rd), separators=(",", ":"), allow_nan=False).encode()


def race_body(season, rd):
    e = event(season, rd)
    key = int(e.session_key)
    d = race_frames(season, rd)
    entrants = query('SELECT code, driver, constructor, driver_number, grid FROM results WHERE season = ? AND "round" = ? ORDER BY driver_number', season, rd)
    f = forecasts().get((season, rd))
    colours = query("SELECT driver_number, team_colour FROM drivers WHERE session_key = ?", key)
    entrants = entrants.merge(colours, on="driver_number", how="left")
    stints = query("SELECT s.driver_number, s.stint_number, s.lap_start, s.lap_end, s.compound, s.tyre_age_at_start FROM stints s WHERE session_key = ? ORDER BY 1, 2", key)
    messages = query("SELECT date, lap_number, category, flag, message FROM race_control WHERE session_key = ? ORDER BY date", key)
    weather = query("SELECT date, air_temperature, track_temperature, humidity, rainfall, wind_speed FROM weather WHERE session_key = ? ORDER BY date", key)
    neutral = query('SELECT kind, "start", "end" FROM neutral WHERE session_key = ? ORDER BY "start"', key)
    seconds = lambda s: (pd.to_datetime(s, utc=True) - d["start"]).dt.total_seconds().round(1)
    for frame, columns in ((messages, ["date"]), (weather, ["date"]), (neutral, ["start", "end"])):
        for c in columns:
            frame[c] = seconds(frame[c])
    ages = d["X"][..., FEATURES.index("since_stop")].astype(int)
    if len(stints):  # recorded tyre age, including laps done before the race
        done = np.arange(1, len(ages) + 1)[:, None]
        for i, number in enumerate(d["numbers"]):
            for s in stints[stints.driver_number == number].dropna(subset=["lap_start"]).itertuples():
                on = done[:, 0] >= s.lap_start
                ages[on, i] = done[on, 0] - int(s.lap_start) + 1 + int(s.tyre_age_at_start or 0)
    body = dict(season=season, round=rd, race=e.race, circuit=e.circuit, date=e.date, timeline=d["timeline"], laps=int(e.distance), entrants=records(entrants),
                stints=records(stints), messages=records(messages), weather=records(weather), neutral=records(neutral), cuts=[round(float(c), 1) for c in d["cut"]],
                codes=d["codes"], order=d["order"].tolist(), gap=np.round(d["X"][..., 1], 2).tolist(), alive=d["alive"].tolist(), untimed=untimed(d),
                stops=d["X"][..., FEATURES.index("stops")].astype(int).tolist(), tyre_age=ages.tolist(),
                kind="reconstructed from archived lap times", forecast=None)
    if f is not None:
        shape = (len(d["cut"]), len(d["codes"]))
        body["forecast"] = dict(model=f.model.iloc[0], kind="predicted", **{c: f[c].to_numpy(float).reshape(shape).round(4).tolist() for c in ("win", "podium", "points", "position", "baseline_win", "pit")})
    return body


GROUPS = {"Track position and gaps": ["pos", "gap", "gap_ahead", "gap_behind", "gained"], "Recent pace": ["pace3", "pace10", "last_lap"],
          "Pit stops and tyre age": ["stops", "stops_vs_field", "since_stop", "age_vs_leader"], "Race stage": ["progress", "laps_left", "gap_per_lap", "neutral", "stale"]}


@api.get("/races/{season}/{rd}/explain", dependencies=[brief])
@remembered(512)  # about 0.6 kB each
def explain(season: Season, rd: Round, code: Code, lap: int, back: int = Query(3, ge=1)):
    """What moved a win probability. Restores each group of inputs for every car to its earlier value and re-runs the model. `back` reaches at most to lap 1."""
    b = bundle()
    if season <= int(b["trained_on"][-4:]):
        raise HTTPException(409, f"Explanations use the frozen model, which was trained on {b['trained_on']}")
    d = race_frames(season, rd)
    if lap == 1:
        raise HTTPException(422, "Lap 1 has no earlier lap to compare with. Choose lap 2 or later.")
    _, i = car_state(d, lap, code)
    now = lap - 1
    before = max(0, now - back)
    model, T = b["models"][b["chosen"]], b["temperature"][b["chosen"]]
    cut = dict(X=d["X"][:lap].copy(), alive=d["alive"][:lap])
    base = temper(win(model, cut["X"], cut["alive"]), cut["alive"], T)
    effects = []
    for group, names in GROUPS.items():
        X = cut["X"].copy()
        cols = [FEATURES.index(n) for n in names]
        X[before + 1:, :, cols] = X[before, :, cols].T[None]
        p = temper(win(model, X, cut["alive"]), cut["alive"], T)
        effects.append(dict(group=group, effect=round(float(base[now, i] - p[now, i]), 4)))
    x = d["X"]
    pick = lambda t: {n: round(float(x[t, i, FEATURES.index(n)]), 2) for n in ("gap", "stops", "since_stop", "pace3")} | dict(position=int(d["order"][t, i]))
    return dict(code=code, lap=lap, since=before + 1, before=round(float(base[before, i]), 4), after=round(float(base[now, i]), 4), measured=dict(before=pick(before), after=pick(now)),
                effects=sorted(effects, key=lambda e: -abs(e["effect"])), kind="model sensitivity",
                note="Each effect restores one group of inputs to the earlier lap. Groups interact, so effects need not add up. This explains the model, not the cause of events on track.")


@api.get("/races/{season}/{rd}/laps")
@remembered(256)  # about 17 kB each
def race_laps(season: Season, rd: Round, codes: Codes):
    e = event(season, rd)
    want = list(dict.fromkeys(codes.split(",")))
    known = set(query('SELECT code FROM results WHERE season = ? AND "round" = ?', season, rd).code)
    if set(want) - known:
        raise HTTPException(404, f"Not in this race: {', '.join(sorted(set(want) - known))}")
    r = query('SELECT r.code, l.lap_number lap, l.lap_duration AS "time", l.duration_sector_1 s1, l.duration_sector_2 s2, l.duration_sector_3 s3, l.st_speed trap, l.is_pit_out_lap pit_out, l.source '
              'FROM laps l JOIN results r ON r.driver_number = l.driver_number AND r.season = ? AND r."round" = ? WHERE l.session_key = ? AND list_contains(?, r.code) ORDER BY 1, 2', season, rd, int(e.session_key), want)
    return {c: records(r[r.code == c].drop(columns="code")) for c in want}


@api.get("/strategy", dependencies=[brief])
@remembered(256)  # about 3 kB each
def strategy_advice(season: Season, rd: Round, lap: int, code: Code, reveal: bool = False):
    """`reveal` adds what the team did later. It is off by default because it lies in the future of the chosen lap."""
    e = event(season, rd)
    d = race_frames(season, rd)
    row, i = car_state(d, lap, code)
    s = query("SELECT * FROM stints WHERE session_key = ? AND driver_number = ? AND lap_start <= ? ORDER BY stint_number", int(e.session_key), d["numbers"][i], lap)
    if s.empty:
        raise HTTPException(409, "No tyre record for this car in the archive")
    now = s.iloc[-1]
    gaps = d["X"][lap - 1, :, 1]
    behind = gaps[(gaps > gaps[i]) & d["alive"][lap - 1]] - gaps[i]
    pace = query("SELECT median(lap_duration) p FROM laps WHERE session_key = ? AND driver_number = ? AND lap_number BETWEEN 2 AND ? AND NOT coalesce(is_pit_out_lap, false)", int(e.session_key), d["numbers"][i], lap).p[0]
    out = strategy.advise(season, e.circuit, lap, now.compound, int(now.tyre_age_at_start + lap - now.lap_start), float(pace), used=s.compound.tolist(), gaps_behind=behind, round_=rd, total=row["distance"])
    out |= dict(code=code, tyre=now.compound, tyre_age=int(now.tyre_age_at_start + lap - now.lap_start), laps_to_go=row["laps_to_go"])
    if not reveal:
        return out
    later = query("SELECT lap_start, compound FROM stints WHERE session_key = ? AND driver_number = ? AND lap_start > ? ORDER BY 1", int(e.session_key), d["numbers"][i], lap)
    return dict(out, actual=[dict(lap=int(r.lap_start) - 1, compound=r.compound) for r in later.itertuples()])


@api.get("/tyres", dependencies=[brief])
@remembered(1)
def tyres():
    k = strategy.knowledge()
    s = k["stops"]
    table = s.groupby(["circuit", "caution"]).loss.agg(["median", "size"]).reset_index()
    return dict(curves=strategy.curves(), pit_loss=records(table.rename(columns={"size": "stops"})), report=json.loads((REPORTS / "strategy_model.json").read_text()))


@api.get("/tyres/age")
@remembered(1)
def tyre_age():
    return json.loads((REPORTS / "tyre_model_v6.json").read_text())


@api.get("/drivers", dependencies=[brief])
@remembered(1)
def drivers():
    return dict(drivers=records(pd.DataFrame(season_mod.driver_table())), constructors=season_mod.constructor_table(), note="Pace is % off the field median on clean green laps. Lower is faster. The rating separates driver from car using team changes and has wide uncertainty.")


@shared(256)  # about 10 kB each
def cached_season(season, after, out):
    return season_mod.simulate(season, after, draws=3000, out=out)


@api.get("/championship", dependencies=[costly])
def championship(season: Season, after: int = Query(ge=1), out: str = Query("", pattern="^([A-Z]{3}(,[A-Z]{3})*)?$", max_length=400)):
    last = int(query('SELECT max("round") n FROM races WHERE season = ?', season).n[0])
    if after > last:
        raise HTTPException(404, f"The season has {last} rounds")
    gone = sorted(set(filter(None, out.split(","))))
    unknown = set(gone) - set(query('SELECT DISTINCT code FROM results WHERE season = ? AND "round" <= ?', season, after).code)
    if unknown:
        raise HTTPException(404, f"No races in this season so far: {', '.join(sorted(unknown))}")
    return cached_season(season, after, tuple(gone))


@shared(1)
def telemetry_index():
    r = query("""SELECT DISTINCT c.session_key, r.season, r."round", r.race, x.code, c.driver_number FROM car_data c JOIN races r ON r.session_key = c.session_key
                 JOIN results x ON x.season = r.season AND x."round" = r."round" AND x.driver_number = c.driver_number ORDER BY 1, 5""")
    laps = query("SELECT session_key, driver_number, lap_number, date_start, date_start + to_milliseconds(CAST(lap_duration * 1000 AS BIGINT)) AS finish, lap_duration FROM laps WHERE lap_duration IS NOT NULL")
    span = query("SELECT session_key, driver_number, min(date) lo, max(date) hi FROM car_data GROUP BY ALL")
    m = laps.merge(span, on=["session_key", "driver_number"])
    m = m[(m.date_start >= m.lo) & (m.finish <= m.hi)]
    return r.merge(m[["session_key", "driver_number", "lap_number", "date_start", "finish", "lap_duration"]], on=["session_key", "driver_number"])


@api.get("/telemetry")
@remembered(1)
def telemetry_list():
    return records(telemetry_index()[["season", "round", "race", "code", "lap_number", "lap_duration"]])


@api.get("/telemetry/{season}/{rd}/{code}/{lap}")
def telemetry(season: Season, rd: Round, code: Code, lap: int):
    t = telemetry_index()
    t = t[(t.season == season) & (t["round"] == rd) & (t.code == code) & (t.lap_number == lap)]
    if t.empty:
        raise HTTPException(404, "No complete telemetry lap for that selection")
    r = t.iloc[0]
    c = query("SELECT date, speed, throttle, brake, n_gear gear, rpm FROM car_data WHERE session_key = ? AND driver_number = ? AND date BETWEEN ? AND ? ORDER BY date", int(r.session_key), int(r.driver_number), r.date_start, r.finish)
    g = query("SELECT date, x, y FROM location WHERE session_key = ? AND driver_number = ? AND date BETWEEN ? AND ? ORDER BY date", int(r.session_key), int(r.driver_number), r.date_start, r.finish)
    s = (c.date - r.date_start).dt.total_seconds().to_numpy()
    v = c.speed.to_numpy(float) / 3.6
    # Start at the line, not at the first sample, which arrives up to 0.3 s later.
    metres = s[0] * v[0] + np.concatenate([[0], np.cumsum(np.diff(s) * (v[1:] + v[:-1]) / 2)])
    length = float(metres[-1] + (r.lap_duration - s[-1]) * v[-1])
    gs = (g.date - r.date_start).dt.total_seconds().to_numpy()
    return dict(code=code, lap=lap, lap_time=float(r.lap_duration), length=round(length, 1), t=s.round(3).tolist(), distance=metres.round(1).tolist(), **{k: json.loads(c[k].to_json(orient="values")) for k in ("speed", "throttle", "brake", "gear", "rpm")},
                x=(np.interp(s, gs, g.x) / 10).round(1).tolist(), y=(np.interp(s, gs, g.y) / 10).round(1).tolist(), kind="measured", distance_kind="estimated from speed",
                note="Roughly 4 samples per second. Distance is integrated from speed. Track position is interpolated from GPS samples.")


@api.get("/models")
@remembered(1)
def models():
    out = {n: json.loads((REPORTS / f"{n}.json").read_text()) for n in ("race_model", "pit_model", "strategy_model", "season_model", "forecast_v6")}
    out["protocol"] = "docs/VALIDATION_PROTOCOL.md"
    return out


@api.get("/research")
def research_search(q: str = Query("", max_length=200), topic: str | None = Query(None, max_length=60), limit: int = Query(40, ge=1, le=100)):
    return dict(topics=research.topics(), results=research.search(q, topic, limit))


@api.get("/statistics")
@remembered(1)
def statistics():
    return json.loads((REPORTS / "statistics.json").read_text())


class LapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelt name must not be ignored in silence
    era: Literal["2025", "2026"] = "2026"
    strategy: Literal["optimal", "greedy", "none"] = "optimal"
    mass_kg: float | None = Field(None, ge=BOUNDS["mass_kg"][0], le=BOUNDS["mass_kg"][1])
    cl_a: float | None = Field(None, ge=BOUNDS["cl_a"][0], le=BOUNDS["cl_a"][1])
    cd_a: float | None = Field(None, ge=BOUNDS["cd_a"][0], le=BOUNDS["cd_a"][1])
    mu: float | None = Field(None, ge=BOUNDS["mu"][0], le=BOUNDS["mu"][1])
    ice_kw: float | None = Field(None, ge=BOUNDS["ice_kw"][0], le=BOUNDS["ice_kw"][1])
    sensitivities: bool = False


@api.post("/engineering/lap", dependencies=[costly])
def engineering_lap(body: LapRequest):
    from .engineering import lap
    return lap(body.model_dump(exclude_none=True))


def no_formulas(frame):
    """A spreadsheet runs a text cell that starts like a formula. The texts come from outside, so such a cell gets an apostrophe in front. Numbers stay as they are."""
    risky = lambda v: "'" + v if isinstance(v, str) and v[:1] and v[0] in "=+-@\t\r" else v
    return frame.assign(**{c: frame[c].map(risky) for c in frame.select_dtypes(["object", "string"])})


@api.get("/export/{name}.{kind}")
def export(name: Literal["laps", "stints", "pit", "weather", "race_control", "results"], kind: Literal["csv", "parquet"], season: Season, rd: Round):
    e = event(season, rd)
    frame = (query('SELECT * FROM results WHERE season = ? AND "round" = ?', season, rd) if name == "results"
             else query(f'SELECT * FROM "{name}" WHERE session_key = ?', int(e.session_key)))
    raw = no_formulas(frame).to_csv(index=False).encode() if kind == "csv" else frame.to_parquet(index=False)
    return Response(raw, media_type="text/csv" if kind == "csv" else "application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{season}_{rd:02}_{name}.{kind}"'})


app.include_router(api)
app.include_router(live_router)
app.include_router(ops_router)
app.include_router(routes_cfd.router)
app.include_router(routes_circuit.router)
app.include_router(routes_history.router)
app.include_router(routes_sim.router)
# Requests pick an entry here. They never form a path.
DEMO = {name: ROOT / name for name in ("Dashboard.html", *re.findall(r'<script src="([^"]+)"', (ROOT / "Dashboard.html").read_text(encoding="utf8")))}


@app.get("/demo/{path:path}", include_in_schema=False)
def demo(path: str):
    """The original synthetic dashboard. Only files it references are served."""
    file = DEMO.get(path or "Dashboard.html")
    if file is None:
        raise HTTPException(404)
    return Response(file.read_bytes(), media_type="text/html" if file.suffix == ".html" else "text/javascript")


if (ROOT / "web" / "dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True))


if __name__ == "__main__":
    from pitwall import api as shared_copy  # the routes import pitwall.api. Serving this copy instead would fill two sets of caches
    raise SystemExit(serve(shared_copy.app))
