"""Tyre wear by age. Synthetic races with known wear, then the published claims."""
import json

import numpy as np
import pandas as pd
import pytest

from pitwall import tyres
from pitwall.config import REPORTS


def race(seed=0, wear=lambda a: 1.5 * (1 - np.exp(-a / 10)), fuel=-.05, laps=50, cars=16, key=1):
    """Every lap also gets a shock shared by the whole field, larger than the wear."""
    rng = np.random.default_rng(seed)
    shock = rng.normal(0, 1., laps + 1)
    rows = []
    for car in range(1, cars + 1):
        stops = set(rng.choice(np.arange(8, laps - 5), rng.integers(1, 3), replace=False).tolist())
        age, pace = 0, rng.normal(0, .5)
        for k in range(1, laps + 1):
            out = k in stops
            age = 0 if out else age + (k > 1)
            y = pace + fuel * k + shock[k] + wear(age) + rng.normal(0, .15)
            rows.append(dict(session_key=key, season=2023, driver_number=car, lap_number=k, out=out, age_true=age, lap_duration=90 * (1 + y / 100)))
    d = pd.DataFrame(rows)
    d["in"] = d.groupby("driver_number").out.shift(-1, fill_value=False)
    d["clean"] = ~(d.out | d["in"] | (d.lap_number == 1))
    return d


def test_age_counts_from_the_last_stop():
    d = tyres.aged(race())
    assert (d.age == d.age_true).all()


def test_curve_survives_fuel_and_shared_shocks():
    laps = pd.concat([race(s, key=s) for s in range(8)])
    curve = tyres.fit_curve(tyres.percent(tyres.aged(laps)))
    truth = lambda a: 1.5 * (np.exp(-1 / 10) - np.exp(-a / 10))
    for a in (5, 10, 20, 30):
        assert tyres.loss(curve, a) == pytest.approx(truth(a), abs=.12)


def test_a_straight_line_is_found_when_wear_is_straight():
    laps = pd.concat([race(s, wear=lambda a: .06 * a, key=s) for s in range(6)])
    d = tyres.percent(tyres.aged(laps))
    assert tyres.straight(d) == pytest.approx(.06, abs=.01)
    curve = tyres.fit_curve(d)
    assert tyres.loss(curve, 30) / tyres.loss(curve, 15) == pytest.approx(2.05, abs=.25)


def test_stop_gain_removes_what_the_field_did():
    laps = tyres.aged(pd.concat([race(s, key=s) for s in range(4)]))
    g = tyres.stop_gains(laps, tyres.percent(laps))
    truth = lambda a: 1.5 * (1 - np.exp(-a / 10))
    assert len(g) > 30
    assert (g.gain - tyres.expected_gain(truth, g)).median() == pytest.approx(0, abs=.08)


def test_pace_inputs_ignore_later_laps():
    laps = tyres.aged(race(3))
    cut = 30
    changed = laps.copy()
    late = changed.lap_number > cut
    changed.loc[late, "lap_duration"] = changed.loc[late, "lap_duration"].to_numpy()[::-1]
    # A window made at lap k is scored on laps up to k + 5, so compare inputs of windows from the early laps only.
    a, b = (tyres.pace_windows(x[x.lap_number <= cut + 5]) for x in (laps, changed))
    n = len(tyres.pace_windows(laps[laps.lap_number <= cut]))
    assert n > 50
    key = ["age", "to_stint", "to_usual"]
    early = tyres.pace_windows(laps[laps.lap_number <= cut])[key].round(9).drop_duplicates()
    for x in (a, b):
        assert len(early.merge(x[key].round(9).drop_duplicates(), on=key)) == len(early)


def test_published_claims():
    r = json.loads((REPORTS / "tyre_model_v6.json").read_text())
    for c in r["curves"].values():
        early, late = np.interp([10, 30], r["ages"], c["loss"])
        assert early / 10 > 1.5 * (late - early) / 20  # wear slows down with age
    assert all(p["model_vs_no_change"]["high"] < 0 for p in r["pace"].values())
    assert all(p["wear_adds"]["low"] < 0 < p["wear_adds"]["high"] for p in r["pace"].values())
    assert all(p["curve_vs_straight"]["low"] < 0 < p["curve_vs_straight"]["high"] for p in r["planner"].values())
