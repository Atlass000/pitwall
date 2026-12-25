"""The whole-race simulator. Most tests use made-up parameters and check logic only. The ones that name `archive` need the private data."""
import json
from dataclasses import replace

import numpy as np
import pytest

from pitwall.config import REPORTS
from pitwall.planner import Rules
from pitwall.sim import facts, full


@pytest.fixture
def p():
    return full.Parameters(pace=np.array([0., .2, .2, -.2, -.9, -.5, 0.]), pace_sd=.3, lap_sd=.5, trend=-.07, wear=.05, wear_sd=.4, start_step=.7, start_sd=2., start_trouble=.05, passing=(-2., 1.4), circuit_passing={"monaco": .3},
                           first_caution=.3, caution=.01, caution_retired=.3, circuit_caution={}, kinds=np.array([.5, .4, .1]), lengths=np.array([5., 2., 2.]), slow_lap=1.4, closed=.3, retire_first=.02, retire=.002, abandon=0.,
                           pit={}, pit_mean=22., pit_slow=15., pit_errors=np.array([-1., 0., 1., 6.]), react=np.array([.02, .1, .2, .25, .25]), plans=[("monaco", [[.5]] * 20), ("spa", [[.3, .65]] * 18)], lap_time={"monaco": 75.}, lap_time_mean=90.)


@pytest.fixture
def quiet(p):
    """No luck at all."""
    return replace(p, pace=np.zeros(7), pace_sd=0., lap_sd=0., wear=0., wear_sd=0., start_sd=0., start_trouble=0., first_caution=0., caution=0., caution_retired=0., retire_first=0., retire=0., pit_errors=np.zeros(1), react=np.zeros(5))


def field(cars=20):
    return np.arange(cars), np.linspace(.9, .1, cars)[:, None].repeat(4, 1)


@pytest.mark.parametrize("cars", (18, 20, 22, 26))
@pytest.mark.parametrize("laps", (1, 2, 44, 78, 150))
def test_every_race_goes_the_distance_and_ranks_every_car(p, laps, cars):
    r = full.run(full.Race(p, *field(cars), laps, "monaco", 60, 3, limit=None))
    assert r.lap == laps and (r.last == laps).all() and set(r.why) == {full.FLAG}
    assert (np.sort(r.places(), 1) == np.arange(1, cars + 1)).all()


def test_a_stopped_race_ends_where_it_was_stopped_and_pays_fewer_points(p):
    r = full.run(full.Race(p, *field(), 78, "monaco", 100, 3, stop_after=51))
    assert (r.last == 51).all() and set(r.why) == {full.SHORTENED}
    assert r.points().max() == 19  # 51 of 78 laps is less than three quarters
    assert full.run(full.Race(p, *field(), 78, "monaco", 20, 3, stop_after=1)).points().max() == 0
    assert full.run(full.Race(p, *field(), 78, "monaco", 20, 3, stop_after=60)).points().max() == 25


def test_the_two_hour_limit_adds_one_last_lap(quiet):
    r = full.run(full.Race(replace(quiet, trend=0.), *field(), 78, None, 5, 0, lap_time=100.))
    assert (r.last == 73).all() and set(r.why) == {full.TIME}  # 7,200 s are over at the end of lap 72
    assert (full.run(full.Race(quiet, *field(), 78, None, 5, 0, lap_time=75.)).last == 78).all()


def test_an_abandoned_race_counts_the_lap_before(p):
    r = full.run(full.Race(replace(p, abandon=1., kinds=np.array([0., 0., 1.])), *field(), 60, None, 300, 1))
    cut = r.why == full.SHORTENED
    assert cut.any() and (r.last[cut] < 60).all() and (r.last[~cut] == 60).all()


def test_the_same_seed_repeats_and_another_does_not(p):
    a, b, c = (full.run(full.Race(p, *field(), 60, None, 50, s)).places() for s in (4, 4, 5))
    np.testing.assert_array_equal(a, b)
    assert (a != c).any()


def test_a_strategy_changes_no_luck(p):
    """Two plans for one car meet the same cautions, retirements and lengths."""
    a, b = (full.run(full.Race(p, *field(), 60, None, 200, 8), {4: plan}) for plan in ([(20, 2)], [(35, 2), (50, 0)]))
    for name in ("cautions", "slow_laps", "last", "gone"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
    assert (a.places() != b.places()).any()


def test_nothing_happens_without_luck_or_pace_differences(quiet):
    r = full.run(full.Race(quiet, *field(), 50, "monaco", 5, 0))
    assert (r.places() == np.arange(1, 21)).all()


def test_a_stop_costs_its_time(quiet):
    q = replace(quiet, plans=[("x", [[.5]] * 20)])
    r = full.Race(q, np.array([0, 1]), np.zeros((2, 4)), 40, None, 3, 0, rules=Rules(kinds=1))
    r.plan[:] = 10 ** 6
    full.run(r, {0: [(10, 2)]})
    assert r.stops[:, 0].tolist() == [1, 1, 1]
    np.testing.assert_allclose(r.time[:, 0] - r.time[:, 1], 22 - .7, atol=1e-6)


def test_nobody_breaks_the_tyre_rules(p):
    for rules in (Rules(), Rules(sets=3), Rules(max_laps=25)):
        r = full.Race(replace(p, kinds=np.array([.5, .5, 0.])), *field(), 57, None, 200, 2, rules=rules)
        while r.on.any():
            r.begin().finish()
            assert (r.age[r.running] <= (rules.max_laps or 99)).all()
        assert (full.COUNT[r.used] >= 2)[r.running].all() and (r.sets >= rules.sets)[r.running].all()


def test_no_stop_on_the_last_lap(p):
    r = full.run(full.Race(p, *field(), 30, None, 50, 2, trace=True), {3: lambda r, c: np.full(r.n, 1)})
    assert not r.trace[-1]["pits"].any() and r.trace[-2]["pits"][:, 3].any()


def test_a_retired_car_stands_last_and_gets_no_points(p):
    r = full.run(full.Race(replace(p, retire=.05), *field(), 40, None, 100, 2))
    place, points = r.places(), r.points()
    for n in range(100):
        out = ~r.running[n]
        assert not out.any() or out.all() or place[n][out].min() > place[n][~out].max()
        assert points[n][out].sum() == 0
    assert (points.sum(1)[r.running.sum(1) >= 10] == 101).all()


def test_a_safety_car_closes_the_field_and_a_virtual_one_does_not(quiet):
    gaps = {}
    for j, kind in enumerate(("SC", "VSC")):
        k = np.zeros(3)
        k[j] = 1
        r = full.Race(replace(quiet, kinds=k, first_caution=1., lengths=np.array([1e9, 1e9, 2.]), start_step=3.), *field(), 12, None, 4, 0)
        r.plan[:] = 10 ** 6
        for _ in range(6):
            r.begin().finish()
        gaps[kind] = (r.time.max(1) - r.time.min(1)).mean()
    assert gaps["SC"] < 25 < 55 < gaps["VSC"]


def test_rain_brings_the_field_onto_wet_tyres_and_back(p):
    r = full.Race(p, *field(), 50, None, 60, 1, weather=[(1, 0), (15, 1), (35, 0)])
    seen = {}
    while r.on.any():
        r.begin().finish()
        seen[r.lap] = (r.tyre[r.running] >= 3).mean()
    assert seen[10] == 0 and seen[25] > .95 and seen[45] < .05


def test_red_flag_changes_tyres_for_free(quiet):
    r = full.Race(replace(quiet, first_caution=1., kinds=np.array([0., 0., 1.])), *field(), 20, None, 4, 0)
    r.plan[:] = 10 ** 6
    before = r.begin().finish().time.copy()
    r.begin()
    assert (r.kind == full.RED).all()
    r.finish()
    assert (r.sets == 2).all() and (r.stops == 0).all() and (r.time.max(1) - r.time.min(1) <= before.max()).all()


def test_an_imagined_future_does_not_know_the_real_one(p):
    r = full.Race(p, *field(), 50, None, 40, 6)
    for _ in range(10):
        r.begin().finish()
    r.begin()
    twin = r.imagine(99, 3)
    np.testing.assert_array_equal(twin.time, np.repeat(r.time, 3, 0))
    assert (twin.plan != np.repeat(r.plan, 3, 0)).any() and (twin.wear != np.repeat(r.wear, 3, 0)).any()
    # Nothing hidden in the real race may change what is imagined.
    other = r.copy()
    other.seed, other.luck = 12345, np.random.default_rng(1)
    other.plan[:] = 17
    other.wear[:] = 3.
    np.testing.assert_array_equal(full.run(other.imagine(99)).places(), full.run(r.imagine(99)).places())
    full.run(twin)
    assert r.lap == 11


def test_overtakes_are_counted_without_stops_and_cautions():
    pos = np.array([[0, 1, 2], [1, 0, 2], [1, 2, 0], [2, 1, 0]])
    calm, run = np.zeros(4, bool), np.ones((4, 3), bool)
    pits = np.zeros((4, 3), bool)
    assert facts.overtakes(pos, pits, calm, run) == 1 + 3 + 1
    assert facts.overtakes(pos, pits, np.array([0, 0, 1, 0], bool), run) == 1
    pits[2, 1] = True
    assert facts.overtakes(pos, pits, calm, run) == 1  # car 1 is left out for a lap on each side of its stop


def test_runs():
    assert facts.runs([0, 1, 1, 0, 1]) == [(1, 2), (4, 4)]


def test_every_parameter_says_where_it_comes_from():
    from dataclasses import fields
    assert {f.name for f in fields(full.Parameters)} - {"races", "counts"} == set(full.SOURCE)
    assert {v[0] for v in full.SOURCE.values()} <= {"measured", "estimated", "assumed"}


def test_parameters_ignore_later_races():
    pytest.importorskip("lightgbm")
    try:
        F = facts.archive()
    except Exception:
        pytest.skip("needs the private archive")
    import copy

    from pitwall.sim import full_study
    changed = copy.deepcopy(F)
    for f in changed[20:]:
        f["final"], f["pace"], f["stops"], f["plans"] = f["final"][::-1], f["pace"] * 5, f["stops"] + 4, [[(.1, False)]] * f["cars"]
    a, b = (full.fit(x[:20]) for x in (F, changed))
    np.testing.assert_array_equal(a.pace, b.pace)
    r, q = (full.run(full_study.setup(f, a, 50)).places() for f in (F[20], changed[20]))
    np.testing.assert_array_equal(r, q)


def test_published_lengths():
    r = json.loads((REPORTS / "twin_v7.json").read_text())["lengths"]
    assert all(x["shortest"] == x["longest"] == x["laps"] for x in r["no_limit"]) and {78, 150} <= {x["laps"] for x in r["no_limit"]}


def test_the_endpoint_answers_from_the_grid_alone():
    from fastapi.testclient import TestClient

    from pitwall import api, routes_sim
    if not api.DB.exists():
        pytest.skip("needs the private archive")
    c = TestClient(api.app)
    r = c.get("/api/v1/simulator/whole/2025/8?stops=26,52&code=VER").json()
    assert r["laps"] == 78 and r["kind"] == "simulated" and len(r["cars"]) == 20 and len(r["plans"]) == 2
    assert sum(x["win"] for x in r["cars"]) == pytest.approx(1) and r["race"]["laps"]["high"] == 78
    assert {x["kind"] for x in r["parameters"]} == {"measured", "estimated", "assumed"}
    wet = c.get("/api/v1/simulator/whole/2025/8?weather=1:dry,20:wet&stop_after=60").json()
    assert wet["race"]["laps"]["middle"] == 60
    for bad in ("weather=99:wet", "weather=1:snow", "stop_after=78", "stops=78&code=VER", "stops=20", "code=ZZZ"):
        assert c.get(f"/api/v1/simulator/whole/2025/8?{bad}").status_code == 422
    assert c.get("/api/v1/simulator/2025/8?lap=60&code=VER").status_code == 200  # the older question still works
    assert routes_sim.WHOLE == 2000


def test_a_better_result_helps_the_title():
    from pitwall import api
    if not api.DB.exists():
        pytest.skip("needs the private archive")
    r = json.loads((REPORTS / "twin_v7.json").read_text())["title"]
    for season in r:
        for d in season["drivers"]:
            t = [c["title"] for c in d["cases"] if c["title"] is not None]
            assert all(a >= b - .02 for a, b in zip(t, t[1:])) and sum(c["chance"] for c in d["cases"]) == pytest.approx(1)


def test_a_simulated_race_enters_the_season():
    from pitwall import api, season
    if not api.DB.exists():
        pytest.skip("needs the private archive")
    plain = {d["code"]: d["title"] for d in season.simulate(2025, 17, draws=500, remaining=6)["drivers"]}
    pushed = {d["code"]: d["title"] for d in season.simulate(2025, 17, draws=500, remaining=6, gains={"VER": np.full(500, 200.)})["drivers"]}
    assert pushed["VER"] > plain["VER"] + .5
