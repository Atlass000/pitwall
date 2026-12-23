"""Simulator, pit model and agent. The race used here is synthetic and only tests logic."""
import json
from dataclasses import replace

import numpy as np
import pytest

from pitwall import pits
from pitwall.config import REPORTS
from pitwall.features import FEATURES, form_table, frames
from pitwall.sim import agent, race

I = {n: i for i, n in enumerate(FEATURES)}


@pytest.fixture
def d(toy):
    results, laps = toy
    entries = results[results["round"] == 4]
    form = form_table(results)
    out = frames(entries, laps, "yas_marina", form[form.order == 202404])
    final = entries.sort_values("driver_number")
    out.update(circuit="yas_marina", dnf=np.zeros(12, bool), final=final.position.to_numpy(), season=2024, round=4)
    for name in ("X", "order", "alive", "cut", "pit_next"):
        out[name] = out[name][:57]
    return out


@pytest.fixture
def quiet(d):
    """No luck at all: no noise, cautions, retirements or voluntary stops."""
    p = race.fit([d], pit_loss=({}, 20., 10.))
    p.pits.rate[:] = 0
    return replace(p, pace=np.zeros_like(p.pace), pace_sd=1e-9, lap_sd=1e-9, wear=0., caution_rate=0., retire=0.)


def test_nothing_happens_without_pace_differences(quiet, d):
    X = d["X"][10].copy()
    X[:, I["stops"]] = 1  # nobody still has to stop
    finish = race.simulate(quiet, X, d["alive"][10], "yas_marina", draws=20)
    assert (finish == d["order"][10]).all()


def test_a_planned_stop_costs_the_pit_loss(quiet, d):
    X = d["X"][10].copy()
    X[:, I["stops"]] = 1
    car = int(np.argmin(d["order"][10]))
    finish, gaps, stops = race.simulate(quiet, X, d["alive"][10], "yas_marina", draws=300, policy={car: {20}}, trace=True)
    assert (stops[:, car] == 2).all() and (np.delete(stops, car, 1) == 1).all()
    k = 20 - 12  # traces start on lap 12
    lost = gaps[k, :, car] - gaps[k - 1, :, car] if gaps[k - 1, :, car].min() > 0 else gaps[k, :, car]
    assert lost.mean() == pytest.approx(20 + float(X[car, I["gap"]]), abs=float(X[np.argsort(d["order"][10])[1], I["gap"]]) + .5)
    assert finish[:, car].mean() > 1


def test_every_draw_is_a_full_classification_and_repeats(d):
    p = race.fit([d], pit_loss=({}, 20., 10.))
    p = replace(p, caution_rate=.05, retire=.01, caution_laps=3.)
    a, b = (race.simulate(p, d["X"][5], d["alive"][5], "yas_marina", draws=200, seed=3) for _ in range(2))
    np.testing.assert_array_equal(a, b)
    assert (np.sort(a, 1) == np.arange(1, 13)).all()
    c = race.chances(a)
    assert c["win"].sum() == pytest.approx(1) and c["podium"].sum() == pytest.approx(3)


def test_a_car_already_out_cannot_finish_ahead(quiet, d):
    alive = d["alive"][10].copy()
    alive[0] = False
    finish = race.simulate(quiet, d["X"][10], alive, "yas_marina", draws=50)
    assert (finish[:, 0] == 12).all()


def test_faster_cars_gain_places_when_passing_is_easy(quiet, d):
    X = d["X"][10].copy()
    X[:, I["stops"]] = 1
    last = int(np.argmax(d["order"][10]))
    X[last, I["pace10"]] = -3
    weights = np.zeros_like(quiet.pace)
    weights[1 + race.PACE.index("pace10")] = 1.
    p = replace(quiet, pace=weights, centre=np.zeros_like(quiet.centre), scale=np.ones_like(quiet.scale))
    easy, hard = (race.simulate(replace(p, passing=(a, 1.)), X, d["alive"][10], "yas_marina", draws=100)[:, last].mean() for a in (6., -9.))
    assert easy < 3 < hard


def test_the_agent_always_meets_the_two_compound_rule():
    class Never:
        def predict(self, s): return np.zeros(len(s))

    class Costly(Never):
        def predict(self, s): return np.ones(len(s))
    a = agent.Agent()
    a.models = [Never(), Costly()]
    s = np.array([[20, .6, 10, 0, 0, 5, 3, 3], [3, .95, 50, 0, 0, 5, 3, 3], [3, .95, 20, 1, 0, 5, 3, 3]], float)
    assert a.act(s).tolist() == [False, True, False]


def test_pit_inputs_ignore_everything_after_the_cut(d):
    part = dict(d, X=d["X"][:20], alive=d["alive"][:20])
    np.testing.assert_allclose(pits.situation(d)[:20], pits.situation(part))


def test_a_stop_by_the_car_ahead_is_seen(d):
    s = pits.situation(d)
    ahead = pits.SITUATION.index("ahead")
    assert s[:, :, ahead].max() == 1 and s[:10, :, ahead].max() == 0  # nobody stops before lap 20


def test_published_pit_and_simulator_claims():
    r = json.loads((REPORTS / "pit_model_v6.json").read_text())
    assert all(v["model_vs_table"]["high"] < 0 for v in r.values())
    s = json.loads((REPORTS / "simulator.json").read_text())["scores"]
    for block in s.values():  # docs say: no measurable difference from the baseline
        v = block["Simulator"]["vs_baseline"]
        assert v["low"] < 0 < v["high"]


def test_docs_report_the_agent_as_it_scored():
    r = json.loads((REPORTS / "pit_agent.json").read_text())["results"]
    assert r["Agent"]["vs_fixed"]["low"] > 0  # it lost, and docs/SIMULATOR.md says so
