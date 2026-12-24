"""A full race of the engineering model, lap by lap. Everything here is simulated on an estimated line."""
import json
from functools import lru_cache
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from .config import REPORTS, InputError
from .engineering import race, track

router = APIRouter(prefix="/api/v1/engineering", tags=["engineering"])
# One run needs a few seconds of one core. A second one waits, so a page cannot start many at once.
ONE = Lock()


@lru_cache(maxsize=32)
def solved(circuit, era, laps, stops, fuel, width):
    with ONE:
        return race.report(race.run(circuit, era, laps, stops, fuel, half_width=width))


@router.get("/race/options")
def options():
    return dict(circuits=[dict(id=k, name=v["name"], laps=race.laps_for(k)) for k, v in track.outlines().items()], eras=["2025", "2026"],
                max_laps=race.MAX_LAPS, kind="simulated", rule="Laps follow the FIA rule: the fewest that pass 305 km, or 260 km at Monaco.")


@router.get("/race")
def full_race(circuit: Annotated[str, Query(pattern="^[a-z_]{3,20}$")] = "monaco", era: Literal["2025", "2026"] = "2026",
              laps: Annotated[int | None, Query(ge=1, le=race.MAX_LAPS)] = None, stops: Annotated[str, Query(pattern=r"^(\d{1,3}(,\d{1,3}){0,4})?$")] = "",
              fuel_kg: Annotated[float | None, Query(ge=1, le=250)] = None, half_width: Annotated[float, Query(ge=0, le=5)] = 3.0):
    if circuit not in track.outlines():
        raise HTTPException(404, "There is no outline for this circuit, so it cannot be driven")
    try:
        # Rounded, so that tiny changes of a slider hit the cache.
        return solved(circuit, era, laps or race.laps_for(circuit), tuple(sorted({int(s) for s in stops.split(",") if s})),
                      None if fuel_kg is None else round(fuel_kg), round(half_width * 2) / 2)
    except InputError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/race/study")
def study():
    file = REPORTS / "engineering_v7.json"
    if not file.exists():
        raise HTTPException(404, "The study has not been run. Run: python -m pitwall.engineering.study")
    return json.loads(file.read_text(encoding="utf8"))
