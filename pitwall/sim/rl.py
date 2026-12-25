"""Learned pit-stop policies against planned ones, inside the simulator only. python -m pitwall.sim.rl [audit|train|compare|stress]

The plan is in docs/REINFORCEMENT_LEARNING.md and was committed before the first training run. Results: reports/rl_v7.json.
Weights go to local/rl and are not part of the project: nothing in the app uses them.
"""
import json
import sys
import time
import warnings
from dataclasses import replace
from functools import lru_cache

import numpy as np

from .. import planner
from ..config import LOCAL, REPORTS
from ..etl import load
from ..features import FEATURES, dataset
from ..planner import AFTER, Rules
from ..predict import paired
from . import env, facts, full, full_study
from .env import OBS, Pits

FILE = REPORTS / "rl_v7.json"
FOLDER = LOCAL / "rl"
SEEDS = (0, 1, 2, 3, 4)
METHODS = ("DQN", "Double DQN", "Dueling DQN", "PPO", "Imitation", "Offline")
HIDDEN, BATCH = 64, 64        # races played side by side
GROUPS = 300                  # training races of Q-learning, times BATCH
LONGER = 900                  # of PPO. Both lengths follow the rule in docs/REINFORCEMENT_LEARNING.md
SCALE = 5.                    # places per unit of reward
DRAWS = 300
REFERENCE = "Dynamic programming, reacts"
IN = len(OBS)
AT = {n: i for i, n in enumerate(FEATURES)}


def note(**new):
    out = json.loads(FILE.read_text()) if FILE.exists() else dict(kind="simulated", warning="Results inside a simulator. They are not evidence of gains in real races.")
    out.update(new)
    FILE.write_text(json.dumps(out, indent=1) + "\n")


@lru_cache(maxsize=1)
def world():
    """Parameters from 2023 and 2024, for training and for the comparison."""
    F = facts.archive()
    return full.fit(F[:full_study.DEV], *full_study.settings()), F


def training_race(seed, draws=BATCH):
    """A grid of 2023 or 2024 with random tyre costs, a random car and, now and then, a special tyre rule."""
    p, F = world()
    rng = np.random.default_rng([77, seed])
    f = F[int(rng.integers(6, full_study.DEV))]
    u = rng.random()
    rules = Rules(sets=3) if u < .1 else Rules(max_laps=max(25, f["scheduled"] // 3 + 3)) if u < .2 else Rules()
    r = full.Race(p, f["grid"], f["form"], f["scheduled"], f["circuit"], draws, 10 ** 6 + seed, beta=env.randomise(rng), rules=rules)
    return r, int(rng.integers(f["cars"]))


# ---------------------------------------------------------------- networks
def net(inputs, outputs, dueling=False):
    import torch
    from torch import nn
    body = nn.Sequential(nn.Linear(inputs, HIDDEN), nn.ReLU(), nn.Linear(HIDDEN, HIDDEN), nn.ReLU())
    if not dueling:
        return nn.Sequential(body, nn.Linear(HIDDEN, outputs))

    class Dueling(nn.Module):
        """Value of the situation plus the advantage of each action. The mean over all actions fixes the split."""

        def __init__(self):
            super().__init__()
            self.body, self.value, self.gain = body, nn.Linear(HIDDEN, 1), nn.Linear(HIDDEN, outputs)

        def forward(self, x):
            h = self.body(x)
            a = self.gain(h)
            return self.value(h) + a - a.mean(-1, keepdim=True)
    torch.manual_seed(torch.initial_seed())
    return Dueling()


def masked(q, mask):
    return q.masked_fill(~mask, -1e9)


def reward_for_training(game, reward, ended):
    """A retirement is bad luck, not a decision. Its loss of places is left out, or it would drown everything the car can influence."""
    return np.where(ended & ~game.race.running[:, game.car], 0., reward) / SCALE


# ---------------------------------------------------------------- online methods
def train_dqn(seed, double=False, dueling=False, groups=GROUPS, log=None):
    """One-step Q-learning with replay and a slowly following target network. A real end never bootstraps. There is no truncation here."""
    import torch
    import torch.nn.functional as F
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    q, slow = net(IN, 6, dueling), net(IN, 6, dueling)
    slow.load_state_dict(q.state_dict())
    opt = torch.optim.Adam(q.parameters(), 5e-4)
    size, n, at = 200_000, 0, 0
    S, S2 = np.zeros((size, IN), np.float32), np.zeros((size, IN), np.float32)
    A, R, D, M2 = np.zeros(size, np.int64), np.zeros(size, np.float32), np.zeros(size, np.float32), np.zeros((size, 6), bool)
    curve = []
    for g in range(groups):
        game = Pits(*training_race(seed * 10_000 + g))
        eps = max(.02, .15 * (1 - g / (groups * .7)))
        s, m = game.observe(), game.mask()
        while not game.done.all():
            live = ~game.done
            with torch.no_grad():
                a = masked(q(torch.from_numpy(s)), torch.from_numpy(m)).argmax(1).numpy()
            pick = (rng.random(m.shape) * m).argmax(1)  # a random legal action
            a = np.where(rng.random(len(a)) < eps, pick, a)
            reward, ended = game.step(a)
            reward = reward_for_training(game, reward, ended)
            s2, m2 = game.observe(), game.mask()
            rows = np.flatnonzero(live)
            j = (at + np.arange(len(rows))) % size
            S[j], A[j], R[j], D[j], S2[j], M2[j] = s[rows], a[rows], reward[rows], ended[rows], s2[rows], m2[rows]
            at, n = (at + len(rows)) % size, min(n + len(rows), size)
            s, m = s2, m2
            if n < 5000:
                continue
            for _ in range(2):
                j = rng.integers(0, n, 256)
                x, y, mask = torch.from_numpy(S[j]), torch.from_numpy(S2[j]), torch.from_numpy(M2[j])
                with torch.no_grad():
                    later = slow(y)
                    best = masked(q(y) if double else later, mask).argmax(1, keepdim=True)
                    target = torch.from_numpy(R[j]) + (1 - torch.from_numpy(D[j])) * later.gather(1, best)[:, 0]
                loss = F.smooth_l1_loss(q(x).gather(1, torch.from_numpy(A[j])[:, None])[:, 0], target)
                opt.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(q.parameters(), 5.)
                opt.step()
                with torch.no_grad():
                    for a_, b_ in zip(slow.parameters(), q.parameters()):
                        a_.lerp_(b_, .005)
        curve.append(float(game.total.mean()))
        if log and (g + 1) % 100 == 0:
            log(f"  {g + 1} groups, places gained {np.mean(curve[-50:]):.2f}, stops {game.race.sets[:, game.car].mean() - 1:.2f}")
    return q, curve


def train_ppo(seed, groups=GROUPS, log=None):
    """Clipped policy gradient. Four race groups per update, illegal actions have probability zero."""
    import torch
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    actor, critic = net(IN, 6), net(IN, 1)
    with torch.no_grad():  # a start that stops about once in thirty laps instead of on most of them
        actor[1].weight.mul_(.01)
        actor[1].bias.copy_(torch.tensor([4.5, 0, 0, 0, 0, 0]))
    opt = torch.optim.Adam([*actor.parameters(), *critic.parameters()], 5e-4)
    curve, updates = [], groups // 4
    for u in range(updates):
        keep = []
        for g in range(4):
            game = Pits(*training_race(seed * 10_000 + 4 * u + g))
            s, m, steps = game.observe(), game.mask(), []
            while not game.done.all():
                live = ~game.done
                with torch.no_grad():
                    x = torch.from_numpy(s)
                    logp = torch.log_softmax(masked(actor(x), torch.from_numpy(m)), 1)
                    v = critic(x)[:, 0].numpy()
                a = (logp.numpy() + rng.gumbel(size=m.shape)).argmax(1)
                reward, ended = game.step(a)
                steps.append((s, m, a, logp.numpy()[np.arange(len(a)), a], v, reward_for_training(game, reward, ended), live))
                s, m = game.observe(), game.mask()
            curve.append(float(game.total.mean()))
            gain, later, on = np.zeros(BATCH), np.zeros(BATCH), np.zeros(BATCH, bool)
            for s_, m_, a_, l_, v_, r_, live in reversed(steps):  # `on`: the race of this row goes on after the step
                delta = r_ + np.where(on, later, 0) - v_
                gain = np.where(live, delta + .95 * np.where(on, gain, 0), 0)
                keep.append((s_[live], m_[live], a_[live], l_[live], gain[live], (gain + v_)[live]))
                later, on = v_, live
        S, M, A, L, G, V = (torch.from_numpy(np.concatenate([k[i] for k in keep])) for i in range(6))
        G, V, L = ((G - G.mean()) / (G.std() + 1e-6)).float(), V.float(), L.float()
        for _ in range(4):
            for j in torch.from_numpy(rng.permutation(len(S))).split(1024):
                logp = torch.log_softmax(masked(actor(S[j]), M[j]), 1)
                ratio = (logp.gather(1, A[j][:, None])[:, 0] - L[j]).exp()
                entropy = -(logp.exp() * logp.clamp(min=-30)).sum(1).mean()
                loss = -torch.minimum(ratio * G[j], ratio.clamp(.8, 1.2) * G[j]).mean() + .5 * ((critic(S[j])[:, 0] - V[j]) ** 2).mean() - .005 * (1 - u / updates) * entropy
                opt.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_([*actor.parameters(), *critic.parameters()], .5)
                opt.step()
        if log and (u + 1) % 25 == 0:
            log(f"  {4 * u + 4} groups, places gained {np.mean(curve[-40:]):.2f}, stops {game.race.sets[:, game.car].mean() - 1:.2f}")
    return actor, curve


# ---------------------------------------------------------------- learning from real laps
@lru_cache(maxsize=1)
def real_laps():
    """What 2023 and 2024 teams saw and did, in the SIMPLE part of an observation. One row per car and lap.

    The compound is unknown in these seasons, so the action is only: stop at the end of the running lap or not."""
    _, F = world()
    out = {k: [] for k in ("s", "a", "r", "end", "s2")}
    for d, f in zip(dataset(rule="v7", at_start=True)[:full_study.DEV], F):
        X, alive, T = d["X"].astype(float), d["alive"], len(d["X"])
        loss = np.median(f["losses"][0][~f["losses"][1]]) if (~f["losses"][1]).any() else 23.
        c = lambda n: X[..., AT[n]]
        slow = f["slow"][1:T + 1]  # the lap under way, as the pit wall sees it
        stopped = ((c("stops") > 0) & alive).sum(1, keepdims=True) / np.maximum(alive.sum(1, keepdims=True), 1)
        cols = dict(laps_left=(c("laps_left") - 1) / 78, progress=(d["total"] - c("laps_left") + 1) / d["total"], stint=c("since_stop") / 40, stops_owed=(c("stops") == 0) / 2, stops=c("stops") / 3, caution=np.broadcast_to(slow[:, None], alive.shape),
                    place=(c("pos") + 1) / 20, gap_ahead=np.where(c("pos") == 0, 30, c("gap_ahead").clip(0, 30)) / 30, gap_behind=c("gap_behind").clip(0, 30) / 30, gap_leader=c("gap").clip(0, 120) / 60, cars_that_stopped=np.broadcast_to(stopped, alive.shape))
        S = np.stack([cols[n] for n in env.SIMPLE], -1).astype(np.float32)
        time_ = np.where(alive, c("gap") + (c("stops") == 0) * loss, 1e6)
        phi = np.argsort(np.argsort(time_ + c("pos") * 1e-6, 1), 1) + 1.
        for i in range(alive.shape[1]):
            for t in range(T):
                if not alive[t, i] or not np.isfinite(d["pit_next"][t, i]):
                    continue
                more = t + 1 < T and alive[t + 1, i]
                gone = not more and d["dnf"][i]
                out["s"].append(S[t, i])
                out["a"].append(int(d["pit_next"][t, i]))
                out["r"].append((phi[t, i] - (phi[t + 1, i] if more else d["final"][i])) / SCALE * (not gone))
                out["end"].append(not more)
                out["s2"].append(S[t + 1, i] if more else S[t, i])
    return {k: np.array(v, np.int64 if k == "a" else np.float32) for k, v in out.items()}


def train_imitation(seed, log=None, steps=6000):
    """The chance that a real team stops now, by logistic loss."""
    import torch
    import torch.nn.functional as F
    torch.manual_seed(seed)
    D, rng = real_laps(), np.random.default_rng(seed)
    q = net(len(env.SIMPLE), 1)
    opt = torch.optim.AdamW(q.parameters(), 1e-3, weight_decay=.01)
    for _ in range(steps):
        j = rng.integers(0, len(D["a"]), 256)
        loss = F.binary_cross_entropy_with_logits(q(torch.from_numpy(D["s"][j]))[:, 0], torch.from_numpy(D["a"][j]).float())
        opt.zero_grad()
        loss.backward()
        opt.step()
    return q, []


def train_offline(seed, log=None, steps=8000, alpha=1.):
    """Conservative Q-learning on real laps: double Q-learning plus a price on choices that teams did not make."""
    import torch
    import torch.nn.functional as F
    torch.manual_seed(seed)
    D, rng = real_laps(), np.random.default_rng(seed)
    q, slow = net(len(env.SIMPLE), 2), net(len(env.SIMPLE), 2)
    slow.load_state_dict(q.state_dict())
    opt = torch.optim.Adam(q.parameters(), 5e-4)
    for _ in range(steps):
        j = rng.integers(0, len(D["a"]), 256)
        s, a, r, end, s2 = (torch.from_numpy(D[k][j]) for k in ("s", "a", "r", "end", "s2"))
        with torch.no_grad():
            target = r + (1 - end) * slow(s2).gather(1, q(s2).argmax(1, keepdim=True))[:, 0]
        now = q(s)
        taken = now.gather(1, a[:, None])[:, 0]
        loss = F.smooth_l1_loss(taken, target) + alpha * (torch.logsumexp(now, 1) - taken).mean()
        opt.zero_grad()
        loss.backward()
        opt.step()
        with torch.no_grad():
            for a_, b_ in zip(slow.parameters(), q.parameters()):
                a_.lerp_(b_, .005)
    return q, []


TRAIN = {"DQN": train_dqn, "Double DQN": lambda s, **k: train_dqn(s, double=True, **k), "Dueling DQN": lambda s, **k: train_dqn(s, double=True, dueling=True, **k), "PPO": lambda s, **k: train_ppo(s, groups=LONGER, **k), "Imitation": train_imitation, "Offline": train_offline}
SHAPES = {"DQN": (IN, 6), "Double DQN": (IN, 6), "Dueling DQN": (IN, 6, True), "PPO": (IN, 6), "Imitation": (len(env.SIMPLE), 1), "Offline": (len(env.SIMPLE), 2)}


# ---------------------------------------------------------------- policies: a function of the game that returns an action per race
def lawful(action, mask):
    """Replace a choice the rules forbid: stay if that is legal, otherwise hard, medium or soft."""
    fallback = np.where(mask[:, 0], 0, np.where(mask[:, 3], 3, np.where(mask[:, 2], 2, 1)))
    return np.where(mask[np.arange(len(mask)), action], action, fallback)


def learned(method, model, seed=0):
    import torch
    rng = np.random.default_rng([seed, 5])

    def act(game):
        s, m = game.observe(), game.mask()
        with torch.no_grad():
            if method in ("Imitation", "Offline"):
                q = model(torch.from_numpy(env.simple(s))).numpy()
                stop = rng.random(len(s)) < 1 / (1 + np.exp(-q[:, 0])) if method == "Imitation" else q[:, 1] > q[:, 0]
                return lawful(np.where(stop, game.race.next_tyre()[:, game.car] + 1, 0), m)
            return masked(model(torch.from_numpy(s)), torch.from_numpy(m)).argmax(1).numpy()
    return act


def planned(plan):
    """Fixed stops [(lap, compound index)]. The rules may still force one more."""
    laps = dict(plan)
    return lambda game: lawful(np.full(game.race.n, laps.get(game.race.lap, -1) + 1), game.mask())


def halfway(race, car):
    n = max(race.rules.sets, 2)
    start = int(race.tyre[0, car])
    order = [c for c in (2, 1, 0) if c != start]
    return [(round(race.scheduled * (i + 1) / n), order[i % 2]) for i in range(n - 1)]


def by_hand(game):
    """Stop when a stop is owed and a caution makes it cheap or half the race is done. Stop again only under a safety car on old tyres."""
    r, car = game.race, game.car
    share, caution = r.lap / r.last, (r.kind > 0)
    due = r.needed()[:, car] > 0
    old = (r.age[:, car] > .35 * r.scheduled) & (share < .75) & ((r.kind == full.SC) | (r.kind == full.RED))
    go = (due & ((caution & (share > .2)) | (share >= .5))) | old
    return lawful(np.where(go, r.next_tyre()[:, car] + 1, 0), game.mask())


def costs(race):
    """The simulator's own averages in the form of the planner. It does not know traffic or the wear of the day."""
    p = race.p
    k, stay = p.kinds[:2] / p.kinds[:2].sum(), 1 - 1 / p.lengths[:2]
    starts = p.caution * p.circuit_caution.get(race.circuit, 1.) + p.caution_retired * p.retire * race.m
    return planner.Costs(tuple(map(float, race.beta)), race.unit * 100, float(race.loss), float(p.pit_slow), float(starts), float(k @ stay))


def dynamic(race, car):
    """Exact plan that reacts to each caution, `planner.solve`. After a red flag it takes the best tyre for free."""
    c = costs(race)
    value, act = planner.solve(0, race.scheduled, c, race.rules, 0)

    def policy(game):
        r = game.race
        k, i, a = r.lap, r.tyre[:, car], r.age[:, car]
        m, s = r.used[:, car], np.minimum(r.sets[:, car], r.rules.sets) - 1
        if k >= r.scheduled:
            return lawful(np.zeros(r.n, int), game.mask())
        choice = act[k][(r.kind > 0).astype(int), i, a, m, s].astype(int) + 1
        red = r.kind == full.RED
        if red.any():
            more = np.minimum(s + 1, r.rules.sets - 1)
            stay = value[k + 1][1, i, a + 1, m, s]
            new = np.stack([value[k + 1][1, j, 0, AFTER[m, j], more] for j in range(3)], 1)
            choice = np.where(red, np.where(new.min(1) < stay, new.argmin(1) + 1, 0), choice)
        return lawful(choice, game.mask())
    return policy


def best_fixed(race, car):
    start = planner.DRY[int(race.tyre[0, car])]
    plans = planner.fixed(0, race.scheduled, costs(race), race.rules, start, 0, [start])
    return [(k, planner.DRY.index(c)) for k, c in min(plans.values(), key=lambda v: v[0])[1]]


def searched(make, car, seed=900_000):
    """Monte Carlo: the plan with the best average place in imagined races. `make(seed, draws)` builds the same start with other luck."""
    r = make(seed, 1)
    total, start, need = r.scheduled, int(r.tyre[0, car]), max(r.rules.sets - 1, 1)
    at = lambda shares: [max(1, min(total - 1, round(total * x))) for x in shares]
    tries = [[(k, c)] for k in at((.2, .3, .4, .5, .6, .7, .8)) for c in (1, 2) if c != start]
    tries += [list(zip(at(x), c)) for x in ((.2, .5), (.25, .6), (.3, .65), (.35, .7), (.45, .8)) for c in ((1, 2), (2, 1), (2, 2), (2, 0)) if len({start, *c}) > 1]
    tries += [list(zip(at((.2, .45, .72)), c)) for c in ((1, 2, 1), (2, 1, 0))]
    tries = [t for t in tries if len(t) >= need]
    if r.rules.max_laps:
        tries = [t for t in tries if max(b - a for a, b in zip([0, *(k for k, _ in t)], [*(k for k, _ in t), total])) <= r.rules.max_laps]
    mean = lambda t, n, s: finish(Pits(make(s, n), car), planned(t))["place"].mean()
    if not tries:
        return best_fixed(r, car)
    short = sorted(tries, key=lambda t: mean(t, 80, seed))[:6]
    return min(short, key=lambda t: mean(t, 300, seed + 1))


def finish(game, policy):
    """Play to the flag and keep the books that the checks for cheating need."""
    r, car = game.race, game.car
    n = r.n
    books = {k: np.zeros(n) for k in ("stops", "under_caution", "free", "late", "short")}
    while r.on.any():
        a = np.where(game.done, 0, policy(game))
        box = a > 0
        for k, v in dict(stops=box, under_caution=box & ((r.kind == full.SC) | (r.kind == full.VSC)), free=box & (r.kind == full.RED), late=box & (r.last - r.lap < 5), short=box & (r.age[:, car] < 4)).items():
            books[k] += v
        game.step(a)
    return dict(place=r.places()[:, car].astype(float), lost=r.lost[:, car], **books)


# ---------------------------------------------------------------- the comparison
@lru_cache(maxsize=1)
def events():
    """Dry races of 2025 and 2026 with three cars each that saw the flag, their first tyre and their real stops."""
    _, F = world()
    stints, out = load("stints"), []
    wet = set(stints[stints.compound.isin(["INTERMEDIATE", "WET"])].session_key)
    for f in F[full_study.DEV:]:
        if f["session_key"] in wet:
            continue
        s = stints[stints.session_key == f["session_key"]]
        numbers = load("results")
        numbers = numbers[(numbers.season == f["season"]) & (numbers["round"] == f["round"])].set_index("code").driver_number
        ran = [i for i in range(f["cars"]) if i not in f["retired"]]
        picks = []
        for want in (1, 9, 16):
            i = min((i for i in ran if i not in [c for c, *_ in picks]), key=lambda i: abs(f["grid"][i] - want))
            mine = s[(s.driver_number == numbers[f["codes"][i]]) & s.compound.isin(full.COMPOUNDS[:3])].sort_values("lap_start")
            if len(mine) and mine.lap_start.iloc[0] == 1:
                plan = [(int(k) - 1, full.COMPOUNDS.index(c)) for k, c in zip(mine.lap_start[1:], mine.compound[1:]) if 1 < k <= f["scheduled"]]
                picks.append((i, full.COMPOUNDS.index(mine.compound.iloc[0]), plan))
        out.append((f, picks))
    return out


def start(f, car, tyre, p, seed, draws, **kw):
    r = full_study.setup(f, p, draws, seed, **kw)
    r.tyre[:, car], r.used[:, car] = tyre, 1 << tyre
    return r


def models():
    import torch
    out = {}
    for name in METHODS:
        for s in SEEDS:
            m = net(*SHAPES[name])
            m.load_state_dict(torch.load(FOLDER / f"{name.replace(' ', '_')}_{s}.pt", weights_only=True))
            out[name, s] = learned(name, m.eval(), s)
    return out


def rate(changes=None, draws=DRAWS, everyone=True, bend=None, log=print):
    """[race] results of every policy. `changes` alters the simulator that is played, never what a policy was told or trained on."""
    p, _ = world()
    played, nets, rows = replace(p, **(changes or {})), models(), {}
    for n, (f, picks) in enumerate(events()):
        t = time.time()
        for car, tyre, real in picks if everyone else picks[1:2]:
            seed = 5_000_000 + 1000 * n + car
            make = lambda s, d, q=p, f=f, car=car, tyre=tyre: start(f, car, tyre, q, s, d)
            told = make(1, 1)
            policies = {REFERENCE: dynamic(told, car), "Dynamic programming, fixed": planned(best_fixed(told, car)), "One stop at half distance": planned(halfway(told, car)), "Rule by hand": by_hand}
            if everyone:
                policies |= {"What the team did": planned(real), "Monte Carlo search": planned(searched(make, car)), "Usual habits of teams": None}
            for name, policy in {**policies, **nets}.items():
                r = start(f, car, tyre, played, seed, draws, bend=bend)
                if policy is None:
                    full.run(r)
                    got = dict(place=r.places()[:, car].astype(float), lost=r.lost[:, car], stops=r.sets[:, car] - 1.)
                else:
                    got = finish(Pits(r, car), policy)
                rows.setdefault(name, []).append((n, {k: float(v.mean()) for k, v in got.items()}))
        if log:
            log(f"{f['season']} {f['circuit']}: {time.time() - t:.0f} s")
    races = len(events())
    by_race = {name: {k: np.array([np.mean([v[k] for m, v in r if m == n]) for n in range(races)]) for k in r[0][1]} for name, r in rows.items()}
    return by_race


def table(by_race, books=True):
    base, out = by_race[REFERENCE]["place"], {}
    names = [k for k in by_race if isinstance(k, str)]
    for name in (*names, *METHODS):
        seeds = [by_race[name, s] for s in SEEDS] if name in METHODS else [by_race[name]]
        place = np.mean([s["place"] for s in seeds], 0)
        out[name] = dict(place=float(place.mean()), vs_dp=paired(place, base), by_season={str(y): float((place - base)[[f["season"] == y for f, _ in events()]].mean()) for y in (2025, 2026)})
        if len(seeds) > 1:
            out[name]["seeds"] = [float((s["place"] - base).mean()) for s in seeds]
        if books:
            out[name]["books"] = {k: float(np.mean([s[k] for s in seeds])) for k in seeds[0] if k != "place"}
    return dict(sorted(out.items(), key=lambda kv: kv[1]["place"]))


def train(log=print):
    import torch
    torch.set_num_threads(1)
    FOLDER.mkdir(parents=True, exist_ok=True)
    book = json.loads(FILE.read_text()).get("training", {}) if FILE.exists() else {}
    for name in METHODS:
        for s in SEEDS:
            file = FOLDER / f"{name.replace(' ', '_')}_{s}.pt"
            if file.exists():
                continue
            t = time.time()
            m, curve = TRAIN[name](s, log=log if s == 0 else None)
            torch.save(m.state_dict(), file)
            k = max(len(curve) // 10, 1)
            book.setdefault(name, {})[str(s)] = dict(seconds=round(time.time() - t), weights=sum(v.numel() for v in m.parameters()), places_gained=[round(float(np.mean(curve[i:i + k])), 2) for i in range(0, len(curve), k)])
            log(f"{name} seed {s}: {time.time() - t:.0f} s")
            note(training=book, training_setup=dict(pilot={"note": "average place on 24 training grids, one seed", "Double DQN, 300 groups": 8.94, "Double DQN, 900 groups": 9.42, "PPO, 300 groups": 8.65, "PPO, 900 groups": 8.62, "Dynamic programming, reacts": 8.08}, races=GROUPS * BATCH, races_ppo=LONGER * BATCH, laps_from_real_races=len(real_laps()["a"]), layers=[HIDDEN, HIDDEN], seeds=len(SEEDS)))


def compare():
    r = rate()
    t = table(r)
    note(comparison=dict(races=len(events()), cars=sum(len(p) for _, p in events()), draws=DRAWS, reference=REFERENCE, results=t, intervals="95%, races resampled, learned methods averaged over seeds first"))
    for k, v in t.items():
        print(f"{k:32s} {v['place']:.2f} {v['vs_dp']['mean']:+.2f} ({v['vs_dp']['low']:+.2f} to {v['vs_dp']['high']:+.2f})", v.get("seeds") and np.round(v["seeds"], 2), {a: round(b, 2) for a, b in v["books"].items()})


def stress():
    p, _ = world()
    cases = {"passing half as easy": dict(changes=dict(passing=(p.passing[0] - np.log(2), p.passing[1]))), "stops 5 s dearer than told": dict(changes=dict(pit_errors=p.pit_errors + 5)), "wear levels off": dict(bend=20.)}
    out = {}
    for name, kw in cases.items():
        t = table(rate(everyone=False, draws=150, log=None, **kw), books=False)
        out[name] = {k: v["vs_dp"] for k, v in t.items()}
        print(name, {k: round(v["mean"], 2) for k, v in out[name].items()}, flush=True)
        note(stress=dict(draws=150, cars="one per race, middle of the grid", results=out))


def audit():
    """What the two older learners do, counted."""
    import sys as system

    from ..config import ROOT, load_model
    from . import agent as old
    from . import race as short
    dev = [d for d in dataset() if d["season"] <= 2024]
    p, a = load_model("simulator.pkl"), load_model("pit_agent.pkl")
    rows = []
    for n, s in enumerate(old.starts(dev[32:], 42, 2)):
        seen = []

        def play(state, seen=seen):
            go = a.act(state)
            seen.append((state, go))
            return go
        short.simulate(p, s["X"], s["alive"], s["circuit"], s["lap_time"], 200, seed=50_000 + n, policy={s["car"]: play})
        S, G = np.array([x for x, _ in seen]), np.array([x for _, x in seen])
        rows.append((G.sum(0).mean(), (G & (S[..., 4] > 0)).sum() / max(G.sum(), 1), (G & (S[..., 2] < 5)).sum() / max(G.sum(), 1), (G & (S[..., 0] < 6)).sum() / max(G.sum(), 1), (S[..., 4] > 0).mean()))
    m = np.mean(rows, 0)
    agent = dict(stops=float(m[0]), share_under_caution=float(m[1]), share_on_tyres_under_5_laps=float(m[2]), share_in_last_6_laps=float(m[3]), laps_under_caution=float(m[4]))
    system.path.insert(0, str(ROOT))
    import double_dqn as v4
    z = np.load(ROOT / "data" / "v4" / "double_dqn.npz")
    w, world4 = [z[k] for k in z.files], v4.world(9083, 512)
    tyre, age, stops, last, used = world4["initial"], np.zeros(512), np.zeros(512), np.zeros(512), [set([int(t)]) for t in world4["initial"]]
    for t in range(v4.L):
        act = v4.net(v4.features(v4.L - t, age, tyre, world4["wet"][t], world4["neutral"][t], world4["wear"]), w)[2].argmax(1)
        stops += act > 0
        last += (act > 0) & (t >= v4.L - 1)
        tyre, age, _ = v4.step(tyre, age, act, world4["wet"][t], world4["neutral"][t], world4["wear"], world4["loss"][t])
        for i in range(512):
            used[i].add(int(tyre[i]))
    dry = ~world4["wet"].any(0)
    one = np.array([len(u) < 2 for u in used])
    v4_out = dict(stops=float(stops.mean()), stops_on_last_lap=int(last.sum()), dry_races=int(dry.sum()), dry_races_with_one_compound=int((one & dry).sum()))
    note(audit=dict(pit_agent=agent, v4_double_dqn=v4_out))
    print(agent, v4_out)


STEPS = dict(audit=audit, train=train, compare=compare, stress=stress)

if __name__ == "__main__":
    warnings.filterwarnings("ignore")
    for step in sys.argv[1:] or STEPS:
        STEPS[step]()
