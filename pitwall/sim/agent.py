"""Pit-stop agent trained by reinforcement learning inside the race simulator.

Fitted Q iteration with Monte Carlo returns: play races with exploring stops, learn the expected finishing place of stopping and
of staying out from every state, then play the better one and repeat. It is compared with simpler strategies on races from
circuits and draws it never trained on. Everything here is simulated.
"""
import json
import pickle

import numpy as np

from ..config import MODELS, REPORTS, THREADS
from ..predict import paired
from .race import STATE, simulate


def must_stop(state):
    """Two dry compounds are required, so a car without a stop has to come in before the end."""
    return (state[:, 3] == 0) & (state[:, 0] <= 3)


class Agent:
    def __init__(self, rounds=3, seed=0):
        self.rounds, self.seed, self.models = rounds, seed, None

    def q(self, state):
        """Expected places lost by staying out and by stopping."""
        return np.stack([m.predict(state) for m in self.models], 1)

    def act(self, state, explore=0., rng=None):
        if self.models is None:
            stop = rng.random(len(state)) < .035
        else:
            q = self.q(state)
            stop = q[:, 1] < q[:, 0]
        if explore:
            stop ^= rng.random(len(state)) < explore
        return (stop & (state[:, 0] > 1)) | must_stop(state)

    def fit(self, p, starts, draws=160, log=print):
        from lightgbm import LGBMRegressor
        rng = np.random.default_rng(self.seed)
        S, A, G = [], [], []
        for turn in range(self.rounds + 1):
            for n, s in enumerate(starts):
                seen = []

                def play(state, seen=seen):
                    a = self.act(state, 0. if self.models is None else .02, rng)
                    seen.append((state, a))
                    return a
                finish = simulate(p, s["X"], s["alive"], s["circuit"], s["lap_time"], draws, seed=turn * 1000 + n, policy={s["car"]: play})[:, s["car"]]
                for state, a in seen:
                    S.append(state)
                    A.append(a)
                    G.append(finish - s["position"])
            state, stop, places = np.concatenate(S), np.concatenate(A), np.concatenate(G).astype(float)
            self.models = [LGBMRegressor(num_leaves=31, n_estimators=150, learning_rate=.07, min_child_samples=80, reg_lambda=5, verbose=-1, n_jobs=THREADS, random_state=0).fit(state[stop == a], places[stop == a]) for a in (False, True)]
            # Older rounds followed worse strategies, so only the last two are kept.
            keep = 2 * len(S) // (turn + 1) if turn else len(S)
            S, A, G = S[-keep:], A[-keep:], G[-keep:]
            log(f"round {turn}: {len(state):,} decisions, stopped {stop.mean():.1%}")
        return self


def starts(races, count, seed, lap=3):
    """Snapshots after lap 3, each with one car to manage."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(count):
        d = races[i % len(races)]
        cars = np.flatnonzero(d["alive"][lap - 1])
        car = int(rng.choice(cars))
        out.append(dict(X=d["X"][lap - 1], alive=d["alive"][lap - 1], circuit=d["circuit"], lap_time=90., car=car, position=int(d["order"][lap - 1, car])))
    return out


def fixed_best(p, s, total, draws=150):
    """The best single stop lap for this start, found by simulation on separate draws."""
    laps = range(8, total - 4, 3)
    return min(laps, key=lambda k: simulate(p, s["X"], s["alive"], s["circuit"], s["lap_time"], draws, seed=77, policy={s["car"]: {k}})[:, s["car"]].mean())


def compare(p, agent, tests, draws=400, log=print):
    """Mean finishing place of each strategy with the same random numbers. Lower is better."""
    from ..features import NOMINAL
    rows = {k: [] for k in ("Habits of real teams", "One stop at mid-race", "Best fixed stop lap", "Agent")}
    for n, s in enumerate(tests):
        total, seed = NOMINAL[s["circuit"]], 50_000 + n
        play = dict(zip(rows, (None, {total // 2}, {fixed_best(p, s, total)}, agent.act)))
        for name, policy in play.items():
            f = simulate(p, s["X"], s["alive"], s["circuit"], s["lap_time"], draws, seed=seed, policy=None if policy is None else {s["car"]: policy})
            rows[name].append(float(f[:, s["car"]].mean()))
    base = "Best fixed stop lap"
    return {k: dict(mean_place=float(np.mean(v)), vs_fixed=paired(v, rows[base]), vs_habits=paired(v, rows["Habits of real teams"])) for k, v in rows.items()}


def study(p, train, test, n_train=150, n_test=48, log=print):
    agent = Agent().fit(p, starts(train, n_train, 1), log=log)
    result = compare(p, agent, starts(test, n_test, 2))
    MODELS.mkdir(exist_ok=True)
    (MODELS / "pit_agent.pkl").write_bytes(pickle.dumps(agent))
    out = dict(kind="simulated", method="fitted Q iteration, LightGBM, Monte Carlo returns", state=STATE, reward="places lost from lap 3 to the flag", train_races=len(train), test_races=len(test), test_starts=n_test, results=result)
    (REPORTS / "pit_agent.json").write_text(json.dumps(out, indent=1))
    return out
