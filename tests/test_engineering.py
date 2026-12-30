"""Analytic and conservation checks for pitwall.engineering. No test compares against a tuned number."""
import json
import math
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pitwall import engineering as eng
from pitwall.engineering import energy, race, track, vehicle

CARS = {"2025": vehicle.CAR_2025, "2026": vehicle.CAR_2026}


@pytest.fixture(scope="module")
def albert():
    return track.load("albert_park")


@pytest.fixture(scope="module")
def solved(albert):
    return {(era, session, s): energy.solve(albert, car, s, energy.limits(era, "albert_park", session))
            for era, car in CARS.items() for session in ("qualifying", "race")
            for s in ("none", "greedy", "optimal")}


# ---- track

def test_track_length_and_shape(albert):
    assert abs(albert.length / 5278 - 1) < 0.02
    assert len(albert.s) <= 600
    assert albert.provenance["rescaled_to_official"] is False
    assert np.sum(albert.kappa) * albert.ds == pytest.approx(-2 * math.pi, rel=0.01)  # clockwise, closed
    gap = np.hypot(np.diff(albert.x, append=albert.x[0]), np.diff(albert.y, append=albert.y[0]))
    assert gap == pytest.approx(albert.ds, rel=0.02)


def test_curvature_of_known_circle_and_oval():
    a = np.linspace(0, 2 * np.pi, 90, endpoint=False)
    c = track.from_line("c", 50 * np.cos(a), 50 * np.sin(a), n=200)
    assert c.length == pytest.approx(100 * math.pi, rel=1e-3)
    assert c.kappa == pytest.approx(1 / 50, rel=1e-3)
    o = track.oval(800, 50)
    assert np.sum(o.kappa) * o.ds == pytest.approx(2 * math.pi, rel=0.02)


# ---- vehicle

def test_corner_speed_without_aero_or_load_sensitivity():
    car = replace(vehicle.CAR_2025, cl_a=0.0, mu_load=0.0)
    assert vehicle.corner_speed(car, 1 / 80) == pytest.approx(math.sqrt(car.mu * 9.81 * 80))


def test_corner_speed_balances_force_with_aero():
    car = vehicle.CAR_2025
    for radius in (20, 60, 100):
        v = float(vehicle.corner_speed(car, 1 / radius))
        load = car.mass * 9.81 + 0.5 * car.rho * car.cl_a * v * v
        assert car.mass * v * v / radius == pytest.approx(float(vehicle.friction(car, load / 4)) * load)


def test_circle_lap_never_exceeds_corner_speed():
    t = track.circle(60)
    r = vehicle.simulate(t)
    vmax = float(vehicle.corner_speed(vehicle.CAR_2025, 1 / 60))
    assert r["v"].max() <= vmax + 1e-9
    assert r["v"].mean() > 0.97 * vmax          # drag uses a little of the friction ellipse


def test_top_speed_is_power_over_drag():
    car = replace(vehicle.CAR_2025, crr=0.0)
    exact = (2 * car.ice_kw * 1e3 * car.driveline / (car.rho * car.cd_a)) ** (1 / 3)
    assert vehicle.top_speed(car) == pytest.approx(exact)
    r = vehicle.simulate(track.oval(9000, 80, 600), car)
    assert r["v"].max() == pytest.approx(exact, rel=0.005)
    assert r["v"].max() <= exact * 1.0005


def test_combined_grip_stays_inside_ellipse(albert, solved):
    for (era, _, _), r in solved.items():
        car, k = CARS[era], np.abs(albert.kappa)
        load = car.mass * 9.81 + 0.5 * car.rho * car.cl_a * r["v"] ** 2
        assert (car.mass * r["v"] ** 2 * k <= vehicle.friction(car, load / 4) * load * (1 + 1e-9)).all()


def test_grid_convergence():
    laps = [vehicle.lap_time(track.synthetic(3, n=n)) for n in (300, 600, 1200)]
    assert abs(laps[1] - laps[2]) < abs(laps[0] - laps[2])
    assert laps[1] == pytest.approx(laps[2], rel=0.01)


def test_tyre_and_bicycle():
    peak = math.radians(8.5)
    a = np.linspace(-0.4, 0.4, 801)
    f = vehicle.pacejka_fy(a, 4000, 1.6)
    assert f == pytest.approx(-f[::-1])
    assert f.max() == pytest.approx(6400, rel=1e-4)
    assert a[f.argmax()] == pytest.approx(peak, abs=0.002)
    car = vehicle.CAR_2025
    b = vehicle.bicycle(car, 60, 25)
    assert b["front"]["fy_n"] + b["rear"]["fy_n"] == pytest.approx(car.mass * 25)
    down = 0.5 * car.rho * car.cl_a * 3600
    assert b["front"]["load_n"] + b["rear"]["load_n"] == pytest.approx(car.mass * 9.81 + down)
    moment = car.mass * 25 * car.h
    assert b["lateral_transfer_n"] * car.track_width == pytest.approx(moment)
    # Load sensitivity plus transfer costs grip against the point mass.
    assert b["front"]["fy_max_n"] + b["rear"]["fy_max_n"] < \
        float(vehicle.friction(car, (car.mass * 9.81 + down) / 4)) * (car.mass * 9.81 + down)
    with pytest.raises(ValueError):
        vehicle.bicycle(car, 20, 40)


# ---- energy

def test_regulation_taper():
    f = energy.deploy_limit_kw
    assert [f(v) for v in (100, 290, 300, 340, 345, 360)] == [350, 350, 300, 100, 0, 0]
    assert f(337.5, mode="overtake") == 350 and f(355, mode="overtake") == 0
    assert f(200, mode="race_sector") == 250 and f(320, mode="race_sector") == 200


@pytest.mark.parametrize("era", ["2025", "2026"])
@pytest.mark.parametrize("session", ["qualifying", "race"])
def test_energy_accounting_and_limits(solved, era, session):
    lim = energy.limits(era, "albert_park", session)
    for s in ("none", "greedy", "optimal"):
        r = solved[era, session, s]
        b = r["balance"]
        assert abs(b["wheel_residual"]) < 0.001 * b["engine_shaft"]
        assert abs(b["store_residual"]) < 1e-6
        assert abs(b["store_drift"]) <= 0.0031            # charge neutral to 3 kJ
        # 100 J = 0.0025 % of the store: the step's speed is still converging when the store runs empty.
        assert r["soc"].min() >= -100 and r["soc"].max() <= lim.swing_j + 100
        assert b["recharge_dc"] <= lim.recharge_j / 1e6 + 1e-6
        v = track.load("albert_park").ds / r["dt"]
        cap = np.array([lim.deploy_dc(u) for u in v])
        assert (r["dc_w"] <= cap + 1500).all()            # 1.5 kW: taper read before the step converges
        assert (-r["dc_w"] <= max(lim.harvest_dc, lim.clip_dc) + 1500).all()
        if "ers" in r:
            assert r["ers"].drawn <= lim.deploy_es_j + 1


def test_strategy_order(solved):
    for era in CARS:
        for session in ("qualifying", "race"):
            none, greedy, best = (solved[era, session, s]["lap_time"] for s in ("none", "greedy", "optimal"))
            assert best < greedy < none
            assert not solved[era, session, "optimal"].get("fell_back")


def test_more_recharge_is_never_slower(solved):
    assert solved["2026", "race", "optimal"]["lap_time"] < solved["2026", "qualifying", "optimal"]["lap_time"]


def test_optimum_resists_local_changes(albert):
    """Random block changes, charged at the energy price, must not find a much better lap."""
    car, lim = vehicle.CAR_2026, energy.limits("2026", "albert_park", "qualifying")
    best = energy.optimise(albert, car, lim)
    rng = np.random.default_rng(0)
    for _ in range(300):
        plan = best["plan"].copy()
        plan[(rng.integers(600) + np.arange(rng.integers(1, 40))) % 600] += rng.choice([-1, -.3, .3, 1])
        r = energy._run(albert, car, lim, np.clip(plan, -1, 1))
        assert r["lap_time"] - best["price"] * r["drift"] > best["score"] - 0.05


def test_sensitivity_signs(albert):
    for era, car in CARS.items():
        lim = energy.limits(era, "albert_park")
        for s in ("none", "optimal"):
            d = {k: v["value"] for k, v in energy.lap_sensitivities(albert, car, s, lim).items()}
            assert d["mass"] > 0 and d["cd_a"] > 0
            assert d["cl_a"] < 0 and d["mu"] < 0 and d["ice_kw"] < 0


def test_lap_time_monotonic(albert):
    base = vehicle.CAR_2025
    for name, values, sign in (("mass", (700, 800, 900), 1), ("cd_a", (1, 1.3, 1.6), 1), ("mu", (1.4, 1.6, 1.8), -1),
                               ("cl_a", (3, 4, 5), -1), ("ice_kw", (400, 500, 600), -1)):
        laps = [vehicle.lap_time(albert, replace(base, **{name: v})) for v in values]
        assert (np.diff(laps) * sign > 0).all()


# ---- entry point

def test_lap_api():
    start = time.process_time()
    r = eng.lap({"era": "2026", "deploy": "optimal", "sensitivities": True})
    assert time.process_time() - start < 10  # guards against a runaway loop, not a speed target
    json.dumps(r, allow_nan=False)
    assert len({len(r[k]) for k in ("s", "x", "y", "speed_kmh", "soc_mj", "deploy_kw")}) == 1
    assert set(r["sensitivities"]) == set(vehicle.STEPS)
    assert {p["kind"] for p in r["provenance"]["parameters"]} <= {"regulation", "published", "assumed"}
    assert all(p["source"] for p in r["provenance"]["parameters"])


@pytest.mark.parametrize("bad", [{"mass_kg": 10}, {"mu": float("nan")}, {"era": "1999"}, {"track": "../x"},
                                 {"strategy": "magic"}, {"wings": 3}, {"cl_a": "4"}, {"sensitivities": 1}])
def test_lap_rejects(bad):
    with pytest.raises(ValueError):
        eng.lap(bad)


def test_lap_survives_the_corners_of_its_bounds():
    rng = np.random.default_rng(5)
    for _ in range(12):
        p = {k: float(rng.choice(b)) for k, b in eng.BOUNDS.items()}
        for era in CARS:
            r = eng.lap({**p, "era": era, "points": 60})
            assert math.isfinite(r["lap_time_s"]) and min(r["speed_kmh"]) > 0
            assert -1e-4 <= min(r["soc_mj"]) and max(r["soc_mj"]) <= 4.0001
            assert abs(r["energy_mj"]["wheel_residual"]) < 0.01 * r["energy_mj"]["engine_shaft"]


# ---- four-wheel limits and tyre slip

def test_four_wheel_limits_reduce_to_the_point_mass():
    """With the mass on the road and constant friction, load transfer has no effect: mu g sideways, mu g plus drag when braking."""
    car = replace(vehicle.CAR_2025, h=0.0, mu_load=0.0, mu_long=1.0, cl_a=0.0)
    e = vehicle.envelope(car, np.array([10., 60.]))
    assert e["lateral"] == pytest.approx(car.mu * 9.81)
    assert e["brake"] == pytest.approx(car.mu * 9.81)
    assert e["drive"] == pytest.approx(car.mu * 9.81 * car.a / car.wheelbase)


def test_load_transfer_balances_moments_and_costs_grip():
    car, v = vehicle.CAR_2025, np.array([50.])
    e = vehicle.envelope(car, v)
    low = vehicle.envelope(replace(car, h=1e-9), v)
    assert e["lateral"] < low["lateral"]
    # Both axles must carry their share of the side force with the transfer that this force causes.
    ay, share = e["lateral"][0], (car.wheelbase - car.a) / car.wheelbase
    grip = [float(vehicle.axle_grip(car, e[n][0], roll * car.mass * ay * car.h / car.track_width)) for n, roll in (("front_n", car.roll_front), ("rear_n", 1 - car.roll_front))]
    need = car.mass * ay * share, car.mass * ay * (1 - share)
    assert min(g / n for g, n in zip(grip, need)) == pytest.approx(1)
    # Braking moves m a h / L forward: solve the two axles by hand and compare.
    drag = .5 * car.rho * car.cd_a * 2500 + car.crr * (e["front_n"][0] + e["rear_n"][0])
    t = (e["brake"][0] * car.mass + drag) * car.h / car.wheelbase
    hand = car.mu_long * (vehicle.axle_grip(car, e["front_n"][0] + t) + vehicle.axle_grip(car, e["rear_n"][0] - t))
    assert e["brake"][0] * car.mass == pytest.approx(float(hand), rel=1e-9)
    assert e["brake_rear"][0] < share                     # the front does more under braking


def test_axle_grip_is_the_sum_of_two_wheels():
    car = vehicle.CAR_2025
    for load, move in ((8000, 0), (8000, 1500), (12000, 3000)):
        wheels = np.array([load / 2 - move, load / 2 + move])
        assert vehicle.axle_grip(car, load, move) == pytest.approx(float(np.sum(vehicle.friction(car, wheels) * wheels)))


def test_slip_inverts_the_magic_formula():
    for use in (0.05, 0.4, 0.8, 0.99, 1.0):
        slip = vehicle.slip_norm(use) * math.radians(8.5)
        assert float(vehicle.pacejka_fy(slip, 4000, 1.6)) == pytest.approx(use * 6400, rel=1e-6)


# ---- the estimated line

def test_racing_line_stays_in_its_road_and_opens_corners():
    line = track.outline("monaco", half_width=0.0)
    for width in (1.5, 3.0):
        best = track.outline("monaco", half_width=width)
        assert best.provenance["furthest_m"] <= width + 0.01
        assert np.sum(best.kappa ** 2) * best.ds < np.sum(line.kappa ** 2) * line.ds
    assert abs(np.sum(best.kappa) * best.ds) == pytest.approx(2 * math.pi, rel=0.01)
    assert "estimated" in best.provenance["line"]


def test_racing_line_of_a_circle_uses_the_outside():
    """The flattest circle inside a ring is the outer edge."""
    a = np.arange(600) * 2 * np.pi / 600
    ring = track.from_line("ring", 100 * np.cos(a), 100 * np.sin(a), n=600)
    assert 1 / track.racing_line(ring, 4.0).kappa == pytest.approx(104, rel=3e-3)  # 0.1 m of ripple from resampling


# ---- a whole race

@pytest.fixture(scope="module")
def monaco():
    return {era: race.run("monaco", era) for era in CARS}


def test_distance_follows_the_fia_rule():
    assert race.laps_for("monaco") == 78
    assert race.laps_for("albert_park") == 58 and race.laps_for("spa") == 44


def test_monaco_runs_78_laps_inside_every_limit(monaco):
    for era, r in monaco.items():
        assert r["finished"] and [x["lap"] for x in r["laps"]] == list(range(1, 79))
        c = race.checks(r)
        assert c["ok"], (era, c)
        assert c["lap_residual_j"] < 1e-3 and c["store_residual_j"] < 1e-3
        assert 0 < r["laps"][-1]["fuel_kg"] < 3            # near the 1 kg reserve that was planned
        fuel = [x["fuel_kg"] for x in r["laps"]]
        assert all(a > b for a, b in zip(fuel, fuel[1:]))


@pytest.mark.parametrize("laps", [1, 44, 90, 100, 150])
def test_any_distance(laps):
    r = race.run("monaco", "2026", laps)
    assert len(r["laps"]) == laps and race.checks(r)["ok"]


def test_no_numerical_drift():
    """Weightless fuel and lasting tyres: once warm, a lap 100 laps later must take the same time."""
    r = race.run("monaco", "2025", 150, fuel_kg=20., fuel_mj=1e9, wear_grip=0.0, trace=False)
    assert abs(r["laps"][149]["time_s"] - r["laps"][49]["time_s"]) < 1e-6


def test_energy_of_a_lap_from_the_other_side(monaco):
    """Fuel energy times efficiency is engine work, and drag work equals the integral over the stored speeds."""
    for era, r in monaco.items():
        x, body, line = r["laps"][-1], r["body"], r["line"]
        assert x["fuel_mj"] * body.engine_eff == pytest.approx(x["engine_mj"], rel=1e-6)
        v = r["traces"][78][:, 0]
        mid = (v + np.roll(v, -1)) / 2
        car = r["car"]
        assert np.sum(.5 * car.rho * car.cd_a * mid ** 2) * line.ds / 1e6 == pytest.approx(x["drag_mj"], rel=2e-3)
        assert np.sum(line.ds / mid) == pytest.approx(x["time_s"], rel=2e-3)


def test_fuel_can_run_out():
    r = race.run("monaco", "2025", 10, fuel_kg=5.)
    assert not r["finished"] and "ran out on lap 5" in r["why"] and len(r["laps"]) == 4


def test_a_stop_renews_the_tyres():
    r = race.run("monaco", "2025", 30, stops=(15,))
    t = [x["time_s"] for x in r["laps"]]
    assert r["laps"][14]["stop"] and t[14] - t[13] > r["body"].pit_loss
    assert r["laps"][15]["grip_rear"] > r["laps"][13]["grip_rear"]
    assert race.checks(r)["ok"]
    with pytest.raises(ValueError):
        race.run("monaco", "2025", 30, stops=(30,))


def test_heat_step_is_exact():
    """Constant power: T = T_end + (T0 - T_end) exp(-t/tau). One long step equals many short ones, and no cooling gives E / C."""
    end, tau = 25 + 40e3 / 200, 15e3 / 200
    assert race.heat(80, 40e3, 200, 25, 15e3, 60) == pytest.approx(end + (80 - end) * math.exp(-60 / tau))
    t = 80
    for _ in range(60):
        t = race.heat(t, 40e3, 200, 25, 15e3, 1)
    assert t == pytest.approx(race.heat(80, 40e3, 200, 25, 15e3, 60))
    assert race.heat(300, 1e6, 1e-6, 25, 6440, 2) == pytest.approx(300 + 2e6 / 6440, rel=1e-6)


def test_wear_curve_has_the_measured_shape(monaco):
    """docs/TYRES.md: 1.36 % after 22 laps and 1.95 % after 40. The two constants were set to this, so it only guards them."""
    old = monaco["2025"]
    never = race.run("monaco", "2025", fuel_kg=old["fuel_start_kg"], wear_grip=0.0, trace=False)
    loss = [100 * (old["laps"][k]["time_s"] / never["laps"][k]["time_s"] - 1) for k in (8, 22, 40)]
    assert loss == pytest.approx([.55, 1.36, 1.95], abs=.25)


def test_monaco_2026_curve_and_active_aero(monaco):
    f = energy.deploy_limit_kw
    assert [f(v, mode="rev1") for v in (100, 200, 270, 300, 330)] == pytest.approx([350, 350, 105, 0, 0])
    assert [f(v, mode="rev1_overtake") for v in (200, 299.999, 310)] == pytest.approx([350, 150, 0], abs=.01)
    assert monaco["2026"]["lim"].mode == "rev1" and monaco["2026"]["zones"] is None
    wings = race.run("monza", "2026", 3, trace=False)
    shut = race.run("monza", "2026", 3, trace=False, straight_cd=1.0, straight_cl=1.0)
    assert wings["zones"].any()
    assert max(x["top_kmh"] for x in wings["laps"]) > max(x["top_kmh"] for x in shut["laps"])


def test_race_endpoint():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from pitwall import routes_physics
    app = FastAPI()
    app.include_router(routes_physics.router)
    client, url = TestClient(app), "/api/v1/engineering/race"
    d = client.get(url, params=dict(circuit="monaco", era="2026", laps=5, stops="2")).json()
    assert d["kind"] == "simulated" and d["lap"] == [1, 2, 3, 4, 5] and d["checks"]["ok"]
    assert all(len(v) == 5 for v in d["columns"].values()) and d["limitations"] and d["line"]["kind"] == "estimated"
    assert all(p["source"] for p in d["body"] + d["car"])
    for bad in (dict(laps=0), dict(laps=201), dict(stops="1;2"), dict(laps=5, stops="5"), dict(era="1999"), dict(half_width=9)):
        assert client.get(url, params=bad).status_code == 422, bad
    assert client.get(url, params=dict(circuit="atlantis")).status_code == 404
    assert client.get(url + "/options").json()["max_laps"] == 200
