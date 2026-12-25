"""The driver fingerprint, the look at the telemetry sample and the scores of the title forecasts. Stored reports only, nothing is computed here."""
import json

from fastapi import APIRouter, HTTPException

from .checks import Season
from .config import REPORTS
from .limits import remembered

router = APIRouter(prefix="/api/v1", tags=["drivers"])
WARNING = "Lap and sector times of a driver in a car. This is not a driving style: braking and throttle are not in it, and the car has a part in every number."


def stored(name):
    file = REPORTS / f"{name}.json"
    if not file.exists():
        raise HTTPException(404, "This report has not been made in this copy yet.")
    return json.loads(file.read_text(encoding="utf8"))


@router.get("/fingerprint")
@remembered(1)
def tests():
    """How well a driver is told from a race, against chance and against knowing the team, and how much of each input is the car."""
    r = stored("fingerprint_v7")
    seasons = sorted(map(int, r.pop("seasons")))
    r.pop("development"), r.pop("wet")
    return dict(r, seasons=seasons, warning=WARNING)


@router.get("/fingerprint/telemetry")
@remembered(1)
def telemetry():
    return stored("telemetry_look_v7")


@router.get("/fingerprint/{season}")
@remembered(8)
def season(season: Season):
    """Every driver of one season: means with 95% intervals over races, distances between drivers, change during the season and wet laps."""
    r = stored("fingerprint_v7")
    if str(season) not in r["seasons"]:
        raise HTTPException(404, "There is no fingerprint of this season")
    of = lambda name: [{k: v for k, v in x.items() if k != "season"} for x in r[name] if x["season"] == season]
    return dict(season=season, kind=r["kind"], warning=WARNING, meaning=r["meaning"], **r["seasons"][str(season)], development=of("development"), wet=of("wet"))


@router.get("/title-scores")
@remembered(1)
def titles():
    """Scores of the title forecasts since 1958 and the check of the points rules since 1950."""
    return stored("championship_v7")
