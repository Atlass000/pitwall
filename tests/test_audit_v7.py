"""Faults found by the independent audit of version 7, docs/AUDIT_V7.md. They are expected to fail until they are fixed. Then remove the mark."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from pitwall.config import STORE

pytestmark = pytest.mark.skipif(not (STORE / "pitwall.duckdb").exists() or (STORE / "SYNTHETIC.txt").exists(), reason="needs the private archive")


@pytest.fixture(scope="module")
def client():
    from pitwall import api
    with TestClient(api.app, base_url="http://127.0.0.1") as c:
        yield lambda path, **q: c.get("/api/v1" + path, params=q).json()


@pytest.mark.xfail(reason="A1: a car behind the leader gets its next tyre set one lap early", strict=False)
@pytest.mark.parametrize("page", ["plan", "race"])
def test_a_tyre_set_is_not_named_before_the_stop(client, page):
    """Melbourne 2025, leader on lap 33. ANT had finished 32 laps on intermediates and put on hard tyres after lap 33 of his own."""
    replay = client("/replay/2025/1")
    i = replay["codes"].index("ANT")
    now = [t for t in replay["tyres"][i] if t["known"] <= 33][-1]
    assert now["compound"] == "INTERMEDIATE" and replay["done"][32][i] == 32
    if page == "plan":
        assert client("/plan/2025/1", lap=33, code="ANT")["tyre"]["compound"] == "INTERMEDIATE"
    else:
        race = client("/races/2025/1")
        assert race["tyre_age"][32][race["codes"].index("ANT")] > 20


@pytest.mark.xfail(reason="A1: the pace of the car takes in the lap it is still driving", strict=False)
def test_the_pace_so_far_uses_finished_laps_only(client):
    laps = client("/races/2025/8/laps", codes="HAM")["HAM"]
    done = client("/replay/2025/8")
    done = done["done"][19][done["codes"].index("HAM")]
    known = pd.Series([x["time"] for x in laps if 2 <= x["lap"] <= done and not x["pit_out"]]).median()
    assert client("/plan/2025/8", lap=20, code="HAM")["advice"]["inputs"]["pace_s"] == pytest.approx(known, abs=.01)


@pytest.mark.xfail(reason="A3: three disqualified drivers are listed with a place", strict=False)
def test_a_disqualified_driver_is_not_classified(client):
    for season, rd in ((2023, 18), (2024, 14)):
        assert not [r["code"] for r in client(f"/races/{season}/{rd}/result")["results"] if r["status"] == "Disqualified" and r["classified"]]


@pytest.mark.xfail(reason="A2: the circuit page marks a car as in the pits on the lap that will end there", strict=False)
def test_a_stop_is_not_shown_on_the_circuit_before_it_happens(client):
    """No car may stand in the pits at a moment at which it is on a normal lap. Monaco 2025, the car's own stop laps are taken from the replay."""
    cars, replay = client("/circuit/cars/2025/8"), client("/replay/2025/8")
    early = []
    for i, c in enumerate(cars["cars"]):
        laps = {x["lap"]: x for x in client("/races/2025/8/laps", codes=c["code"])[c["code"]]}
        j = replay["codes"].index(c["code"])
        for k in range(1, 77):
            on = replay["done"][k - 1][j] + 1  # 30 s after the leader's lap, so a car can be one lap further than at the line, never less
            if cars["pit"][k - 1][i] and not laps.get(on, {}).get("pit_out") and not laps.get(on - 1, {}).get("pit_out"):
                early.append((c["code"], k))
    assert not early
