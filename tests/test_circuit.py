import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from pitwall import circuit, history
from pitwall.api import DB, app
from pitwall.config import ROOT
from pitwall.features import NOMINAL

TOLERANCE = .01  # of the official length
C = circuit.outlines()["circuits"]
web = TestClient(app)
timed = pytest.mark.skipif(not DB.exists(), reason="database not built")


# ---- outlines
def test_every_circuit_has_an_outline():
    assert set(C) == set(NOMINAL)


@pytest.mark.parametrize("name", sorted(C))
def test_outline_is_closed_even_and_the_right_length(name):
    s = C[name]
    x, y = np.array(s["x"]), np.array(s["y"])
    step = np.hypot(np.diff(np.r_[x, x[0]]), np.diff(np.r_[y, y[0]]))  # the last one closes the loop
    assert len(x) == len(y) and 9 < step.min() and step.max() < 13
    for _, official in s["official_m"]:
        assert s["length_m"] == pytest.approx(official, rel=TOLERANCE)
        assert circuit.length(x, y) == pytest.approx(official, rel=TOLERANCE)


def test_points_run_in_the_direction_of_travel():
    for name, s in C.items():
        x, y = np.array(s["x"]), np.array(s["y"])
        area = np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)
        assert s["direction"] == ("anticlockwise" if area > 0 else "clockwise"), name
    assert C["marina_bay"]["reversed"] and sum(s["reversed"] for s in C.values()) == 1
    assert [n for n, s in C.items() if s["line"]["moved_m"]] == ["monaco"]


@pytest.mark.skipif(not history.DB.exists(), reason="history not built")
def test_official_lengths_match_f1db():
    races = history.table("races")
    known = {round(1000 * v) for v in races[races.year >= 2023].course_length}
    assert {m for s in C.values() for _, m in s["official_m"]} == known


def test_licence_notice_is_shipped():
    source = circuit.outlines()["source"]
    notice = (ROOT / source["notice"]).read_text(encoding="utf8")
    assert "Copyright (c) 2019-2025 Tomislav Bacinger" in notice and "Permission is hereby granted, free of charge" in notice and 'THE SOFTWARE IS PROVIDED "AS IS"' in notice
    assert source["commit"] in (ROOT / "docs" / "DATA_LICENSES.md").read_text(encoding="utf8")


# ---- positions
def test_positions_on_a_hand_made_race():
    """Laps of 100 s. B is 25 s behind, C loses 10 s a lap, D stops after lap 2, E is lapped, F has no time for lap 2."""
    nan = np.nan
    end = np.array([[nan, 100, 200, 300, 400], [nan, 125, 225, 325, 425], [nan, 110, 220, 330, 440], [nan, 130, 230, nan, nan], [nan, 160, 320, 480, nan], [nan, 150, nan, 350, 450]])
    first, behind, gap, parked = circuit.positions(end, 4)
    assert first.tolist() == [100, 200, 300, 400]
    assert behind[:, 0].tolist() == [0, 0, 0, 0] and gap[:, 0].tolist() == [0, 0, 0, 0]
    assert behind[:, 1] == pytest.approx([.25] * 4) and gap[:, 1] == pytest.approx([25] * 4)
    assert behind[:, 2] == pytest.approx([.1, .2, .3, .4])
    assert behind[:2, 3] == pytest.approx([.3, .3]) and np.isnan(behind[2:, 3]).all()
    assert behind[2, 4] == pytest.approx(1.2) and np.isnan(gap[2, 4])  # it ends lap 2, one lap down, 20 s later
    assert behind[1, 5] == pytest.approx(.5) and np.isnan(gap[1, 5])   # bridged by its next time
    assert not parked[:, :4].any()
    # half way through lap 3 the first car has done 2.5 laps and B a quarter less
    assert circuit.progress(first, behind, 250)[:2] == pytest.approx([2.5, 2.25])


def test_a_parked_car_waits_where_it_was_last_timed_and_never_reverses():
    end = np.array([[np.nan, 100, 200, 300, 400, 500], [np.nan, 110, 480, 580, np.nan, np.nan]])
    first, behind, _, parked = circuit.positions(end, 5)
    assert behind[:, 1] == pytest.approx([.1, 1, 2, 2.8, 2.8]) and parked[1:3, 1].all() and not parked[3, 1]
    assert (np.diff(behind[:, 1]) <= 1).all()


def test_fit_and_height_recover_a_known_track():
    x, y = np.array(C["albert_park"]["x"]), np.array(C["albert_park"]["y"])
    a = .03
    moved = np.c_[x * np.cos(a) - y * np.sin(a) + 150, x * np.sin(a) + y * np.cos(a) - 80]
    where, away = circuit.align(moved, x, y)
    assert away.max() < 2
    n = len(x)
    off = (where - np.arange(n) + n / 2) % n - n / 2
    assert np.abs(off).max() < 1
    true = 5 + 5 * np.sin(np.arange(n) / n * 2 * np.pi)
    z = circuit.profile(where, true, n)
    assert z.min() == 0 and np.abs(z - true).max() < .3


# ---- API
def test_outline_endpoints_need_no_timing_data():
    listed = web.get("/api/v1/circuit").json()
    assert len(listed["circuits"]) == len(NOMINAL) and listed["source"]["licence"] == "MIT"
    s = web.get("/api/v1/circuit/shape/spa").json()
    assert s["kind"] == "estimated" and s["height"] is None and len(s["x"]) == len(s["y"])
    assert web.get("/api/v1/circuit/shape/nurburgring").status_code == 404
    for bad in ("SPA", "a" * 30, "spa.json", "%2e%2e%2fconfig"):
        assert web.get(f"/api/v1/circuit/shape/{bad}").status_code in (404, 422), bad


def test_car_endpoint_checks_its_input():
    for bad in ("2022/1", "2027/1", "2025/0", "2025/41", "2025/x"):
        assert web.get(f"/api/v1/circuit/cars/{bad}").status_code == 422, bad


@pytest.mark.skipif(DB.exists(), reason="timing data present")
def test_cars_without_timing_data_say_why():
    r = web.get("/api/v1/circuit/cars/2025/1")
    assert r.status_code == 503 and "licence" in r.json()["detail"]
    assert web.get("/api/v1/circuit/shape/albert_park").json()["height"] is None


@timed
def test_real_races_place_the_cars():
    assert web.get("/api/v1/circuit/cars/2025/40").status_code == 404
    d = web.get("/api/v1/circuit/cars/2025/1").json()
    b, gap = np.array(d["behind"], float), np.array(d["gap"], float)
    assert len(b) == d["distance"] == len(d["cuts"]) and b.shape[1] == len(d["cars"])
    assert (np.nanmin(b, axis=1) == 0).all() and (np.nan_to_num(np.diff(b, axis=0)) <= 1.0001).all()
    for row, g in zip(b, gap):  # a longer gap is never placed ahead
        on = np.isfinite(g) & (row < .999)
        assert (np.diff(row[on][np.argsort(g[on], kind="stable")]) >= -1e-4).all()
    json.dumps(d, allow_nan=False)


@timed
def test_recorded_positions_agree_with_the_outline():
    h = web.get("/api/v1/circuit/shape/albert_park").json()["height"]
    assert h["kind"] == "measured" and h["fit_m"] < circuit.MAX_RMS and abs(h["line_m"]) < 15 and 1 < h["range_m"] < 5
    assert len(h["z"]) == len(C["albert_park"]["x"]) and min(h["z"]) == 0
    check = web.get("/api/v1/circuit/cars/2025/1").json()["check"]
    assert check["half_m"] < check["most_m"] < 400
