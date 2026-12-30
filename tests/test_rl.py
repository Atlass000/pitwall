"""Learned and planned pit policies: rules, fair comparison and published claims. Made-up races, except where the archive is named."""
import json

import numpy as np
import pytest
from test_full_race import p, quiet  # noqa: F401 - fixtures

from pitwall.config import REPORTS, ROOT
from pitwall.planner import Rules
from pitwall.sim import env, rl


def race(p, **kw):  # noqa: F811
    r = env.plain_race(p, draws=kw.pop("draws", 200), seed=kw.pop("seed", 3), **kw)
    r.tyre[:, 4], r.used[:, 4] = 1, 2
    return r


def test_planning_beats_never_planning_and_reacting_beats_a_fixed_plan(p):  # noqa: F811
    lost = {}
    for name, make in dict(reacts=lambda r: rl.dynamic(r, 4), fixed=lambda r: rl.planned(rl.best_fixed(r, 4)), never=lambda r: rl.planned([])).items():
        lost[name] = np.mean([rl.finish(env.Pits(r, 4), make(r))["lost"].mean() for r in (race(p, seed=s, laps=60) for s in range(4))])
    assert lost["reacts"] < lost["fixed"] < lost["never"]


def test_every_policy_stays_legal_under_special_rules(p):  # noqa: F811
    """`Pits.step` refuses an illegal stop, so reaching the flag is the proof."""
    import torch
    torch.manual_seed(0)
    for rules in (Rules(), Rules(sets=3), Rules(max_laps=25)):
        r = race(p, laps=57, rules=rules, draws=40)
        policies = [rl.dynamic(r, 4), rl.planned(rl.best_fixed(r, 4)), rl.planned(rl.halfway(r, 4)), rl.by_hand, *(rl.learned(m, rl.net(*rl.SHAPES[m])) for m in rl.METHODS)]
        for policy in policies:
            q = race(p, laps=57, rules=rules, draws=40)
            assert np.isfinite(rl.finish(env.Pits(q, 4), policy)["place"]).all()


def test_the_search_never_plays_the_race_it_is_scored_on(p):  # noqa: F811
    seeds = []

    def make(seed, draws):
        seeds.append(seed)
        return race(p, laps=30, seed=seed, draws=min(draws, 20))
    plan = rl.searched(make, 4)
    assert set(seeds) == {900_000, 900_001} and all(0 < k < 30 for k, _ in plan)


def test_an_illegal_choice_becomes_a_legal_one():
    m = np.array([[1, 1, 1, 1, 0, 0], [0, 0, 1, 1, 0, 0], [0, 1, 0, 0, 0, 0]], bool)
    assert rl.lawful(np.array([4, 1, 0]), m).tolist() == [0, 3, 1]


def test_a_retirement_teaches_nothing(p):  # noqa: F811
    from dataclasses import replace
    r = env.plain_race(replace(p, retire=1.), laps=20, draws=50)
    game = env.Pits(r, 3)
    reward, ended = game.step(np.zeros(50, int))
    assert ended[~r.running[:, 3]].any() and (rl.reward_for_training(game, reward, ended)[ended & ~r.running[:, 3]] == 0).all()


def test_real_laps_look_like_simulated_ones():
    from pitwall import api
    if not api.DB.exists():
        pytest.skip("needs the private archive")
    D = rl.real_laps()
    assert len(D["a"]) > 40_000 and .01 < D["a"].mean() < .05 and np.isfinite(D["s"]).all()
    r = env.plain_race(rl.world()[0], laps=57, draws=100)
    game, seen = env.Pits(r, 9), []
    while not game.done.all():
        seen.append(env.simple(game.observe())[~game.done])
        game.step(rl.lawful(np.zeros(100, int), game.mask()))
    seen = np.concatenate(seen)
    for j, name in enumerate(env.SIMPLE):  # the same units on both sides
        a, b = np.percentile(D["s"][:, j], [1, 99]), np.percentile(seen[:, j], [1, 99])
        assert b[0] >= a[0] - .35 and b[1] <= a[1] + .8, name


def test_no_learned_policy_is_used_by_the_app():
    for file in (ROOT / "pitwall").glob("*.py"):
        assert "sim.rl" not in file.read_text(encoding="utf8") and "sim.env" not in file.read_text(encoding="utf8")


def test_published_verdict():
    r = json.loads((REPORTS / "rl_v7.json").read_text())["comparison"]["results"]
    assert r[rl.REFERENCE]["vs_dp"]["mean"] == 0 and set(rl.METHODS) <= set(r)
    assert all(v["vs_dp"]["high"] >= 0 for k, v in r.items() if k in rl.METHODS)  # docs: no learned policy beats dynamic programming
