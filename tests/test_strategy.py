"""Forecast and advice. Synthetic states test the logic at every length, real races test that nothing looks ahead."""
import inspect
import itertools
import json

import numpy as np
import pandas as pd
import pytest

from pitwall import horizon, planner, tyres, undercut
from pitwall.config import REPORTS, STORE
from pitwall.features import FEATURES
from pitwall.strategy import DRY

I = {n: i for i, n in enumerate(FEATURES)}
real = pytest.mark.skipif(not (STORE / "pitwall.duckdb").exists() or (STORE / "SYNTHETIC.txt").exists(), reason="needs the private race data")
LENGTHS = (44, 51, 57, 66, 78, 90, 100, 150)
COSTS = planner.Costs((-.06, -.3, .1, .08, .055, .036), 85., 22., 14., .025)


def snapshots(total, cars, seed=0):
    """Random but consistent states for every forecast lap."""
    rng, T = np.random.default_rng(seed), total - 1
    X = np.zeros((T, cars, len(FEATURES)), np.float32)
    k = np.arange(1, total)[:, None]
    X[..., I["pos"]] = np.arange(cars)
    X[..., I["gap"]] = np.cumsum(rng.uniform(.3, 4, cars))
    X[..., I["gap_ahead"]] = X[..., I["gap_behind"]] = 2
    X[..., I["laps_left"]], X[..., I["progress"]] = total - k, k / total
    stop = rng.integers(5, total - 5, cars)
    X[..., I["stops"]] = k > stop
    X[..., I["since_stop"]] = np.where(k > stop, k - stop, k)
    alive = np.ones((T, cars), bool)
    return dict(X=X, alive=alive, total=total, circuit="monaco", teams=[f"t{i // 2}" for i in range(cars)], numbers=list(range(1, cars + 1)))


@pytest.mark.parametrize("total", LENGTHS)
@pytest.mark.parametrize("cars", (20, 22, 26))
def test_every_length_field_and_lap_gives_a_proper_forecast(total, cars):
    from pitwall.config import load_model
    d = snapshots(total, cars, total + cars)
    p = load_model("stop_horizon.pkl").predict(d)
    assert p.shape == (total - 1, cars, len(horizon.HORIZONS)) and np.isfinite(p).all()
    assert (p >= 0).all() and (p < 1).all() and (np.diff(p, axis=-1) >= 0).all()
    assert (p[-1] == 0).all() and (p[-2] > 0).all()  # one lap to go: no stop. Two to go: one chance left
    assert (horizon.room(d) == np.arange(total - 2, -1, -1)).all()


@pytest.mark.parametrize("total", LENGTHS)
def test_no_plan_stops_on_the_last_lap_from_any_lap(total):
    rng = np.random.default_rng(total)
    for lap in range(0, total):
        tyre, age, rules = DRY[lap % 3], int(rng.integers(0, lap + 2)), (planner.Rules(), planner.Rules(sets=3), planner.Rules(max_laps=max(25, total // 2)))[lap % 3]
        for n, (cost, plan) in planner.fixed(lap, total, COSTS, rules, tyre, age, [tyre], slow=bool(lap % 5 == 0), most=3).items():
            assert len(plan) == n and planner.legal(plan, lap, total, rules, tyre, age, [tyre])
            assert planner.expected(plan, lap, total, COSTS, tyre, age, bool(lap % 5 == 0)) == pytest.approx(cost)
        if lap in (0, 1, total // 2, total - 3, total - 2, total - 1):
            out = planner.advise(lap, total, COSTS, rules, tyre, age, [tyre], draws=50)
            stops = [s["lap"] for p in out["plans"] for s in p["stops"]] + [w["lap"] for w in out["window"]] + [c[k] for c in out["if_caution"] for k in ("first", "last")]
            assert all(lap < s < total for s in stops)
            if lap == total - 1:
                assert out["step"] is None and "One racing lap" in out["no_window"] and not stops
    with pytest.raises(ValueError, match="no racing lap"):
        planner.advise(total, total, COSTS, planner.Rules(), "HARD", 3, ["HARD"])


@pytest.mark.parametrize("seed", (20, 26))
def test_a_reacting_driver_keeps_the_rules(seed):
    """Played through random cautions, the reacting driver always meets the two-compound rule and never uses the last lap."""
    for total in (44, 78, 150):
        _, act = planner.solve(1, total, COSTS, planner.Rules(), 1)
        assert max(k for k, a in act.items() if (a >= 0).any()) == total - 1 and (act[total] == -1).all()
        races = planner.luck(1, total, COSTS, 200, np.random.default_rng(seed))
        cost, stops = planner.play(act, races, 1, total, COSTS, "MEDIUM", 1, ["MEDIUM"], 1, planner.Rules())
        assert (stops >= 1).all() and cost.max() < planner.NEVER


def test_the_recursion_finds_what_trying_everything_finds():
    rng = np.random.default_rng(0)
    for _ in range(25):
        costs = planner.Costs(tuple(rng.normal([0, -.4, .3, .12, .07, .04], [.01, .3, .3, .1, .05, .05])), 90., float(rng.uniform(1, 8)), 3., 0.)
        rules, total = planner.Rules(int(rng.integers(1, 3)), int(rng.integers(1, 4)), (None, 6)[rng.integers(2)]), int(rng.integers(5, 12))
        lap, tyre, age = int(rng.integers(0, total)), DRY[rng.integers(3)], int(rng.integers(0, 5))
        best = {}
        for n in range(3):
            for laps in itertools.combinations(range(lap + 1, total), n):
                for c in itertools.product(DRY, repeat=n):
                    q = list(zip(laps, c))
                    if planner.legal(q, lap, total, rules, tyre, age, [tyre]):
                        best[n] = min(best.get(n, np.inf), planner.quiet_cost(q, lap, total, costs, tyre, age))
        found = planner.fixed(lap, total, costs, rules, tyre, age, [tyre], most=2)
        assert set(found) == set(best)
        for n in best:
            assert found[n][0] == pytest.approx(best[n], abs=1e-6)


def test_the_expected_cost_is_what_random_races_cost():
    rng = np.random.default_rng(1)
    value, act = planner.solve(1, 78, COSTS, planner.Rules(), 1)
    races = planner.luck(1, 78, COSTS, 20000, rng)
    mean = planner.play(act, races, 1, 78, COSTS, "MEDIUM", 1, ["MEDIUM"], 1, planner.Rules())[0].mean()
    assert mean == pytest.approx(value[2][0, 1, 1, 2, 0], abs=.4)
    plan = min(planner.fixed(1, 78, COSTS, planner.Rules(), "MEDIUM", 1, ["MEDIUM"]).values())
    assert plan[0] >= value[2][0, 1, 1, 2, 0]  # being allowed to react never hurts


def test_rules_and_reasons():
    out = planner.advise(76, 78, COSTS, planner.Rules(), "MEDIUM", 40, ["MEDIUM"])
    assert out["step"]["stop"] and out["step"]["forced"] and [s["lap"] for s in out["plans"][0]["stops"]] == [77]
    assert planner.advise(77, 78, COSTS, planner.Rules(), "MEDIUM", 40, ["MEDIUM"])["impossible"]
    assert "than the stop costs" in planner.advise(72, 78, COSTS, planner.Rules(), "MEDIUM", 20, ["MEDIUM", "HARD"])["no_window"]
    assert planner.rules_for(2025, "monaco", ["HARD"]).sets == 3 and planner.rules_for(2026, "monaco", ["HARD"]).sets == 1
    assert planner.rules_for(2025, "losail", ["HARD"]).max_laps == 25 and planner.rules_for(2026, "spa", ["WET", "SOFT"]).kinds == 1
    free = planner.free_change(30, 78, COSTS, planner.Rules(), "MEDIUM", 25, ["MEDIUM"])
    assert free["compound"] and free["gain_s"] > COSTS.stop / 2  # a red flag gives the stop away


def test_forecast_and_advice_do_not_know_each_other():
    """The planner never asks what teams usually do, and the forecast never asks what is best."""
    assert "horizon" not in inspect.getsource(planner).split('"""', 2)[2] and "planner" not in inspect.getsource(horizon).split('"""', 2)[2]


def test_answers_handle_the_flag_and_retirements():
    laps = pd.DataFrame([dict(driver_number=c, lap_number=k, date_start=pd.Timestamp("2024-01-01", tz="UTC") + pd.Timedelta(seconds=90 * (k - 1) + c), lap_duration=90., is_pit_out_lap=(c, k) in ((1, 5), (2, 4)))
                         for c, n in ((1, 12), (2, 7), (3, 6)) for k in range(1, n + 1)])
    d = dict(X=np.zeros((11, 3, len(FEATURES))), cut=90. * np.arange(1, 12) + 31, numbers=[1, 2, 3], dnf=np.array([False, True, True]))
    w = horizon.within(horizon.answers(d, laps))
    assert w[2, 0].tolist() == [1, 1, 1, 1, 1] and w[5, 0].tolist() == [0, 0, 0, 0, 0]  # stop at the end of lap 4, then on to the flag
    assert w[1, 1].tolist() == [1, 1, 1, 1, 1]  # a stop before the retirement still counts
    assert w[3, 2, 0] == 0 and np.isnan(w[3, 2, 3:]).all()  # out after lap 6, so five laps ahead is unknown
    assert horizon.within(horizon.answers(d, laps), retired_as_no=True)[3, 2].tolist() == [0] * 5


def test_life_with_censoring_finds_a_known_rate():
    rng = np.random.default_rng(0)
    real_end, flag = rng.exponential(20, 6000), rng.integers(10, 50, 6000)
    d = pd.DataFrame(dict(length=np.ceil(np.minimum(real_end, flag)), ended=real_end < flag, total=60, compound="HARD"))
    s = tyres.Life(share=True).fit(d).stay(5, 60, 20)
    assert s[0] == 1 and (np.diff(s) < 0).all() and s[14] == pytest.approx(np.exp(-14 / 20), abs=.04)
    r = tyres.remaining(tyres.Life(share=True).fit(d), 5, 60, 4)
    assert r["high"] is None and r["to_the_flag"] > .8  # four laps to go: most likely on until the flag


def test_first_stop_gain_and_rejoin():
    end = np.cumsum(np.full((2, 21), 90.), 1) + np.array([[0.], [2.]])
    end[1, 10:] += 20  # the car behind stops at the end of lap 10 on much older tyres
    end[1, 11:] -= 1.5
    end[0, 11:] += 20
    out = np.zeros((2, 22), bool)
    out[1, 11] = out[0, 12] = True
    p = undercut.pairs(dict(key=1, season=2024, round=1, circuit="x", cars=[1, 2], end=end, out=out, slow=np.zeros(24, bool), teams=["a", "b"]))
    assert len(p) == 1 and p[0]["from_behind"] and p[0]["wait"] == 1 and p[0]["before"] == pytest.approx(-2) and p[0]["gain"] == pytest.approx(1.5)
    assert undercut.rejoin([0, 5, 18, 30], 2., 20., 90.) == (4, pytest.approx(4))


def test_published_scores():
    r = json.loads((REPORTS / "strategy_v7.json").read_text())
    assert r["forecast"]["chosen"] == "trees_per_horizon" and r["forecast"]["last_lap"]["chance_given"] == 0
    assert all(v["vs_table"]["high"] < 0 for v in r["forecast"]["folds"]["quality"].values())
    assert r["advice"]["advice_against_half_distance"]["low"] < 0 < r["advice"]["advice_against_half_distance"]["high"]  # not proven better than a simple habit
    assert r["rules"]["monaco_2025"]["fewest_sets_of_a_classified_car"] == 3 and r["rules"]["losail_2025"]["longest_life"] == 25


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from pitwall.api import app
    return TestClient(app)


@real
def test_plan_endpoint_on_real_laps(client):
    get = lambda s, r, lap, code: client.get(f"/api/v1/plan/{s}/{r}?lap={lap}&code={code}")
    a = get(2025, 8, 40, "NOR").json()
    assert a["forecast"]["kind"] == "predicted" and a["advice"]["kind"] == "simulated" and a["total"] == 78 and a["advice"]["rules"]["sets"] == 3
    last = get(2025, 8, 77, "NOR").json()
    assert all(w["chance"] == 0 for w in last["forecast"]["within"]) and last["advice"]["step"] is None and last["advice"]["plans"][0]["stops"] == []
    assert get(2025, 8, 78, "NOR").status_code == 422 and get(2025, 8, 40, "XXX").status_code == 404
    assert "wet-weather" in get(2025, 1, 20, "NOR").json()["advice"]["refused"] and "no tyre records" in get(2024, 8, 40, "LEC").json()["advice"]["refused"]

    red = get(2026, 13, 3, "NOR").json()["advice"]  # the race is stopped here, so the plans start on the free set
    assert red["red_flag"]["compound"] == "HARD" and red["red_flag"]["gain_s"] > 0 and [] in [p["stops"] for p in red["plans"]]  # the free set already meets the two-compound rule


@real
@pytest.mark.parametrize("season, rd, lap, code", ((2026, 9, 14, "ANT"), (2025, 8, 40, "NOR"), (2026, 11, 40, "RUS")))
def test_the_future_cannot_change_the_plan(client, monkeypatch, season, rd, lap, code):
    """Rewrite every lap, message, weather record and stint after the cut. The whole answer must stay the same."""
    from pitwall import api, routes_strategy
    routes_strategy.build.cache_clear()
    before, plain = routes_strategy.build(season, rd, lap, code), api.query
    d = api.race_frames(season, rd)
    cut = d["start"] + pd.Timedelta(seconds=float(d["cut"][lap - 1]))

    def altered(sql, *args):
        f = plain(sql, *args)
        if "FROM laps" in sql and "date_start" in f:
            late = pd.to_datetime(f.date_start, utc=True) > cut
            f.loc[late, "lap_duration"] = f.loc[late, "lap_duration"] * 1.5
            f.loc[late, "date_start"] += (f.loc[late, "date_start"] - cut) * .5
            f.loc[late, "is_pit_out_lap"] = True
        if "FROM race_control" in sql or "FROM neutral" in sql:
            f = f[pd.to_datetime(f.iloc[:, 0 if "race_control" in sql else 1], utc=True) <= cut]
        if "FROM stints" in sql and "lap_end" in f:
            f["lap_end"] = np.where(f.lap_end >= lap, 99, f.lap_end)
        return f
    monkeypatch.setattr(api, "query", altered)
    api.race_frames.cache_clear()
    routes_strategy.build.cache_clear()
    try:
        after = routes_strategy.build(season, rd, lap, code)
    finally:
        monkeypatch.undo()
        api.race_frames.cache_clear()
        routes_strategy.build.cache_clear()
    assert after == before
