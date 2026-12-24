"""Lap-by-lap race simulator for the whole field.

Each draw carries every car's race time. A lap adds pace, tyre wear and noise, then stops, cautions, retirements and traffic:
a faster car behind another only gets past with a fitted probability, otherwise it is held behind.
All parameters come from `fit`, which reads completed training races only.
"""
from dataclasses import dataclass, field

import numpy as np

from ..features import FEATURES, NOMINAL
from ..pits import PitTable

I = {n: i for i, n in enumerate(FEATURES)}
PACE = ("pace3", "pace10", "form_driver", "form_team", "form_grid", "since_stop", "gap_ahead")
HOLD = .5  # seconds behind a car that could not be passed


def pace_inputs(X):
    x = X[..., [I[n] for n in PACE]].astype(float)
    late = X[..., [I["progress"]]]
    x[..., -1] = x[..., -1] < 1.5  # held up now
    return np.concatenate([x, x[..., :5] * late], -1)


@dataclass
class Parameters:
    pace: np.ndarray            # ridge weights for future pace, % of lap time against the field
    centre: np.ndarray
    scale: np.ndarray
    pace_sd: float              # error of that estimate, lasts the whole race
    lap_sd: float               # lap-to-lap noise, %
    wear: float                 # % of lap time per lap of tyre age
    passing: tuple[float, float]  # logit of a pass per lap: intercept, per % of pace advantage
    caution_rate: float
    caution_laps: float
    retire: float               # per car and lap
    pit_loss: dict[str, float]
    pit_loss_mean: float
    pit_loss_caution: float
    pits: PitTable
    source: str = ""
    counts: dict = field(default_factory=dict)


def fit(races, wear=.05, pit_loss=None):
    """`wear` comes from tyres.py and `pit_loss` = (by circuit, overall, under caution) from strategy.py, both fitted on earlier seasons."""
    from sklearn.linear_model import LogisticRegression, Ridge
    x, y, w, noise, px, py, twice = [], [], [], [], [], [], []
    onset = laps = neutral = gone = car_laps = 0
    for d in races:
        X, alive = d["X"], d["alive"]
        T = len(X)
        if T > 14:
            now, later = np.arange(2, T - 11), np.arange(13, T)  # the ten-lap pace window at `later` starts after `now`
            keep = alive[now] & alive[later] & (np.abs(X[later][..., I["pace10"]]) < 5)
            x.append(pace_inputs(X[now])[keep])
            y.append(X[later][..., I["pace10"]][keep])
            w.append(np.full(keep.sum(), 1000 / keep.sum()))
        if T > 25:  # the same forecast against two later windows that share no lap
            now, one, two = np.arange(2, T - 22), np.arange(13, T - 11), np.arange(24, T)
            keep = alive[now] & alive[one] & alive[two] & (np.abs(X[one][..., I["pace10"]]) < 5) & (np.abs(X[two][..., I["pace10"]]) < 5)
            twice.append((pace_inputs(X[now])[keep], X[one][..., I["pace10"]][keep], X[two][..., I["pace10"]][keep]))
        green = alive & (X[..., I["neutral"]] == 0) & (X[..., I["since_stop"]] > 2) & (np.abs(X[..., I["last_lap"]]) < 5)
        noise.append((X[..., I["last_lap"]] - X[..., I["pace3"]])[green])
        n = X[:, 0, I["neutral"]] > 0
        onset += int((n[1:] & ~n[:-1]).sum())
        neutral += int(n.sum())
        laps += T
        gone += int(d["dnf"].sum())
        car_laps += int(alive.sum())
        for t in range(3, T - 1):
            order = np.argsort(np.where(alive[t], X[t, :, I["pos"]], 99))[:int(alive[t].sum())]
            same = X[t + 1, :, I["stops"]] == X[t, :, I["stops"]]
            for a, b in zip(order, order[1:]):
                if X[t, b, I["gap_ahead"]] < 1.5 and same[a] and same[b] and alive[t + 1, a] and alive[t + 1, b] and not n[t + 1] and not n[t]:
                    px.append(X[t, a, I["pace10"]] - X[t, b, I["pace10"]])
                    py.append(X[t + 1, b, I["pos"]] < X[t + 1, a, I["pos"]])
    x, y, w = np.concatenate(x), np.concatenate(y), np.concatenate(w)
    centre, scale = x.mean(0), x.std(0) + 1e-9
    model = Ridge(alpha=500.).fit((x - centre) / scale, y, sample_weight=w)
    # Only the part of the error shared by both windows lasts. The rest is short-term and is covered by the lap noise.
    shared = [np.clip(model.predict((a - centre) / scale)[:, None] - np.column_stack([b, c]), -2, 2) for a, b, c in twice]
    lasting = np.sqrt(max(np.mean([(e[:, 0] * e[:, 1]).mean() for e in shared]), 1e-4))
    passing = LogisticRegression(C=1.).fit(np.clip(np.array(px)[:, None], -2, 2), py)
    table, overall, caution = pit_loss or ({}, 22., 12.)
    return Parameters(pace=np.r_[model.intercept_, model.coef_], centre=centre, scale=scale, pace_sd=float(lasting), lap_sd=float(1.48 * np.median(np.abs(np.concatenate(noise)))), wear=wear,
                      passing=(float(passing.intercept_[0]), float(passing.coef_[0, 0])), caution_rate=onset / laps, caution_laps=max(neutral / max(onset, 1), 1.), retire=gone / car_laps,
                      pit_loss=table, pit_loss_mean=overall, pit_loss_caution=caution, pits=PitTable().fit(races), source=f"{len(races)} races", counts=dict(passes=int(np.sum(py)), chances=len(py), cautions=onset, laps=laps))


def simulate(p, X, alive, circuit, lap_time=90., draws=1000, seed=0, policy=None, trace=False, total=None, lap=None):
    """Run the rest of the race from one snapshot, taken after `lap` of `total` laps. Both default to the circuit's distance and the snapshot.

    X [car, feature] and alive [car] are the state at a cut. `policy` maps a car index to the laps on which it must stop, or to a
    function of its own state (see `view`). That car then ignores the fitted stopping habits. Returns finishing positions [draw, car], and the gap traces when asked.
    """
    rng = np.random.default_rng(seed)
    m, total = len(X), total or NOMINAL[circuit]
    lap = total - int(X[0, I["laps_left"]]) if lap is None else lap
    if not 0 <= lap < total:
        raise ValueError(f"no racing lap left: lap {lap} of {total}")
    z = np.column_stack([np.ones(m), (pace_inputs(X) - p.centre) / p.scale])
    unit = lap_time / 100
    base = z @ p.pace + rng.normal(0, p.pace_sd, (draws, m))
    time = np.where(alive, X[:, I["gap"]], 1e6) + np.zeros((draws, m))
    age = np.tile(X[:, I["since_stop"]].astype(float), (draws, 1))
    age0 = age.mean(1, keepdims=True)
    stops = np.tile(X[:, I["stops"]].astype(int), (draws, 1))
    running = np.tile(alive, (draws, 1))
    caution = np.where(rng.random(draws) < 1 - 1 / p.caution_laps, 1, 0) * int(X[0, I["neutral"]] > 0)
    loss_green = p.pit_loss.get(circuit, p.pit_loss_mean)
    out_order = np.zeros((draws, m))  # retired cars finish behind, in reverse order of retirement
    fixed = policy or {}
    rows = np.arange(draws)[:, None]
    history = []
    for k in range(lap + 1, total + 1):
        start = (caution == 0) & (rng.random(draws) < p.caution_rate)
        caution = np.where(start, 1, np.where((caution > 0) & (rng.random(draws) < 1 / p.caution_laps), 0, caution))
        slow = caution > 0
        retire = running & (rng.random((draws, m)) < p.retire)
        out_order = np.where(retire, k, out_order)
        running &= ~retire
        # Traffic is judged on the order at the start of the lap.
        order = np.argsort(np.where(running, time, 1e7), 1)
        # Pace without tyre age was measured on the tyres of the moment, so only the change since then adds wear.
        advance = (base + p.wear * (age - age0) + rng.normal(0, p.lap_sd, (draws, m))) * unit
        advance = np.where(slow[:, None], 0, advance)
        fresh = time + advance
        cell = (np.minimum(age // 5, 8).astype(int), min(int((k - 1) / total * 5), 4), slow.astype(int)[:, None])
        chance = p.pits.rate[cell]
        chance = np.where(k > total - 2, 0, chance)
        chance = np.where((stops == 0) & (k >= total - 6) & (k <= total - 2), np.maximum(chance, .4), chance)  # two dry compounds are required
        box = running & (rng.random((draws, m)) < chance)
        for car, when in fixed.items():
            box[:, car] = running[:, car] & ((k in when) if not callable(when) else when(view(k, total, car, time, running, age, stops, slow)))
        box &= k < total  # the last lap ends at the flag, so nobody can stop at the end of it
        before, after = np.take_along_axis(time, order, 1), np.take_along_axis(fresh, order, 1)
        pace = np.take_along_axis(base + p.wear * (age - age0), order, 1)
        u = rng.random((draws, m))
        # `front_free` is the front car's time without traffic: only a car quicker than that has earned a chance to pass.
        front_t, front_free, front_pace = after[:, 0].copy(), after[:, 0].copy(), pace[:, 0].copy()
        for j in range(1, m):  # front to back: a car that catches the one ahead passes or is held
            own = after[:, j].copy()
            caught = own < front_t
            a, b = p.passing
            close = before[:, j] - before[:, j - 1] < 1.5
            ease = 1 / (1 + np.exp(-(a + b * np.clip(front_pace - pace[:, j], -2, 2))))
            get_by = (own < front_free) & ((u[:, j] < ease * np.where(close, 1, 2)) & ~slow)
            held = caught & ~get_by
            after[:, j] = np.where(held, front_t + HOLD, after[:, j])
            new_front = after[:, j] >= front_t
            front_t = np.where(new_front, after[:, j], front_t)
            front_free = np.where(new_front, own, front_free)
            front_pace = np.where(new_front, pace[:, j], front_pace)
        fresh[rows, order] = after
        if slow.any():  # the field closes up behind the safety car
            rank = np.argsort(np.argsort(np.where(running, fresh, 1e7), 1), 1)
            lead = np.where(running, fresh, 1e7).min(1, keepdims=True)
            fresh = np.where(slow[:, None], lead + np.minimum(fresh - lead, np.maximum((fresh - lead) * .45, rank * .8)), fresh)
        cost = np.where(slow[:, None], p.pit_loss_caution, loss_green) + rng.normal(0, 1.2, (draws, m))
        time = np.where(box, fresh + cost, fresh)
        age = np.where(box, 0, age + 1)
        age0 = age0 + 1  # keeps wear relative: everyone ages one lap per lap
        stops += box
        time = np.where(running, time, 1e6)
        if trace:
            history.append((time - np.where(running, time, 1e7).min(1, keepdims=True)).astype("f4"))
    score = np.where(running, time, 1e7 - out_order * 1e3 + rng.random((draws, m)))
    score[:, ~alive] = 1e8 + np.arange((~alive).sum())
    finish = np.argsort(np.argsort(score, 1), 1) + 1
    return (finish, np.array(history), stops) if trace else finish


STATE = ("laps_left", "progress", "age", "stops", "caution", "position", "gap_ahead", "gap_behind")


def view(k, total, car, time, running, age, stops, slow):
    """What a strategist sees at the start of lap k for one car, one row per draw."""
    mine = time[:, [car]]
    others = np.where(running, time, np.nan)
    others[:, car] = np.nan
    ahead, behind = np.where(others < mine, mine - others, np.inf).min(1), np.where(others >= mine, others - mine, np.inf).min(1)
    return np.column_stack([np.full(len(mine), total - k), np.full(len(mine), k / total), age[:, car], stops[:, car], slow, (others < mine).sum(1) + 1, np.minimum(ahead, 40), np.minimum(behind, 40)])


def chances(finish):
    return dict(win=(finish == 1).mean(0), podium=(finish <= 3).mean(0), points=(finish <= 10).mean(0), position=finish.mean(0))
