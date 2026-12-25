"""What the replay may show of each car at a lap: laps completed, pit visits and tyres."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from pitwall import routes_replay as r
from pitwall.api import DB, app, query, race_frames
from pitwall.config import RULE, STORE
from pitwall.features import DELAY, FEATURES, race_arrays

web = TestClient(app)
real = pytest.mark.skipif(not DB.exists() or (STORE / "SYNTHETIC.txt").exists(), reason="needs the private race data")
nan = np.nan
stint = lambda start, compound, age=0: dict(lap_start=start, compound=compound, tyre_age_at_start=age)


def test_a_hand_made_race():
    """Laps of 100 s. B stops at the end of lap 2, C is lapped on lap 4 and stops after its own lap 3, D ends after lap 1."""
    end = np.array([[nan, 100, 200, 300, 400, 500, 600], [nan, 110, 212, 335, 437, 539, 641], [nan, 131, 262, 393, 550, nan, nan], [nan, 120, nan, nan, nan, nan, nan]])
    out = np.zeros((4, 7), bool)
    out[1, 3] = out[2, 4] = True
    first = end[0, 1:]
    f = r.facts(end, out, first[:5] + DELAY, [{}, {2: (21.5, 2.4)}, {}, {}], [[], [stint(1, "SOFT"), stint(2, "HARD")], [stint(1, "SOFT", 3), stint(4, "HARD", 1)], []], 6)
    assert f["done"] == [[1, 1, 0, 1], [2, 2, 1, 1], [3, 2, 2, 1], [4, 3, 3, 1], [5, 4, 3, 1]]
    assert f["down"] == [[0, 0, 0, 0]] * 5
    assert f["pits"][1] == [dict(after=2, known=4, lane=21.5, still=2.4)] and f["pits"][0] == f["pits"][3] == []
    assert f["pits"][2] == [dict(after=3, known=6, lane=None, still=None)]  # no picture before the flag has its out lap
    # the record says lap 2, but the out lap was lap 3, and the car had finished it when the leader was on lap 4
    assert f["tyres"][1] == [dict(start=1, known=0, compound="SOFT", age=0), dict(start=3, known=4, compound="HARD", age=0)]
    assert f["tyres"][2] == [dict(start=1, known=0, compound="SOFT", age=3), dict(start=4, known=6, compound="HARD", age=1)]
    lapped = np.array([[nan, 100, 200, 300, 400], [nan, 150, 310, 460, nan]])
    assert r.laps_down(lapped, r.completed(lapped, [130, 230, 330, 430])).tolist() == [[0, 0], [0, 0], [0, 1], [0, 1]]


def test_a_set_recorded_for_no_lap_is_dropped():
    out = np.zeros((1, 9), bool)
    out[0, 2] = True
    done = np.arange(1, 8)[:, None]
    assert [x["compound"] for x in r.tyres(done, 0, out, [stint(1, "SOFT"), stint(1, "HARD")], 8)] == ["SOFT", "HARD"]  # changed at the end of lap 1
    assert r.tyres(done, 0, np.zeros((1, 9), bool), [stint(1, "SOFT"), stint(4, "HARD"), stint(4, "MEDIUM")], 8)[1:] == [dict(start=4, known=4, compound="MEDIUM", age=0)]


def test_later_laps_cannot_change_what_was_known():
    rng = np.random.default_rng(3)
    for _ in range(40):
        cars, laps = 12, 60
        end = np.c_[np.full(cars, nan), np.cumsum(rng.uniform(80, 100, (cars, laps)) + 6 * rng.random((cars, 1)), 1)]
        end[rng.random(end.shape) < .01] = nan
        out = rng.random((cars, laps + 1)) < .05
        out[:, :2] = False
        sets = [[stint(1, "SOFT")] + [stint(int(k) - int(rng.random() < .2), "HARD", 1) for k in np.nonzero(out[i])[0]] for i in range(cars)]
        cut = np.nanmin(end[:, 1:], 0)[:-1] + DELAY
        full = r.facts(end, out, cut, [{}] * cars, sets, laps)
        for lap in (1, 7, 30, 50):
            done = np.array(full["done"][lap - 1])
            later = np.arange(laps + 1)[None] > done[:, None] + 1  # the lap under way has begun, nothing after it is known
            e, o = np.where(later | (end > cut[lap - 1]), np.where(rng.random(end.shape) < .5, nan, end + 7 + 40 * rng.random(end.shape)), end), np.where(later, rng.random(out.shape) < .3, out)
            s = [[x for x in sets[i] if x["lap_start"] <= done[i] + 1] + [stint(int(done[i]) + 9, "WET")] for i in range(cars)]
            other = r.facts(e, o, cut[:lap], [{}] * cars, s, laps)
            assert other["done"] == full["done"][:lap] and other["down"] == full["down"][:lap]
            seen = lambda rows, lap=lap: [[x for x in car if x["known"] <= lap] for car in rows]
            assert seen(other["pits"]) == seen(full["pits"])
            assert seen(other["tyres"]) == seen(full["tyres"])


@real
@pytest.mark.parametrize(("season", "rd"), [(2023, 6), (2024, 8), (2025, 1), (2025, 8), (2026, 6), (2026, 16)])
def test_facts_agree_with_the_race_they_come_from(season, rd):
    d, f = race_frames(season, rd), web.get(f"/api/v1/replay/{season}/{rd}").json()
    done, stops = np.array(f["done"]), d["X"][..., FEATURES.index("stops")].astype(int)
    assert f["codes"] == d["codes"] and done.shape == d["order"].shape and (np.diff(done, axis=0) >= 0).all()
    mine = np.array([[sum(p["known"] <= k for p in car) for car in f["pits"]] for k in range(1, len(done) + 1)])
    assert (mine == stops).all()  # the page counts the same stops as the forecasts
    key = int(query('SELECT session_key k FROM races WHERE season = ? AND "round" = ?', season, rd).k[0])
    end, _, out = race_arrays(query("SELECT * FROM laps WHERE session_key = ?", key), d["numbers"], either=RULE == "v7")
    for i, car in enumerate(f["tyres"]):
        assert [x["start"] for x in car] == sorted({x["start"] for x in car})
        for x in car[1:]:
            assert x["known"] == len(d["cut"]) + 1 or end[i, x["start"]] <= d["cut"][x["known"] - 1]  # never before its first lap was complete
    assert bool(query("SELECT count(*) n FROM stints WHERE session_key = ?", key).n[0]) == any(f["tyres"])
    assert not {"position", "points", "status", "winner", "results"} & set(f)


@real
def test_races_that_do_not_exist_are_refused():
    assert web.get("/api/v1/replay/2025/39").status_code == 404
    assert web.get("/api/v1/replay/2019/1").status_code == 422


def test_invented_races_of_any_length_have_facts(tmp_path):
    """The invented store has no lane times and cars that retire. It goes through the same code as the archive."""
    import json
    import os
    import subprocess
    import sys

    from pitwall.config import ROOT
    env = dict(os.environ, PITWALL_STORE=str(tmp_path), PYTHONWARNINGS="ignore")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_synthetic.py"), str(tmp_path)], cwd=ROOT, env=env, check=True, capture_output=True, timeout=300)  # noqa: S603 - our own script
    code = "import json\nfrom fastapi.testclient import TestClient\nfrom pitwall.api import app\nc = TestClient(app)\nprint('JSON' + json.dumps([c.get(f'/api/v1/replay/2026/{k}').json() for k in range(1, 6)]))"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, check=True, capture_output=True, text=True, timeout=300).stdout  # noqa: S603
    for f, (laps, cars) in zip(json.loads(out.split("JSON", 1)[1]), ((90, 22), (100, 20), (150, 26), (44, 20), (51, 22))):
        assert np.array(f["done"]).shape == (laps - 1, cars) and all(p["known"] <= laps for car in f["pits"] for p in car)
        assert all(p["lane"] == 22. and p["still"] is None for car in f["pits"] for p in car)
