"""History since 1950 and pre-race forecasts. Data: F1DB (CC BY 4.0)."""
import json

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from . import forecast
from .checks import Round, Year
from .config import REPORTS
from .history import DB, table
from .limits import brief, remembered, shared

router = APIRouter(prefix="/api/v1/history", tags=["history"])
SOURCE = dict(kind="measured", source="F1DB", licence="CC BY 4.0")


@shared(1)
def store():
    if not DB.exists():
        raise HTTPException(503, "History is not built. Run: python -m pitwall.history --download")
    t = {n: table(n) for n in ("races", "results", "sprint", "driver_standings", "constructor_standings", "drivers", "constructors", "circuits")}
    t["races"] = t["races"].sort_values(["year", "round"]).reset_index(drop=True)
    names = t["drivers"].set_index("id").name.to_dict() | t["constructors"].set_index("id").name.to_dict()
    return t, {str(k): str(v) for k, v in names.items()}


@shared(1)
def prerace_rows():
    file = REPORTS / "prerace_v6.parquet"
    return {k: g.set_index("driver_id") for k, g in pd.read_parquet(file).groupby("race_id")} if file.exists() else {}


def rows(frame):
    return json.loads(frame.to_json(orient="records"))


def named(frame, *columns):
    names = store()[1]
    for c in columns:
        frame[c.removesuffix("_id")] = frame[c].map(lambda v: names.get(str(v), str(v)))
    return frame


@router.get("/seasons")
@remembered(1)
def seasons():
    t, _ = store()
    first = t["driver_standings"][t["driver_standings"].position_number == 1].drop_duplicates("year")
    out = named(first[["year", "driver_id", "points"]].copy(), "driver_id").drop(columns="driver_id")
    teams = t["constructor_standings"][t["constructor_standings"].position_number == 1].drop_duplicates("year")
    out = out.merge(named(teams[["year", "constructor_id"]].copy(), "constructor_id").drop(columns="constructor_id"), on="year", how="left")
    out = out.merge(t["races"].groupby("year").size().rename("races"), on="year")
    wins = t["results"][t["results"].position_number == 1].groupby("year").driver_id.nunique().rename("winners")
    return dict(SOURCE, seasons=rows(out.merge(wins, on="year").sort_values("year")))


@router.get("/seasons/{year}")
@remembered(100)  # all of them, 8 kB each
def season(year: Year):
    t, _ = store()
    pick = lambda n, c: rows(named(t[n][t[n].year == year].sort_values("position_display_order")[["position_text", c, "points"]].copy(), c))
    races = t["races"][t["races"].year == year]
    r = t["results"][t["results"].year == year]
    lead = lambda mask, name: named(r[mask].drop_duplicates("race_id")[["race_id", "driver_id"]].copy(), "driver_id").set_index("race_id").driver.rename(name)
    cal = races[["id", "round", "date", "official_name", "grand_prix_id", "circuit_id"]].merge(lead(r.position_number == 1, "winner"), left_on="id", right_index=True, how="left")
    gone = r[r.started].assign(out=lambda d: d.kind.notna()).groupby("race_id").out.mean().rename("retired")
    cal = cal.merge(lead(r.grid_position_number == 1, "pole"), left_on="id", right_index=True, how="left").merge(gone, left_on="id", right_index=True, how="left")
    cal["forecast"] = cal.id.isin(prerace_rows())
    return dict(SOURCE, year=year, drivers=pick("driver_standings", "driver_id"), constructors=pick("constructor_standings", "constructor_id"), races=rows(cal.drop(columns="id")))


@router.get("/races/{year}/{rd}")
@remembered(256)  # about 6 kB each
def race(year: Year, rd: Round):
    t, _ = store()
    m = t["races"][(t["races"].year == year) & (t["races"]["round"] == rd)]
    if m.empty:
        raise HTTPException(404, "No such race")
    race_id = int(m.id.iloc[0])
    r = t["results"][t["results"].race_id == race_id].sort_values("position_display_order")
    out = named(r[["position_text", "driver_id", "constructor_id", "grid_position_text", "laps", "points", "reason_retired", "kind"]].copy(), "driver_id", "constructor_id")
    f = prerace_rows().get(race_id)
    if f is not None:
        out = out.merge(f.drop(columns="race_id"), left_on="driver_id", right_index=True, how="left")
    return dict(SOURCE, year=year, round=rd, name=m.official_name.iloc[0], date=str(m.date.iloc[0]), circuit=m.circuit_id.iloc[0], results=rows(out),
                forecast=None if f is None else dict(kind="predicted", known="on the grid, before the start", trained_on=f"{year - forecast.WINDOW} to {year - 1}", winner=forecast.DECISION["winner"], retirement=forecast.DECISION["retirement"]))


@shared(1)
def careers():
    t, _ = store()
    r = t["results"][t["results"].started]
    s = r.groupby("driver_id").agg(starts=("race_id", "nunique"), wins=("position_number", lambda v: int((v == 1).sum())), podiums=("position_number", lambda v: int((v <= 3).sum())), first=("year", "min"), last=("year", "max"))
    champions = t["driver_standings"][t["driver_standings"].position_number == 1].groupby("driver_id").year.nunique()
    s["titles"] = champions.reindex(s.index).fillna(0).astype(int)
    return named(s.reset_index(), "driver_id").sort_values(["wins", "podiums", "starts"], ascending=False)


@router.get("/drivers")
def drivers(q: str = Query("", max_length=40), limit: int = Query(20, ge=1, le=100)):
    s = careers()
    return dict(SOURCE, drivers=rows(s[s.driver.str.contains(q, case=False, regex=False)].head(limit)))


@shared(256)  # about 5 kB each
def title_chances(year, after, out=()):
    names = store()[1]
    sim = forecast.title(year, after, 3000, forecast.SETTINGS["drift"], forecast.SETTINGS["team_drift"], out=out)
    gap = forecast.gap_probability([d["points"] for d in sim["drivers"]], sim["max_points"], forecast.SETTINGS["beta"])
    if not sim["remaining"]:
        gap = np.array([d["title"] for d in sim["drivers"]])
    table = [dict(id=d["driver"], driver=names.get(d["driver"], d["driver"]), team=names.get(d["team"], d["team"]), points=d["points"], chance=None if out else round(float(g), 4), simulated=round(d["title"], 4), low=d["low"], high=d["high"], can_win=d["can_win"])
             for d, g in zip(sim["drivers"], gap)]
    return dict(year=year, after=after, remaining=sim["remaining"], max_points=sim["max_points"], drivers=sorted(table, key=lambda d: (-d["simulated" if out else "chance"], -d["points"])), constructors=[dict(c, team=names.get(c["team"], c["team"])) for c in sim["constructors"]],
                kind=dict(chance="predicted", simulated="simulated", points="measured"), note="The points-gap rule cannot answer this question, so only the simulation is shown." if out else forecast.DECISION["note"])


@router.get("/title/{year}/{after}", dependencies=[brief])
def title(year: Year, after: Round, out: str = Query("", pattern="^[a-z-]*$", max_length=60)):
    t, _ = store()
    first = forecast.DEV[0]
    if year < first:
        raise HTTPException(404, f"Title chances start in {first}. The seasons before it only taught the model.")
    last = int(t["races"][t["races"].year == year]["round"].max())
    if after > last:
        raise HTTPException(404, f"The season has {last} rounds")
    if out and not ((t["results"].year == year) & (t["results"].driver_id == out)).any():
        raise HTTPException(404, "That driver is not in the results of this season")
    return title_chances(year, after, (out,) if out else ())


@router.get("/forecast-report")
@remembered(1)
def report():
    return json.loads((REPORTS / "forecast_v6.json").read_text())
