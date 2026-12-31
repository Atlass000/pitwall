"""The next race: what is known, the forecast from it, and the locks. Interface: docs/CONTRACT_V72.md"""
import json
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import Field

from . import history, nextrace
from .checks import Round
from .config import InputError
from .history import table
from .limits import brief, shared

router = APIRouter(prefix="/api/v1/next", tags=["next"])
Season = Annotated[int, Field(ge=1950, le=2100)]  # a calendar may be ahead of the archive, so the limits of the archive do not fit here. Whether a race exists is for the calendar to say
NO_RACE = "No race ahead is known. The calendar of the next season has not been read yet."
SOURCE = dict(name="F1DB, results and sessions since 1950 (CC BY 4.0)", url="https://github.com/f1db/f1db", read_utc=None, state="ok")


def clock() -> datetime:
    return datetime.now(timezone.utc)


@shared(16)  # about 10 kB each. The time is cut to a minute, so a page that asks often costs one calculation a minute
def forecast(text: str, minute: datetime) -> dict[str, Any]:
    return nextrace.forecast(json.loads(text), minute)


@shared(64)
def circuit_history(circuit: str) -> list[dict[str, Any]]:
    """Winner and first place on the grid of the last ten races at this circuit, newest first."""
    races = table("races")
    races = races[(races.circuit_id == circuit) & races.id.isin(table("results").race_id)].sort_values("id").tail(10)
    r, name = table("results"), nextrace.names()["driver"]
    first = lambda column, race: next((name.get(str(d), str(d)) for d in r.driver_id[(r.race_id == race) & (r[column] == 1)]), None)
    return [dict(year=int(y), winner=first("position_number", i), pole=first("grid_position_number", i)) for i, y in zip(races.id[::-1], races.year[::-1])]


def calendar() -> list[dict[str, Any]]:
    return [{k: r.get(k) for k in ("season", "round", "name", "circuit_id", "race_utc", "date", "sprint", "has_state")} for r in nextrace.calendar()]


def answer(season: int, rd: int) -> dict[str, Any]:
    try:
        state, has_state = nextrace.state_of(season, rd)
    except LookupError:
        raise HTTPException(404, "No such race in the calendar.") from None
    (start, wrong), now = nextrace.real_start(state), clock()
    notes = [] if has_state else ["No data of this weekend have been read yet. The forecast knows the calendar and earlier races only."]
    if wrong:
        notes.append(f"{wrong} Until they agree no forecast is locked.")
    f, row = None, nextrace.last_lock(state) if start and now >= start else None
    if row:
        f = row["forecast"] | dict(from_lock=True, sha256=row["sha256"])
        notes.append(f"The race has started. This is the forecast that was locked before the start, at {row['made_utc'][:16].replace('T', ' ')} UTC.")
    elif history.DB.exists():
        try:
            began = start is not None and now >= start
            known = state | dict(race_utc=nextrace.stamp(start)) if start and not wrong else state
            f = forecast(json.dumps(known, sort_keys=True), start if began and start else now.replace(second=0, microsecond=0)) | dict(from_lock=False, sha256=None)
            if began:
                f["made_utc"] = nextrace.stamp(now)
                notes.append("The race has started and no valid lock from before the start exists. This forecast was calculated after the start, from what was public before it. It proves nothing about the model.")
        except InputError as e:
            notes.append(f"There is no forecast. {e.text}")
    else:
        notes.append("There is no forecast, because the history is not built.")
    chain, bad = nextrace.locks(season, rd)
    if bad:
        notes.append("The chain of locks is damaged, so its forecasts are not scored.")
    call = nextrace.names()["circuit"] if history.DB.exists() else {}
    race = dict(season=season, round=rd, name=state.get("name"), circuit_id=state["circuit_id"], circuit=call.get(state["circuit_id"], state["circuit_id"]), race_utc=nextrace.stamp(planned) if (planned := nextrace.race_start(state) or start) else None, sprint=bool(state.get("sprint")), sessions=nextrace.listed(state.get("sessions")))
    return dict(race=race, forecast=f, facts=nextrace.listed(state.get("facts")), weather=state.get("weather"), sources=[*nextrace.listed(state.get("sources")), SOURCE | dict(note=f"Release {history.version()}. Form, points and circuit history come from here.")],
                locks=[{k: r[k] for k in ("seq", "stage", "made_utc", "sha256")} | dict(forecast=dict(drivers=[{k: d[k] for k in ("driver_id", "code", "win")} for d in r["forecast"]["drivers"]])) for r in chain], circuit_history=circuit_history(state["circuit_id"]) if history.DB.exists() else [], calendar=calendar(), note=" ".join(notes) or None)


@router.get("", dependencies=[brief])
def following() -> dict[str, Any]:
    race = nextrace.next_race(clock())
    if race is None:
        return dict(race=None, forecast=None, facts=[], weather=None, sources=[], locks=[], circuit_history=[], calendar=calendar(), note=NO_RACE)
    return answer(race["season"], race["round"])


@router.get("/report", dependencies=[brief])
def report() -> dict[str, Any]:
    r = stored() or {}
    rows = {stage: by_stage(stage, periods, SHOWN) for stage, periods in r.get("stages", {}).items()}
    later = {stage: by_stage(stage, periods, LATER) for stage, periods in r.get("stages", {}).items()}
    return dict(note=r.get("note"), period=SHOWN, stages=rows, later=dict(period=LATER, stages=later), locks=dict(races=nextrace.lock_scores() if history.DB.exists() else [], stages={}), study=r or None)


SHOWN, LATER = nextrace.PERIODS  # the first one decided whether the model is used
MEASURES = ("nll", "top1", "podium", "points", "grid_inside")


def by_stage(stage: str, periods: dict[str, Any], period: str) -> dict[str, Any]:
    """One row for the page: the chosen model, and the difference to the simple rule of its stage. On the grid the places are known, so there is no range to judge."""
    m = periods[period]["models"]["Model"]
    return dict(races=m["races"], scores={k: m[k] for k in MEASURES if m.get(k) is not None and not (k == "grid_inside" and stage == "on_the_grid")}, vs_baseline=dict(name=nextrace.BASE[stage], nll=m["vs_baseline"]["nll"]))


@shared(1)
def stored() -> dict[str, Any] | None:
    """The scores of the study without the list of single races, which stays in the file."""
    if not nextrace.REPORT.exists():
        return None
    r = json.loads(nextrace.REPORT.read_text(encoding="utf8"))
    for s in r["stages"].values():
        for period in s.values():
            if isinstance(period, dict):
                period.pop("races", None)
    return r


@router.get("/{season}/{rd}", dependencies=[brief])
def one(season: Season, rd: Round) -> dict[str, Any]:
    return answer(season, rd)
