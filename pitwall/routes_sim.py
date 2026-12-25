"""What-if races: the rest of a real race, simulated from the state at any lap."""
import json

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from .checks import Code, Round, Season
from .config import MODELS, REPORTS, load_model
from .features import FEATURES
from .limits import costly, remembered, shared
from .planner import rules_for
from .sim import full
from .sim.race import simulate

router = APIRouter(prefix="/api/v1/simulator", tags=["simulator"])
DRAWS = 600


@shared(1)
def parameters():
    if not (MODELS / "simulator.pkl").exists():
        raise HTTPException(503, "The simulator is not fitted. Run: python -m pitwall.sim.study save")
    return load_model("simulator.pkl")


@shared(1)
def agent():
    return load_model("pit_agent.pkl") if (MODELS / "pit_agent.pkl").exists() else None


@router.get("/report")
@remembered(1)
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


@shared(256)  # about 5 kB each. Enough for every step of a slider and back
def run(season, rd, lap, code, stops):
    from .api import car_state, race_frames
    d = race_frames(season, rd)
    row, car = car_state(d, lap, code)
    circuit, total = d["circuit"], row["distance"]
    X, alive = d["X"][lap - 1], d["alive"][lap - 1]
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


# ---------------------------------------------------------------- the whole race, from the grid
WHOLE = 2000


@shared(1)
def whole_parameters():
    if not (MODELS / "full_race.pkl").exists():
        raise HTTPException(503, "The whole-race simulator is not fitted. Run: python -m pitwall.sim.full_study save")
    return load_model("full_race.pkl")


@router.get("/whole/report")
@remembered(1)
def whole_report():
    return {n: json.loads((REPORTS / f"{n}_v7.json").read_text()) if (REPORTS / f"{n}_v7.json").exists() else None for n in ("twin", "rl")}


@shared(64)
def whole(season, rd, seed, weather, stop_after, code, stops):
    """Uses the grid, the form before the race and the distance known at lights out. Nothing from the race itself."""
    from .api import race_frames
    d, p = race_frames(season, rd), whole_parameters()
    laps, X = d["timeline"]["at_start"], d["X"][0]
    grid, form = np.argsort(np.argsort(X[:, FEATURES.index("grid")])), X[:, [FEATURES.index(n) for n in ("form_driver", "form_team", "form_grid", "form_missing")]].astype(float)
    if stop_after is not None and not 0 < stop_after < laps:
        raise HTTPException(422, f"The race can be stopped after lap 1 to {laps - 1}.")
    if any(not 0 < k < laps for k, _ in weather):
        raise HTTPException(422, f"The weather can change on lap 1 to {laps - 1}.")
    if any(not 0 < k < laps for k in stops):
        raise HTTPException(422, f"Stops must fall between lap 1 and lap {laps - 1}.")
    if (stops and not code) or (code and code not in d["codes"]):
        raise HTTPException(422, f"Name a car that started this race: {', '.join(sorted(d['codes']))}.")
    args = dict(laps=laps, circuit=d["circuit"], draws=WHOLE, seed=seed, rules=rules_for(season, d["circuit"], ()), weather=list(weather) or None, stop_after=stop_after)
    runs = {"Usual habits of teams": full.run(full.Race(p, grid, form, **args))}
    if stops:
        # Alternating medium and hard meets the rule of two compounds. The luck is the same in both runs.
        runs["Your plan"] = full.run(full.Race(p, grid, form, **args), {d["codes"].index(code): [(k, 2 - i % 2) for i, k in enumerate(stops)]})
    s = full.summary(runs["Usual habits of teams"])
    cars = [dict(code=c, grid=int(grid[i]) + 1, win=float(s["win"][i]), podium=float(s["podium"][i]), points=float(s["points"][i]), place=float(s["place"][i]), low=int(s["low"][i]), high=int(s["high"][i])) for i, c in enumerate(d["codes"])]
    middle = lambda v: dict(zip(("low", "middle", "high"), (round(float(x), 1) for x in np.percentile(v, [10, 50, 90]))))
    plans = [dict(name=n, **summary(r.places(), d["codes"].index(code))) for n, r in runs.items()] if code else []
    return dict(kind="simulated", season=season, round=rd, laps=laps, draws=WHOLE, seed=seed, cars=sorted(cars, key=lambda c: c["place"]), plans=plans,
                race=dict(retired=middle(s["retired"]), slow_laps=middle(s["slow"]), stops_per_car=middle(s["stops"]), margin_s=middle(s["margin"][np.isfinite(s["margin"])]), laps=middle(s["laps"])), ended=s["ended"], seen_in_training=season <= 2024,
                parameters=full.described(p), assumptions=["Generic cars. Pace comes from the grid and from form, not from a model of a team's car.", "Rain, its cost and how fast teams react are assumed, not fitted.", "Rivals follow the stop laps of real races and do not react to your plan.",
                                                           "Do not read it as a better forecast than the grid. See docs/SIMULATOR.md for its scores."])


@router.get("/whole/{season}/{rd}", dependencies=[costly])
def whole_race(season: Season, rd: Round, seed: int = Query(1, ge=0, le=10 ** 6), weather: str = Query("", pattern=r"^(\d{1,4}:(dry|wet|heavy)(,\d{1,4}:(dry|wet|heavy))*)?$", max_length=200), stop_after: int | None = None, code: Code | None = None,
               stops: str = Query("", pattern=r"^(\d{1,4}(,\d{1,4})*)?$", max_length=400)):
    """`weather` lists changes, for example 1:dry,20:wet. Empty: rain is not modelled."""
    sky = tuple((int(k), ("dry", "wet", "heavy").index(v)) for k, v in (x.split(":") for x in weather.split(",") if x))
    return whole(season, rd, seed, sky, stop_after, code, tuple(sorted({int(s) for s in stops.split(",") if s})))


@router.get("/{season}/{rd}", dependencies=[costly])
def what_if(season: Season, rd: Round, lap: int, code: Code, stops: str = Query("", pattern=r"^(\d{1,4}(,\d{1,4})*)?$", max_length=400)):
    return run(season, rd, lap, code, tuple(sorted({int(s) for s in stops.split(",") if s})))
