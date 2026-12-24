"""Lap simulation and hybrid energy model. `lap(params)` is the JSON entry point for the web API."""
from __future__ import annotations

import math
from dataclasses import replace

from ..config import InputError
from . import energy, vehicle
from . import track as _track

# Fastest dry race laps on this layout in the local OpenF1 data. Never used to set a parameter.
REFERENCES = {
    ("albert_park", "2025"): dict(lap_time_s=79.813, what="Fastest lap, 2024 Australian GP race (car 16, no rain "
                                  "recorded), OpenF1 session 9488. 2024 car, same power unit rules"),
    ("albert_park", "2026"): dict(lap_time_s=82.091, what="Fastest lap, 2026 Australian GP race (car 3, no rain "
                                  "recorded), OpenF1 session 11234"),
}
BOUNDS = dict(mass_kg=(600., 1000.), cl_a=(1., 7.), cd_a=(.4, 2.5), mu=(.8, 2.5), ice_kw=(200., 800.))
_FIELD = dict(mass_kg="mass", cl_a="cl_a", cd_a="cd_a", mu="mu", ice_kw="ice_kw")
CHOICES = dict(era=("2025", "2026"), strategy=("optimal", "greedy", "none"),
               session=("qualifying", "race", "practice"))
DEFAULTS = dict(track="albert_park", era="2026", strategy="optimal", session="qualifying",
                sensitivities=False, points=300)

LIMITATIONS = [
    "Quasi-steady point mass: no transients, gears, tyre temperature or wear, wind, gradient or banking.",
    "The driven line is the GPS reference line, not an optimised racing line, and it is 0.9 % short of 5278 m.",
    "2025 aerodynamic values are published for a pre-2014 car; 2026 values are assumed from FIA percentages.",
    "Active aerodynamics, overtake mode, 2026 power ramp-rate rules and race sector limits are not simulated.",
    "Not validated: the absolute lap time is off by several seconds. Use differences, with care.",
]


def _number(params, name, low, high):
    value = params[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise InputError(f"{name} must be a finite number")
    if not low <= value <= high:
        raise InputError(f"{name} must be between {low:g} and {high:g}")
    return value


def schema() -> dict:
    """Accepted parameters, bounds and per-era defaults, for building a form."""
    cars = {"2025": vehicle.CAR_2025, "2026": vehicle.CAR_2026}
    return dict(tracks=_track.available(), choices={k: list(v) for k, v in CHOICES.items()},
                bounds={k: list(v) for k, v in BOUNDS.items()}, defaults=dict(DEFAULTS),
                car_defaults={e: {k: getattr(c, f) for k, f in _FIELD.items()} for e, c in cars.items()})


def lap(params: dict | None = None) -> dict:
    """Simulate one charge-neutral flying lap. Every input is optional; raises ValueError if invalid.

    track, era ('2025'|'2026'), strategy ('optimal'|'greedy'|'none', alias 'deploy'), session (sets the
    2026 recharge limit), mass_kg, cl_a, cd_a, mu, ice_kw, sensitivities (bool), points (50-600).
    """
    p = dict(params or {})
    if "deploy" in p:
        p.setdefault("strategy", p.pop("deploy"))
        p.pop("deploy", None)
    p = {k: v for k, v in p.items() if v is not None}
    unknown = set(p) - set(DEFAULTS) - set(BOUNDS)
    if unknown:
        raise InputError(f"unknown parameters: {sorted(map(str, unknown))}")
    p = {**DEFAULTS, **p}
    p["era"] = str(p["era"])
    for name, allowed in CHOICES.items():
        if p[name] not in allowed:
            raise InputError(f"{name} must be one of {list(allowed)}")
    if not isinstance(p["sensitivities"], bool):
        raise InputError("sensitivities must be true or false")
    points = int(_number(p, "points", 50, _track.MAX_POINTS))
    era = p["era"]
    car = vehicle.CAR_2026 if era == "2026" else vehicle.CAR_2025
    car = replace(car, **{_FIELD[k]: float(_number(p, k, *b)) for k, b in BOUNDS.items() if k in p})
    line = _track.load(str(p["track"]))
    lim = energy.limits(era, line.name, p["session"])
    r = energy.solve(line, car, p["strategy"], lim)

    n = len(line.s)
    pick = [k * n // min(points, n) for k in range(min(points, n))]
    col = lambda a, digits: [round(float(a[i]), digits) + 0.0 for i in pick]
    ref = REFERENCES.get((line.name, era))
    used = {k: getattr(car, f) for k, f in _FIELD.items()}
    out = dict(
        kind="simulated",
        inputs=dict(track=line.name, era=era, strategy=p["strategy"], session=p["session"], **used),
        lap_time_s=round(float(r["lap_time"]), 3),
        track_length_m=round(line.length, 1),
        s=col(line.s, 1), x=col(line.x, 1), y=col(line.y, 1),
        speed_kmh=col(r["v"] * 3.6, 1), soc_mj=col(r["soc"] / 1e6, 4), deploy_kw=col(r["dc_w"] / 1e3, 1),
        max_speed_kmh=round(float(r["v"].max()) * 3.6, 1), min_speed_kmh=round(float(r["v"].min()) * 3.6, 1),
        energy_mj={k: round(v, 4) + 0.0 for k, v in r["balance"].items()},
        sensitivities=None, reference=None,
        provenance=dict(
            units="s, x, y in m; deploy_kw is MGU-K DC power, positive when driving, negative when charging; "
                  "soc_mj is charge above the lowest point of the lap",
            parameters=car.table(),
            assumed_energy=dict(store_one_way_efficiency=lim.es_eff, mguk_efficiency=lim.k_eff,
                                rear_brake_share=lim.rear_brake, mguh_kw=lim.mguh_w / 1e3),
            regulations=[s for s in energy.SOURCES if s["era"] == era],
            track=line.provenance, limitations=LIMITATIONS),
    )
    if ref:
        out["reference"] = dict(ref, model_minus_real_s=round(out["lap_time_s"] - ref["lap_time_s"], 3),
                                note="Comparison only, not a validation: fuel, tyres and energy use of the real lap "
                                     "are unknown.")
    if p["sensitivities"]:
        sens = energy.lap_sensitivities(line, car, p["strategy"], lim, r)
        out["sensitivities"] = {k: dict(value=round(v["value"], 5), unit=v["unit"], step=v["step"])
                                for k, v in sens.items()}
    return out
