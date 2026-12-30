"""A pit wall as a game: one car, one decision per lap, played in the whole-race simulator. Simulated.

`Pits` plays many races of the same event at once and is what the training uses. `PitStopEnv` is one race behind the interface of Gymnasium.
Gymnasium is an optional extra (pip install "pitwall[rl]"): the class works the same without it, but then it is no gymnasium.Env.

Actions   0 stay out, 1 to 5 fit SOFT, MEDIUM, HARD, INTERMEDIATE, WET at the end of the lap. `mask` says which are legal
Reward    places gained since the last decision, projected: every car is charged the stops it still owes. The rewards of an episode add up
          to the projected place at the first decision minus the final place, so no trick on the way can earn anything
The end   terminated: the flag, the car's retirement, or a race that is stopped for good. truncated: only an artificial `max_steps`
"""
from importlib import import_module
from importlib.util import find_spec
from typing import Any

import numpy as np

from ..planner import Rules
from . import full

gymnasium: Any = import_module("gymnasium") if find_spec("gymnasium") else None  # optional
Base: Any = gymnasium.Env if gymnasium else object

OBS = ("laps_left", "progress", "stint", "tyre_soft", "tyre_medium", "tyre_hard", "tyre_inter", "tyre_wet", "kinds_used", "stops_owed", "stops", "safety_car", "virtual_safety_car", "red_flag", "caution_age", "rain", "heavy_rain",
       "place", "gap_ahead", "gap_behind", "gap_leader", "place_after_stop", "cars_that_stopped", "cars_running", "held_up", "wear_soft", "wear_medium", "wear_hard", "offset_soft", "offset_hard", "stop_cost", "stop_cost_now", "life_left")
SIMPLE = ("laps_left", "progress", "stint", "stops_owed", "stops", "caution", "place", "gap_ahead", "gap_behind", "gap_leader", "cars_that_stopped")  # also known for real races of every season
ACTIONS = ("STAY", *full.COMPOUNDS)


def owed(r):
    return np.where(r.running, r.time + r.needed() * r.loss, np.inf)


def projected(r, car):
    """[draw] place if every car paid for the stops the rules still ask of it. Uses gaps and stops that everybody sees."""
    t = owed(r)
    ties = (t == t[:, [car]]) & (r.grid < r.grid[car])
    return ((t < t[:, [car]]) | ties).sum(1) + 1.


def observe(r, car):
    """[draw, OBS] at the moment of decision: the lap is running, its caution and weather are known, its lap times are not."""
    left, t, me = r.last - r.lap, np.where(r.running, r.time, np.nan), r.time[:, [car]]
    others = t.copy()
    others[:, car] = np.nan
    ahead = np.fmin.reduce(np.where(others <= me, me - others, np.nan), 1)
    behind = np.fmin.reduce(np.where(others > me, others - me, np.nan), 1)
    lead = me[:, 0] - np.fmin.reduce(t, 1)
    slow = r.kind > 0
    now = np.where(r.kind == full.RED, 0., np.where(slow, r.p.pit_slow, r.loss))
    unit, tyre = r.unit, r.tyre[:, car]
    age, n = r.age[:, car], r.n
    alive = np.maximum(r.running.sum(1), 1)
    one = np.ones(n)
    cols = dict(laps_left=left / 78, progress=r.lap / r.last, stint=age / 40, **{f"tyre_{k}": tyre == i for i, k in enumerate(("soft", "medium", "hard", "inter", "wet"))}, kinds_used=full.COUNT[r.used[:, car]] / 3, stops_owed=r.needed()[:, car] / 2,
                stops=r.stops[:, car] / 3, safety_car=r.kind == full.SC, virtual_safety_car=r.kind == full.VSC, red_flag=r.kind == full.RED, caution_age=np.where(slow, np.minimum(r.since, 10) / 5, 0), rain=one * (r.sky == 1), heavy_rain=one * (r.sky == 2),
                place=((others < me).sum(1) + 1) / 20, gap_ahead=np.nan_to_num(ahead, nan=30.).clip(0, 30) / 30, gap_behind=np.nan_to_num(behind, nan=30.).clip(0, 30) / 30, gap_leader=np.nan_to_num(lead).clip(0, 120) / 60,
                place_after_stop=((others < me + now[:, None]).sum(1) + 1) / 20, cars_that_stopped=((r.stops > 0) & r.running).sum(1) / alive, cars_running=alive / 20, held_up=r.held[:, car],
                wear_soft=one * max(r.beta[3], 0) * unit * 10, wear_medium=one * max(r.beta[4], 0) * unit * 10, wear_hard=one * max(r.beta[5], 0) * unit * 10, offset_soft=one * r.beta[1] * unit, offset_hard=one * r.beta[2] * unit, stop_cost=one * r.loss / 25, stop_cost_now=now / 25,
                life_left=one * 2 if r.rules.max_laps is None else (r.rules.max_laps - age) / 40)
    return np.column_stack([cols[k] for k in OBS]).astype(np.float32)


def simple(obs):
    """The part of an observation that real races of all seasons have too, see rl.real_laps."""
    j = {n: i for i, n in enumerate(OBS)}
    caution = obs[:, [j["safety_car"], j["virtual_safety_car"], j["red_flag"]]].max(1)
    return np.column_stack([caution if n == "caution" else obs[:, j[n]] for n in SIMPLE]).astype(np.float32)


class Pits:
    """Many races of one event at once, with one managed car. `race` is a fresh full.Race."""

    def __init__(self, race, car):
        self.race, self.car = race, car
        race.begin()
        self.phi = projected(race, car)
        self.first = self.phi.copy()
        self.done = ~(race.on & race.running[:, car])
        self.total = np.zeros(race.n)

    def observe(self):
        return observe(self.race, self.car)

    def mask(self):
        return self.race.legal(self.car)

    def step(self, action):
        """Returns (reward, terminated). Rows that ended before stay ended with reward zero."""
        r, was = self.race, self.done
        action = np.asarray(action)
        ok = self.mask()[np.arange(r.n), action]
        if not ok.all():
            raise ValueError("illegal stop: the rules or the state of the race forbid it, see mask")
        r.finish({self.car: action - 1})
        if r.on.any():
            r.begin()
        done = was | ~(r.on & r.running[:, self.car])
        phi = np.where(done, r.places()[:, self.car], projected(r, self.car))
        # Cars that retire later still gain places for a retired one. That is not its own doing, so the books close when it stops.
        reward = np.where(was, 0., self.phi - phi)
        self.phi = np.where(was, self.phi, phi)
        self.done, self.total = done, self.total + reward
        return reward, done & ~was


def randomise(rng):
    """Tyre costs for training, percent of lap time: soft offset, hard offset and three wear rates. ASSUMED ranges, wider than race fits of 2025 and 2026 are."""
    soft, hard = -rng.uniform(0, .8), rng.uniform(-.1, .6)
    medium = rng.uniform(.02, .10)
    return np.array([0., soft, hard, medium * rng.uniform(1., 1.8), medium, medium * rng.uniform(.4, 1.)])


class PitStopEnv(Base):
    """One race, one car. `make_race(seed)` returns (full.Race with draws=1, car index)."""

    metadata: Any = {"render_modes": []}

    def __init__(self, make_race, max_steps=None):
        self.make_race, self.max_steps, self.game = make_race, max_steps, None
        if gymnasium:
            self.observation_space = gymnasium.spaces.Box(-10., 10., (len(OBS),), np.float32)
            self.action_space = gymnasium.spaces.Discrete(len(ACTIONS))

    def _out(self):
        r = self.game.race
        return self.game.observe()[0].clip(-10, 10), dict(action_mask=self.game.mask()[0].astype(np.int8), lap=r.lap, laps=int(r.last[0]))

    def reset(self, *, seed=None, options=None):
        if gymnasium:
            super().reset(seed=seed)
            seed = int(self.np_random.integers(2 ** 31))
        else:
            seed = int(np.random.default_rng(seed).integers(2 ** 31))
        while True:  # a car that retires on lap 1 never decides anything, so another start is drawn
            race, car = self.make_race(seed)
            self.game, self.steps = Pits(race, car), 0
            if not self.game.done[0]:
                return self._out()
            seed += 1

    def step(self, action):
        if self.game is None or self.game.done[0]:
            raise RuntimeError("the race is over, call reset")
        reward, ended = self.game.step(np.array([action]))
        self.steps += 1
        terminated = bool(ended[0])
        obs, info = self._out()
        if terminated:
            r = self.game.race
            info.update(place=int(r.places()[0, self.game.car]), ended="retired" if not r.running[0, self.game.car] else r.why[0], action_mask=np.array([1, 0, 0, 0, 0, 0], np.int8))
        return obs, float(reward[0]), terminated, bool(self.max_steps and self.steps >= self.max_steps and not terminated), info

    def action_masks(self):
        return self.game.mask()[0]


def plain_race(p, cars=20, laps=57, draws=1, seed=0, **kw):
    """A made-up field, for examples and tests."""
    return full.Race(p, np.arange(cars), np.linspace(.9, .1, cars)[:, None].repeat(4, 1), laps, None, draws, seed, rules=kw.pop("rules", Rules()), **kw)
