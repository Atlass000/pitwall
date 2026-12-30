"""The pit-stop environment: rules, endings, rewards and what may be seen. Made-up races only."""
import numpy as np
import pytest
from test_full_race import field, p, quiet  # noqa: F401 - fixtures

from pitwall.planner import Rules
from pitwall.sim import env, full
from pitwall.sim.env import OBS, Pits, PitStopEnv, plain_race


def play(game, rng):
    """Random legal actions to the end. Returns every action."""
    out = []
    while not game.done.all():
        m = game.mask()
        a = np.array([rng.choice(np.flatnonzero(row), p=None) if rng.random() < .15 or not row[0] else 0 for row in m])
        out.append(a)
        game.step(a)
    return np.array(out)


@pytest.mark.parametrize("rules", (Rules(), Rules(sets=3), Rules(max_laps=25)))
@pytest.mark.parametrize("laps", (30, 78))
def test_random_legal_play_always_ends_and_meets_the_rules(p, rules, laps):  # noqa: F811
    r = plain_race(p, laps=laps, draws=60, seed=2, rules=rules, limit=None)
    game = Pits(r, 7)
    actions = play(game, np.random.default_rng(0))
    ran = r.running[:, 7]
    assert len(actions) == laps and ran.any()
    assert (full.COUNT[r.used[ran, 7]] >= 2).all() and (r.sets[ran, 7] >= rules.sets).all()
    if rules.max_laps:
        assert r.age[ran, 7].max() <= rules.max_laps
    assert (actions[-1] == 0).all()  # the last lap ends at the flag


def test_the_rewards_add_up_to_the_places_gained(p):  # noqa: F811
    r = plain_race(p, laps=50, draws=100, seed=5)
    game = Pits(r, 4)
    early = game.done.copy()
    play(game, np.random.default_rng(1))
    np.testing.assert_allclose(game.total[~early], (game.first - game.phi)[~early])
    ran = r.running[:, 4]
    np.testing.assert_array_equal(game.phi[ran], r.places()[ran, 4])


def test_illegal_stops_are_refused(p):  # noqa: F811
    game = Pits(plain_race(p, laps=40, seed=3), 2)
    with pytest.raises(ValueError, match="illegal"):
        game.step(np.array([4]))  # no wet tyre on a dry track
    e = PitStopEnv(lambda s: (plain_race(p, laps=40, seed=s), 2))
    _, info = e.reset(seed=1)
    assert info["action_mask"].tolist() == [1, 1, 1, 1, 0, 0]


def test_wet_tyres_are_allowed_in_rain(quiet):  # noqa: F811
    game = Pits(plain_race(quiet, laps=10, draws=2, weather=[(1, 0), (3, 1)]), 0)
    assert not game.mask()[:, 4:].any()
    game.step([0, 0])
    game.step([0, 0])
    assert game.mask()[:, 4:].all()


def test_flag_retirement_and_shortened_race_terminate_and_only_the_step_limit_truncates(p, quiet):  # noqa: F811
    def finish(make, **kw):
        e, n = PitStopEnv(make, **kw), 0
        _, info = e.reset(seed=0)
        while True:
            m = info["action_mask"]
            _, _, done, cut, info = e.step(int(np.flatnonzero(m)[0]))
            n += 1
            if done or cut:
                return n, done, cut, info
    n, done, cut, info = finish(lambda s: (plain_race(quiet, laps=30, seed=s), 3))
    assert (n, done, cut, info["ended"]) == (30, True, False, full.FLAG)
    n, done, cut, info = finish(lambda s: (plain_race(quiet, laps=30, seed=s, stop_after=12), 3))
    assert (n, done, cut, info["ended"]) == (12, True, False, full.SHORTENED)
    from dataclasses import replace
    n, done, cut, info = finish(lambda s: (plain_race(replace(p, retire=.5), laps=30, seed=s), 3))
    assert done and not cut and info["ended"] == "retired" and n < 30
    n, done, cut, info = finish(lambda s: (plain_race(quiet, laps=30, seed=s), 3), max_steps=10)
    assert (n, done, cut) == (10, False, True)
    n, done, cut, _ = finish(lambda s: (plain_race(quiet, laps=30, seed=s), 3), max_steps=30)
    assert (done, cut) == (True, False)  # the flag wins when both fall on the same lap


def test_the_view_does_not_know_the_future_or_what_is_hidden(p):  # noqa: F811
    r = plain_race(p, laps=50, draws=40, seed=6)
    game = Pits(r, 5)
    for _ in range(12):
        game.step(np.where(game.mask()[:, 0], 0, 1))
    before, mask = game.observe(), game.mask()
    r.plan[:], r.wear[:], r.base[:] = 20, 9., 5.
    r.seed, r.luck = 1234, np.random.default_rng(9)
    np.testing.assert_array_equal(before, game.observe())
    np.testing.assert_array_equal(mask, game.mask())
    assert np.isfinite(before).all() and before.shape == (40, len(OBS))


def test_stops_cost_real_service_times(quiet):  # noqa: F811
    from dataclasses import replace
    r = plain_race(replace(quiet, pit_errors=np.array([0., 4.])), laps=20, draws=200)
    r.plan[:], r.tyre[:, 0], r.used[:, 0] = 10 ** 6, 1, 2  # a start on medium
    game = Pits(r, 0)
    for k in range(20):
        game.step(np.full(200, 3 if k == 5 else 0))
    gain = r.lost[:, 0]
    assert set(np.round(gain, 6)) == {22., 26.}


def test_the_same_seed_gives_the_same_episode(p):  # noqa: F811
    def run():
        e = PitStopEnv(lambda s: (plain_race(p, laps=40, seed=s), 8))
        obs, info = e.reset(seed=11)
        out = [obs]
        done = False
        while not done:
            obs, reward, done, _, info = e.step(int(np.flatnonzero(info["action_mask"])[0]))
            out.append(np.r_[obs, reward])
        return np.concatenate(out)
    np.testing.assert_array_equal(run(), run())


def test_gymnasium_accepts_it(p):  # noqa: F811
    pytest.importorskip("gymnasium")
    e = PitStopEnv(lambda s: (plain_race(p, laps=20, seed=s, weather=[(1, 1)]), 3))
    obs, _ = e.reset(seed=3)
    assert e.observation_space.contains(obs) and isinstance(e, env.gymnasium.Env)


def test_the_race_is_shared_with_the_simulator(p):  # noqa: F811
    """The environment adds nothing: the same stops through full.run give the same finish."""
    r = plain_race(p, laps=45, draws=80, seed=9)
    game = Pits(r, 6)
    starts = r.tyre[:, 6].copy()
    while not game.done.all():
        game.step(np.where(game.mask()[:, 0], 3 * (r.lap == 20) * ~game.done, 1))
    q = full.run(plain_race(p, laps=45, draws=80, seed=9), {6: [(20, 2)]})
    ran = q.running[:, 6] & (starts != 2)  # hard after hard would break the rule, so the game asks for another stop
    np.testing.assert_array_equal(r.places()[ran, 6], q.places()[ran, 6])
    assert field(20)[0][6] == 6
