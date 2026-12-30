"""Race length, race state and the last lap, on real races and on synthetic ones up to 150 laps."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from pitwall import state as s
from pitwall.config import STORE

ROOT = Path(__file__).resolve().parent.parent
real = pytest.mark.skipif(not (STORE / "pitwall.duckdb").exists() or (STORE / "SYNTHETIC.txt").exists(), reason="needs the private race data")
LENGTHS = (44, 50, 58, 60, 70, 71, 72, 78, 90, 100, 150)


def row(t, lap):
    return t["rows"][lap]


@pytest.mark.parametrize("laps", LENGTHS)
def test_every_distance_ends_on_its_own_last_lap(laps):
    t = s.timeline(80. * np.arange(1, laps + 1), [], laps, True)
    assert [r["lap"] for r in t["rows"]] == list(range(laps + 1))
    assert row(t, 0)["state"] == "PRE_RACE" and row(t, laps - 1)["state"] == "FINAL_LAP" and row(t, laps)["state"] == "FINISHED"
    assert row(t, laps - 1)["laps_to_go"] == 1 and row(t, laps)["laps_to_go"] == 0
    assert s.snapshot_limits(t["rows"]) == (1, laps - 1)
    assert sum(r["forecast"] for r in t["rows"]) == laps - 1


def test_a_running_race_has_no_flag():
    t = s.timeline(80. * np.arange(1, 31), [], 78, finished=False)
    assert len(t["rows"]) == 31 and row(t, 30) == dict(lap=30, at=2430., state="RACING", distance=78, laps_to_go=48, forecast=True)


def test_a_shortened_race_is_not_announced_early():
    """53 laps were planned and 51 were run. Nothing before the flag may say so."""
    short, full = (s.timeline(80. * np.arange(1, n + 1), [], 53, True) for n in (51, 53))
    assert short["rows"][:51] == full["rows"][:51]
    assert row(short, 51)["state"] == "FINISHED" and row(short, 51)["distance"] == 51


def test_an_extra_formation_lap_shortens_the_race_before_it_starts():
    t = s.timeline(80. * np.arange(1, 69), [(-389, "Other", "EXTRA FORMATION LAP"), (-192, "Other", "EXTRA FORMATION LAP")], 70, True)
    assert t["scheduled"] == 70 and t["at_start"] == 68 and row(t, 67)["state"] == "FINAL_LAP"
    after = s.timeline(80. * np.arange(1, 71), [(1978, "Other", "EXTRA FORMATION LAP")], 70, True)
    assert after["at_start"] == 70  # an extra lap after a restart takes nothing off


def test_red_flag_restart_and_repeated_messages():
    laps = np.r_[80. * np.arange(1, 11), 2800 + 80. * np.arange(1, 11)]
    m = [(700, "SafetyCar", "SAFETY CAR DEPLOYED"), (820, "SessionStatus", "SESSION ABORTED"), (820, "Other", "RED FLAG - RACE SUSPENDED"), (821, "Flag", "RED FLAG"), (2700, "Other", "RACE WILL RESUME AT 17:12"), (2790, "SessionStatus", "SESSION STARTED")]
    t = s.timeline(laps, m, 20, True)
    assert [e["state"] for e in t["transitions"]] == ["RACING", "SAFETY_CAR", "RED_FLAG", "SUSPENDED", "RESTARTING", "RACING", "FINAL_LAP", "FINISHED"]
    assert not t["rejected"] and row(t, 10)["state"] == "SUSPENDED" and row(t, 11)["state"] == "RACING"


def test_a_safety_car_on_the_last_lap_stays_on_show():
    t = s.timeline(80. * np.arange(1, 21), [(1450, "SafetyCar", "SAFETY CAR DEPLOYED")], 20, True)
    assert row(t, 19)["state"] == "SAFETY_CAR" and row(t, 19)["laps_to_go"] == 1 and row(t, 20)["state"] == "FINISHED"


def test_forbidden_steps_are_recorded_and_not_taken():
    m = s.Machine()
    assert not m.to(s.State.CLASSIFIED, 0, "too early") and m.state == "PRE_RACE" and len(m.rejected) == 1
    for state in (s.State.RACING, s.State.FINISHED, s.State.CLASSIFIED):
        assert m.to(state, 1, "")
    assert not m.to(s.State.RACING, 2, "") and set(s.NEXT) == set(s.State)


def test_the_state_never_looks_ahead():
    """Removing or changing everything after a lap leaves the rows up to that lap as they were."""
    rng = np.random.default_rng(0)
    kinds = [("SafetyCar", "SAFETY CAR DEPLOYED"), ("SafetyCar", "SAFETY CAR IN THIS LAP"), ("SafetyCar", "VSC DEPLOYED"), ("SafetyCar", "VSC ENDING"), ("Other", "RED FLAG - RACE SUSPENDED"), ("SessionStatus", "SESSION STARTED")]
    for _ in range(60):
        first = np.cumsum(rng.uniform(70, 140, 78))
        messages = sorted((float(rng.uniform(5, first[-1])), *kinds[rng.integers(6)]) for _ in range(12))
        whole = s.timeline(first, messages, 78, True)
        for k in (1, 30, 77):
            moment = first[k - 1] + s.DELAY
            cut = s.timeline(first[:k], [m for m in messages if m[0] <= moment], 78, False)
            assert cut["rows"] == whole["rows"][:k + 1]


# ---------------------------------------------------------------- the real archive
@pytest.fixture(scope="module")
def web():
    from fastapi.testclient import TestClient

    from pitwall.api import app
    with TestClient(app) as c:
        yield lambda path, **q: c.get("/api/v1" + path, params=q)


@real
@pytest.mark.parametrize(("season", "rd", "cars"), [(2023, 6, 20), (2024, 8, 20), (2025, 8, 20), (2026, 6, 22)])
def test_monaco_has_78_laps(web, season, rd, cars):
    d, r = web(f"/races/{season}/{rd}").json(), web(f"/races/{season}/{rd}/result").json()
    t, laps = d["timeline"], d["laps"]
    assert laps == 78 and len(t["rows"]) == 79 and len(d["cuts"]) == len(d["order"]) == 77 and len(d["codes"]) == cars
    assert row(t, 77)["state"] == "FINAL_LAP" and row(t, 78)["state"] == "FINISHED" and row(t, 77)["laps_to_go"] == 1
    assert (np.diff(d["cuts"]) > 0).all()
    order, alive = np.array(d["order"]), np.array(d["alive"])
    assert (np.sort(order, 1) == np.arange(1, cars + 1)).all()
    late = {tuple(x) for x in d["untimed"]}
    gone = {(k + 1, d["codes"][i]) for k, i in zip(*np.nonzero(~alive[:-1] & alive[1:]))}
    assert gone <= late or season == 2026  # nobody returns, except a car that was late on lap 1 or parked under the red flag
    if d["forecast"]:
        win = np.array(d["forecast"]["win"])
        assert win.shape == (77, cars) and np.allclose(win.sum(1), 1, atol=2e-3)
        podium, points = (np.array(d["forecast"][h]) for h in ("podium", "points"))
        for p, mass in ((podium, 3), (points, 10)):
            assert np.allclose(p.sum(1), np.minimum(mass, alive.sum(1)), atol=2e-3)
        assert (win <= podium + 2e-4).all() and (podium <= points + 2e-4).all()
    # the classification agrees with the laps in the archive
    assert [x["position"] for x in r["results"]] == list(range(1, cars + 1))
    done = [x for x in r["results"] if x["classified"]]
    assert all(x["laps"] == x["timed_laps"] for x in done) and done[0]["laps"] == 78
    assert [x["code"] for x in sorted(done, key=lambda x: x["road"])] == [x["code"] for x in done] or r["changed"]


@real
def test_no_answer_before_the_flag_knows_the_result(web):
    """Places, points and status live in one endpoint, which the pages ask for only at the flag."""
    assert not {"winner", "team", "laps"} & set(web("/races").json()[0])
    d = web("/races/2025/8").json()
    assert set(d["entrants"][0]) == {"code", "driver", "constructor", "driver_number", "grid", "team_colour"}
    assert "results" not in d and [e["driver_number"] for e in d["entrants"]] == sorted(e["driver_number"] for e in d["entrants"])
    assert "position" not in web("/races/2025/8/before").json()["grid"][0]
    assert "actual" not in web("/simulator/2025/8", lap=77, code="NOR").json()
    assert "actual" not in web("/strategy", season=2025, rd=8, lap=30, code="NOR").json()
    assert web("/strategy", season=2025, rd=8, lap=30, code="NOR", reveal=True).json()["actual"]


@real
@pytest.mark.parametrize(("season", "rd"), [(2023, 6), (2024, 8), (2025, 8), (2026, 6)])
def test_the_last_lap_can_be_simulated_and_the_flag_cannot(web, season, rd):
    d = web(f"/races/{season}/{rd}").json()
    code = d["codes"][d["order"][76].index(1)]
    r = web(f"/simulator/{season}/{rd}", lap=77, code=code).json()
    assert r["laps_to_go"] == 1 and r["total"] == 78 and r["stop_window"] is None
    assert all(p["stops"] == 0 for p in r["plans"]) and all(len(g) == 1 for g in r["gap_to_leader"].values())
    assert web(f"/simulator/{season}/{rd}", lap=77, code=code, stops="78").status_code == 422
    assert web(f"/simulator/{season}/{rd}", lap=76, code=code, stops="77").json()["plans"][0]["stops"] > .9
    for lap in (78, 79, 500):
        assert web(f"/simulator/{season}/{rd}", lap=lap, code=code).status_code == 422
        assert web("/strategy", season=season, rd=rd, lap=lap, code=code).status_code == 422


@real
def test_every_race_in_the_archive_runs_to_its_flag(web):
    lengths = {}
    for r in web("/races").json():
        d = web(f"/races/{r['season']}/{r['round']}").json()
        t, n = d["timeline"], d["laps"]
        lengths[r["season"], r["round"]] = n, t["scheduled"], t["at_start"]
        assert len(t["rows"]) == n + 1 and len(d["cuts"]) == n - 1, r
        assert row(t, n)["state"] == "FINISHED" and not t["rejected"], (r, t["rejected"])
        assert not any(x["state"] in ("FINISHED", "CLASSIFIED") for x in t["rows"][:-1]), r
        track = web(f"/circuit/cars/{r['season']}/{r['round']}").json()
        assert len(track["cuts"]) == len(track["behind"]) == n, r
    assert min(v[0] for v in lengths.values()) == 44 and max(v[0] for v in lengths.values()) == 78
    short = {k: v for k, v in lengths.items() if v[0] != v[1]}
    assert short == {(2023, 14): (51, 53, 53), (2024, 21): (69, 71, 71), (2025, 1): (57, 58, 57), (2025, 11): (70, 71, 70), (2026, 5): (68, 70, 68), (2026, 16): (55, 56, 56)}


# ---------------------------------------------------------------- synthetic races through the whole stack
PROBE = """
import json, sys, time, warnings
warnings.simplefilter("ignore")
import numpy as np
from fastapi.testclient import TestClient
from pitwall.api import app
out = []
with TestClient(app) as c:
    get = lambda p, **q: c.get("/api/v1" + p, params=q)
    for r in get("/races").json():
        rd, begin = r["round"], time.perf_counter()
        d = get(f"/races/2026/{rd}").json()
        n, t = d["laps"], d["timeline"]["rows"]
        win = np.array(d["forecast"]["win"])
        code = d["codes"][d["order"][n - 2].index(1)]
        planned = d["timeline"]["scheduled"]
        sim = get(f"/simulator/2026/{rd}", lap=n - 1, code=code)
        early = get(f"/simulator/2026/{rd}", lap=2, code=code, stops=str(planned - 1))
        plan = get("/strategy", season=2026, rd=rd, lap=n - 1, code=code)
        track, res = get(f"/circuit/cars/2026/{rd}").json(), get(f"/races/2026/{rd}/result").json()
        out.append(dict(race=r["race"], laps=n, planned=planned, cars=len(d["codes"]), cuts=len(d["cuts"]), win=win.shape, mass=[float(win.sum(1).min()), float(win.sum(1).max())], finite=bool(np.isfinite(win).all()), states=[t[n - 1]["state"], t[n]["state"]],
            seen=sorted({x["state"] for x in t}), sim=sim.status_code, to_go=sim.json().get("laps_to_go"), early=early.status_code, trace=len(early.json()["gap_to_leader"]["Your plan"]), flag=get(f"/simulator/2026/{rd}", lap=n, code=code).status_code, plan=plan.status_code,
            track=len(track["behind"]), results=len(res["results"]), first=res["results"][0]["laps"], retired=sum(x["status"] == "Retired" for x in res["results"]), seconds=round(time.perf_counter() - begin, 2)))
print("JSON" + json.dumps(out))
"""


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    folder = tmp_path_factory.mktemp("synthetic")
    env = dict(os.environ, PITWALL_STORE=str(folder), PYTHONWARNINGS="ignore")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_synthetic.py"), str(folder)], cwd=ROOT, env=env, check=True, capture_output=True, text=True, timeout=300)  # noqa: S603 - our own script
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)  # noqa: S603
    assert r.returncode == 0, r.stderr[-3000:]
    return {(x["laps"], x["planned"]): x for x in json.loads(r.stdout.split("JSON", 1)[1])}


@pytest.mark.parametrize(("laps", "planned", "cars"), [(90, 90, 22), (100, 100, 20), (150, 150, 26), (44, 44, 20), (51, 78, 22)])
def test_synthetic_races_pass_through_the_whole_stack(synthetic, laps, planned, cars):
    x = synthetic[laps, planned]
    assert "SYNTHETIC" in x["race"] and x["cars"] == x["results"] == cars and x["first"] == laps
    assert x["cuts"] == laps - 1 and x["win"] == [laps - 1, cars] and x["finite"] and abs(x["mass"][0] - 1) < 2e-3 and abs(x["mass"][1] - 1) < 2e-3
    assert x["states"] == ["FINAL_LAP" if laps == planned else "RACING", "FINISHED"]
    assert x["sim"] == x["early"] == 200 and x["flag"] == 422
    assert x["plan"] == (422 if laps == 90 else 200)  # the first race of all has no earlier race to learn wear from, and says so
    assert x["to_go"] == planned - laps + 1 and x["trace"] == planned - 2 and x["track"] == laps
    assert "SAFETY_CAR" in x["seen"]
    if laps == 150:
        assert x["retired"] >= 3


@real
def test_every_page_counts_the_age_of_a_tyre_the_same_way():
    from fastapi.testclient import TestClient

    from pitwall.api import app
    with TestClient(app) as client:
        race, seen = client.get("/api/v1/races/2026/6").json(), 0
        for lap in (10, 40, 70):
            for code in race["codes"][:5]:
                old = client.get("/api/v1/strategy", params=dict(season=2026, rd=6, lap=lap, code=code))
                new = client.get("/api/v1/plan/2026/6", params=dict(lap=lap, code=code))
                if old.status_code == new.status_code == 200 and new.json().get("tyre"):
                    assert old.json()["tyre_age"] == new.json()["tyre"]["age"], (lap, code)
                    seen += 1
        assert seen > 5
