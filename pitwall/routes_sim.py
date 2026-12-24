"""What-if races: the rest of a real race, simulated from the state at any lap."""
import json
from functools import lru_cache
from typing import Annotated

import numpy as np
from fastapi import APIRouter, HTTPException, Path, Query

from .config import MODELS, REPORTS, load_model
from .features import FEATURES
from .sim.race import simulate

router = APIRouter(prefix="/api/v1/simulator", tags=["simulator"])
DRAWS = 600


@lru_cache(maxsize=1)
def parameters():
    if not (MODELS / "simulator.pkl").exists():
        raise HTTPException(503, "The simulator is not fitted. Run: python -m pitwall.sim.study save")
    return load_model("simulator.pkl")


@lru_cache(maxsize=1)
def agent():
    return load_model("pit_agent.pkl") if (MODELS / "pit_agent.pkl").exists() else None


@router.get("/report")
def report():
    out = json.loads((REPORTS / "simulator.json").read_text())
    for name in ("pit_agent", "pit_model_v6"):
        out[name] = json.loads((REPORTS / f"{name}.json").read_text()) if (REPORTS / f"{name}.json").exists() else None
    return out


def summary(finish, car):
    place = finish[:, car]
    return dict(place=float(place.mean()), low=int(np.percentile(place, 10)), high=int(np.percentile(place, 90)), win=float((place == 1).mean()), podium=float((place <= 3).mean()), points=float((place <= 10).mean()),
                places=np.bincount(place, minlength=finish.shape[1] + 1)[1:].tolist())


def wet(season, rd, lap):
    from .api import event, query
    return bool(query("SELECT count(*) n FROM stints WHERE session_key = ? AND lap_start <= ? AND lap_end >= ? AND compound IN ('INTERMEDIATE', 'WET')", int(event(season, rd).session_key), lap, lap).n[0])


@lru_cache(maxsize=128)
def run(season, rd, lap, code, stops):
    from .api import lap_state, race_frames
    d = race_frames(season, rd)
    row = lap_state(d, lap)
    if code not in d["codes"] or not d["alive"][lap - 1, d["codes"].index(code)]:
        raise HTTPException(404, "That car was not running on that lap")
    circuit, total = d["circuit"], row["distance"]
    car, X, alive = d["codes"].index(code), d["X"][lap - 1], d["alive"][lap - 1]
    if any(not lap < s < total for s in stops):
        raise HTTPException(422, f"Stops must fall between lap {lap + 1} and lap {total - 1}" if lap < total - 1 else "One racing lap is left, so no stop is possible any more. Leave the stops empty.")
    plans = {"Your plan": set(stops), "Usual habits of teams": None} | ({"Trained agent": agent().act} if agent() else {})
    out, traces = [], {}
    for name, policy in plans.items():
        finish, gaps, count = simulate(parameters(), X, alive, circuit, d["pace"], DRAWS, seed=lap, policy=None if policy is None else {car: policy}, trace=True, total=total, lap=lap)
        gone = gaps[:, :, car] > 1e5
        middle = np.nanmedian(np.where(gone, np.nan, gaps[:, :, car]), 1)
        out.append(dict(name=name, stops=float((count[:, car] - X[car, FEATURES.index("stops")]).mean()), **summary(finish, car)))
        traces[name] = [[lap + 1 + i, round(float(v), 2) if np.isfinite(v) else None] for i, v in enumerate(middle)]
    base = out[1]["place"]
    for r in out:
        r["against_habits"] = r["place"] - base
    warn = [] if stops or X[car, FEATURES.index("stops")] or lap >= total - 1 else ["This plan has no stop. The rules normally require two dry compounds."]
    if wet(season, rd, lap):
        warn.append("Cars were on wet-weather tyres on this lap. The simulator only knows dry races, so do not trust this result.")
    return dict(kind="simulated", code=code, lap=lap, total=total, laps_to_go=total - lap, stop_window=[lap + 1, total - 1] if lap < total - 1 else None, position=int(d["order"][lap - 1, car]), draws=DRAWS, plans=out, gap_to_leader=traces, warnings=warn, seen_in_training=season <= 2024,
                assumptions=["Pace, noise, passing, cautions and stopping habits are fitted to 2023 and 2024.", "One average tyre wear rate, measured in 2023 and 2024. Compounds are not modelled. Wet races are flagged for 2025 and 2026 only, because earlier tyre records are missing.", "Rivals follow their usual habits. They do not react to your stop."])


@router.get("/{season}/{rd}")
def what_if(season: Annotated[int, Path(ge=2023, le=2026)], rd: Annotated[int, Path(ge=1, le=40)], lap: int = Query(ge=1), code: str = Query(pattern="^[A-Z]{3}$"), stops: str = Query("", pattern=r"^(\d{1,4}(,\d{1,4}){0,9})?$")):
    return run(season, rd, lap, code, tuple(sorted({int(s) for s in stops.split(",") if s})))
