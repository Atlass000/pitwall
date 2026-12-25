"""What a car SHOULD do: exact dynamic programming over lap, tyre age, compound, compounds used and caution. The forecast of what teams do is in horizon.py.

Time is counted against a car that always had a fresh medium. A lap on tyre i of age a costs offset(i) + wear(i) * a percent of lap time.
A lap under a safety car costs nothing extra, because the whole field drives slowly. A stop at the end of a lap costs the pit loss, less under caution.
A stop is possible at the end of laps now+1 to total-1. The last lap ends at the flag, so it never has one.
"""
from dataclasses import dataclass, replace

import numpy as np

from .strategy import DRY, plan_cost

NEVER = 1e9  # cost of breaking a rule
FULL = 7     # all three dry compounds used
STAY_SLOW = .75  # a caution lasts four laps on average, as in the V6 planner


@dataclass(frozen=True)
class Rules:
    kinds: int = 2                # different dry compounds a car must use
    sets: int = 1                 # sets of tyres a car must use
    max_laps: int | None = None   # longest life of one set, earlier laps included


@dataclass(frozen=True)
class Costs:
    beta: tuple                   # trend, soft offset, hard offset, wear of soft, medium and hard, in % of lap time
    lap: float                    # seconds per lap
    stop: float
    stop_slow: float
    slow_starts: float            # chance per lap that a caution begins
    slow_stays: float = STAY_SLOW

    def offset(self):
        return np.array([self.beta[1], 0., self.beta[2]]) * self.lap / 100

    def wear(self):
        """Tyres are never assumed to get faster with age, even where a noisy fit says so."""
        return np.maximum(np.array(self.beta[3:6]), 0) * self.lap / 100


# Before any tyre record: all compounds equal, wear as measured on 2023 and 2024 without knowing the compound (docs/SIMULATOR.md).
PLAIN = np.array([0., 0., 0., .054, .054, .054])
WORTH = 5  # how many races of evidence PLAIN counts for


def known_costs(q, lap_time, worth=WORTH):
    """Costs from `strategy.parameters`, which reads earlier races only. A few races give wild wear rates, so they are steadied toward PLAIN."""
    beta, n = np.array(q["beta"], float), q["races"]
    beta[1:] = (n * beta[1:] + worth * PLAIN[1:]) / (n + worth)
    return Costs(tuple(map(float, beta)), float(lap_time), float(q["pit_loss"]), float(q["pit_loss_caution"]), float(q["caution"]["SC"] + q["caution"]["VSC"]))


# Rules of single events that the archive itself proves. See event_rules_evidence and docs/STRATEGY_V7.md.
EVENTS = {(2025, "monaco"): Rules(sets=3), (2025, "losail"): Rules(max_laps=25)}


def rules_for(season, circuit, used):
    """The two-compound rule lapses once a car has raced on wet-weather tyres."""
    r = EVENTS.get((season, circuit), Rules())
    return replace(r, kinds=1) if set(used) - set(DRY) else r


def bits(used):
    return sum(1 << DRY.index(c) for c in set(used) & set(DRY))


COUNT = np.array([bin(k).count("1") for k in range(8)])
AFTER = np.array([[m | 1 << k for k in range(3)] for m in range(8)])  # compounds used after fitting tyre k


def finish_cost(rules):
    """[compounds used, sets used]: zero where the rules are met at the flag."""
    ok = (COUNT[:, None] >= rules.kinds) & (np.arange(1, rules.sets + 1) >= rules.sets)[None]
    return np.where(ok, 0., NEVER)


def solve(lap, total, costs, rules, oldest):
    """Backward induction for a driver who sees each caution when it comes and may react to it.

    Returns (value, act). value[l][slow, tyre, age, used, sets] is the expected cost from the start of lap l to the flag, with `age` laps already on the set.
    act has the same shape and holds the choice at the end of lap l: -1 stay out, 0 to 2 fit that compound."""
    ages = oldest + total - lap + 2
    offset, wear = costs.offset(), costs.wear()
    run = offset[:, None] + wear[:, None] * np.arange(ages)
    if rules.max_laps:
        run = np.where(np.arange(ages) >= rules.max_laps, NEVER, run)
    slow_run = np.where(run >= NEVER, NEVER, 0.)
    lap_cost = np.stack([run, slow_run])[..., None, None]
    end = np.broadcast_to(finish_cost(rules), (2, 3, ages, 8, rules.sets))
    value, act = {}, {}
    value[total], act[total] = lap_cost + end, np.full(end.shape, -1, np.int8)
    more_sets = np.minimum(np.arange(rules.sets) + 1, rules.sets - 1)
    p = np.array([[1 - costs.slow_starts, costs.slow_starts], [1 - costs.slow_stays, costs.slow_stays]])
    loss = np.array([costs.stop, costs.stop_slow])
    for k in range(total - 1, lap, -1):
        later = np.tensordot(p, value[k + 1], 1)  # expected over the next lap's caution state
        stay = np.concatenate([later[:, :, 1:], np.full_like(later[:, :, :1], NEVER)], 2)
        fresh = np.stack([later[:, i, 0][:, AFTER[:, i]][:, :, more_sets] for i in range(3)], -1) + loss[:, None, None, None]  # [slow, used, sets, new tyre]
        pick, best = fresh.argmin(-1), fresh.min(-1)
        box = best[:, None, None] < stay - 1e-9
        act[k] = np.where(box, pick[:, None, None], -1).astype(np.int8)
        value[k] = lap_cost + np.where(box, best[:, None, None], stay)
    return value, act


def choices(lap, total, costs, rules, tyre, age, used, sets=1, slow=False):
    """The next decision, at the end of lap+1: expected cost to the flag of staying out and of fitting each compound."""
    if total - lap < 2:
        return None
    value, _ = solve(lap, total, costs, rules, age)
    m, s = bits(used), min(sets, rules.sets) - 1
    p = np.array([1 - costs.slow_stays, costs.slow_stays] if slow else [1 - costs.slow_starts, costs.slow_starts])
    k = lap + 2
    out = dict(stay=float(p @ value[k][:, DRY.index(tyre), age + 1, m, s]))
    for i, c in enumerate(DRY):
        out[c] = float((costs.stop_slow if slow else costs.stop) + p @ value[k][:, i, 0, AFTER[m, i], min(s + 1, rules.sets - 1)])
    return out


def slow_chance(lap, total, costs, slow):
    """Chance that lap l runs under caution, seen from now. Index 0 is lap+1."""
    p, out = float(slow), []
    for _ in range(total - lap):
        out.append(p)
        p = p * costs.slow_stays + (1 - p) * costs.slow_starts
    return np.array(out)


def fixed(lap, total, costs, rules, tyre, age, used, sets=1, slow=False, most=4):
    """Best plan with exactly n stops, for n = 0 to `most`, when the laps are fixed now and never changed. Exact, by the same recursion.

    Returns {n: (expected cost, [(lap, compound), ...])} for every n that has a legal plan."""
    left, i0, m0 = total - lap, DRY.index(tyre), bits(used)
    if left < 1:
        return {}
    p, ages = slow_chance(lap, total, costs, slow), age + left + 2
    offset, wear = costs.offset(), costs.wear()
    run = offset[:, None] + wear[:, None] * np.arange(ages)
    broken = np.arange(ages) >= (rules.max_laps or ages + 1)
    end = finish_cost(rules)
    more_sets = np.minimum(np.arange(rules.sets) + 1, rules.sets - 1)
    # after[n][tyre, age, used, sets] = cost from the start of a lap with n stops still to make
    lap_cost = lambda k: np.where(broken, NEVER, run * (1 - p[k - lap - 1]))[..., None, None]
    after = [lap_cost(total) + end if n == 0 else np.full((3, ages, 8, rules.sets), NEVER) for n in range(most + 1)]
    act = {}
    for k in range(total - 1, lap, -1):
        loss, now = costs.stop * (1 - p[k - lap - 1]) + costs.stop_slow * p[k - lap - 1], []
        for n in range(most + 1):
            stay = np.concatenate([after[n][:, 1:], np.full((3, 1, 8, rules.sets), NEVER)], 1)
            if n:
                fresh = np.stack([after[n - 1][i, 0][AFTER[:, i]][:, more_sets] for i in range(3)], -1) + loss
                box = fresh.min(-1)[None, None] < stay
                act[k, n] = np.where(box, fresh.argmin(-1)[None, None], -1).astype(np.int8)
                stay = np.where(box, fresh.min(-1)[None, None], stay)
            now.append(np.minimum(lap_cost(k) + stay, NEVER))
        after = now
    out = {}
    for n in range(most + 1):
        cost = float(after[n][i0, age, m0, min(sets, rules.sets) - 1])
        if cost >= NEVER / 2:
            continue
        plan, i, a, m, s, need = [], i0, age, m0, min(sets, rules.sets) - 1, n
        for k in range(lap + 1, total):
            c = act[k, need][i, a, m, s] if need else -1
            a += 1
            if c >= 0:
                plan.append((k, DRY[c]))
                i, a, m, s, need = int(c), 0, AFTER[m, c], min(s + 1, rules.sets - 1), need - 1
        out[n] = (cost, plan)
    return out


def legal(plan, lap, total, rules, tyre, age, used, sets=1):
    """Checks a plan without using the recursion that made it."""
    laps = [k for k, _ in plan]
    if any(not lap < k < total for k in laps) or sorted(set(laps)) != laps:
        return False
    if len((set(used) | {c for _, c in plan}) & set(DRY)) < rules.kinds or sets + len(plan) < rules.sets:
        return False
    edges = [lap, *laps, total]
    lives = [b - a for a, b in zip(edges, edges[1:])]
    lives[0] += age
    return not rules.max_laps or max(lives) <= rules.max_laps


def quiet_cost(plan, lap, total, costs, tyre, age):
    """Cost of a plan in a race without cautions, through the V6 cost function."""
    beta = np.r_[np.array(costs.beta)[:3], np.maximum(np.array(costs.beta)[3:6], 0)]
    return plan_cost(plan, lap, total, tyre, age, beta) * costs.lap / 100 + len(plan) * costs.stop


# ---------------------------------------------------------------- the same luck for every plan
def luck(lap, total, costs, draws, rng, slow=False):
    """[draw, lap] caution or not, for laps lap+1 to total."""
    out, now = np.zeros((draws, total - lap), bool), np.full(draws, bool(slow))
    for k in range(total - lap):
        out[:, k] = now
        now = rng.random(draws) < np.where(now, costs.slow_stays, costs.slow_starts)
    return out


def play(plan, slow, lap, total, costs, tyre, age, used=(), sets=1, rules=None, noise=None):
    """Seconds lost in each draw. `plan` is a list of stops, or the act table of `solve` for a driver who reacts. Also returns the number of stops."""
    n = len(slow)
    offset, wear = (np.broadcast_to(v, (n, 3)) for v in ((costs.offset(), costs.wear()) if noise is None else noise))
    i, a, m, s = np.full(n, DRY.index(tyre)), np.full(n, age), np.full(n, bits(used or [tyre])), np.full(n, min(sets, rules.sets if rules else 1) - 1)
    rows, cost, stops, fixed_plan = np.arange(n), np.zeros(n), np.zeros(n, int), None if isinstance(plan, dict) else dict(plan)
    for k in range(lap + 1, total + 1):
        c = slow[:, k - lap - 1]
        cost += np.where(c, 0, offset[rows, i] + wear[rows, i] * a)
        if fixed_plan is None:
            new = plan[k][c.astype(int), i, a, m, s].astype(int) if k < total else np.full(n, -1)
        else:
            new = np.full(n, DRY.index(fixed_plan[k]) if k in fixed_plan else -1)
        box = new >= 0
        cost += np.where(box, np.where(c, costs.stop_slow, costs.stop), 0)
        stops += box
        m, i, a = np.where(box, AFTER[m, new], m), np.where(box, new, i), np.where(box, 0, a + 1)
        s = np.where(box, np.minimum(s + 1, (rules.sets if rules else 1) - 1), s)
    return cost, stops


def sampled_plan(lap, total, costs, rules, tyre, age, used, sets, rng, plans=200, draws=50, slow=False):
    """Plain Monte Carlo optimisation: try random legal plans in random races and keep the best average."""
    luck_, best = luck(lap, total, costs, draws, rng, slow), (np.inf, None)
    tries = 0
    while tries < plans:
        tries += 1
        n = int(rng.integers(0, 4))
        if n > total - lap - 1:
            continue
        laps = np.sort(rng.choice(np.arange(lap + 1, total), n, replace=False)) if n else []
        plan = [(int(k), DRY[int(rng.integers(3))]) for k in laps]
        if legal(plan, lap, total, rules, tyre, age, used, sets):
            c = play(plan, luck_, lap, total, costs, tyre, age)[0].mean()
            if c < best[0]:
                best = (c, plan)
    return best[1]


def no_window(lap, total, plans, costs, tyre, age):
    """Why no useful stop is left, or None while one is. `plans` comes from `fixed`."""
    left = total - lap
    if left < 2:
        return "One racing lap is left. It ends at the flag, so no stop is possible any more." if left == 1 else "The race is over."
    if 0 not in plans or not any(n in plans for n in plans if n):
        return None
    gain = plans[0][0] - min(v[0] for n, v in plans.items() if n)
    if gain >= 0:
        return None
    return f"New tyres would win back less time over the last {left} laps than the stop costs. The best stop still loses {-gain:.1f} s."


def expected(plan, lap, total, costs, tyre, age, slow=False):
    """Expected cost of a fixed plan, by hand and not through the recursion."""
    p, stops, offset, wear, i, cost = slow_chance(lap, total, costs, slow), dict(plan), costs.offset(), costs.wear(), DRY.index(tyre), 0.
    for k in range(lap + 1, total + 1):
        q = p[k - lap - 1]
        cost += (1 - q) * (offset[i] + wear[i] * age)
        age += 1
        if k in stops:
            cost += (1 - q) * costs.stop + q * costs.stop_slow
            i, age = DRY.index(stops[k]), 0
    return cost


def window(plan, lap, total, costs, rules, tyre, age, used, sets, slow):
    """Seconds lost by moving the first stop to any other legal lap, the rest of the plan unchanged."""
    if not plan:
        return []
    base, c, rest = expected(plan, lap, total, costs, tyre, age, slow), plan[0][1], plan[1:]
    out = []
    for k in range(lap + 1, rest[0][0] if rest else total):
        q = [(k, c), *rest]
        if legal(q, lap, total, rules, tyre, age, used, sets):
            out.append(dict(lap=k, loss_s=round(expected(q, lap, total, costs, tyre, age, slow) - base, 2)))
    return out


def on_caution(act, lap, total, tyre, age, used, sets, rules):
    """Laps on which a caution should bring the car in, if it is still on its present set then: [(first, last, compound), ...]."""
    i, m, s, out = DRY.index(tyre), bits(used), min(sets, rules.sets) - 1, []
    for k in range(lap + 1, total):
        c = int(act[k][1, i, age + k - lap - 1, m, s])
        if c < 0:
            continue
        if out and out[-1][1] == k - 1 and out[-1][2] == DRY[c]:
            out[-1][1] = k
        else:
            out.append([k, k, DRY[c]])
    return out


def advise(lap, total, costs, rules, tyre, age, used, sets=1, slow=False, spread=None, draws=600, seed=5):
    """Everything the page needs about one decision. Costs are seconds until the flag. `spread` holds standard errors of beta.

    A plan is fixed now. The next step comes from the driver who may still react to a caution, so it can say 'wait' where the best fixed plan stops at once."""
    left = total - lap
    if left < 1:
        raise ValueError(f"no racing lap left: lap {lap} of {total}")
    plans = fixed(lap, total, costs, rules, tyre, age, used, sets, slow)
    out = dict(kind="simulated", laps_to_go=left, no_window=no_window(lap, total, plans, costs, tyre, age), step=None, plans=[], window=[], if_caution=[])
    if not plans:
        out["impossible"] = "No plan can meet the tyre rules any more."
        if left > 1:
            return out
        plans = {0: (expected([], lap, total, costs, tyre, age, slow), [])}
    ranked = sorted(plans.values(), key=lambda v: v[0])
    rng = np.random.default_rng(seed)
    beta = np.array(costs.beta) + rng.normal(size=(draws, 6)) * (np.zeros(6) if spread is None else spread)
    noise = np.column_stack([beta[:, 1], np.zeros(draws), beta[:, 2]]) * costs.lap / 100, np.maximum(beta[:, 3:], 0) * costs.lap / 100
    races = luck(lap, total, costs, draws, rng, slow)
    times = np.stack([play(p, races, lap, total, costs, tyre, age, noise=noise)[0] for _, p in ranked], 1)
    first = (times == times.min(1, keepdims=True)) / (times == times.min(1, keepdims=True)).sum(1, keepdims=True)
    for j, (cost, plan) in enumerate(ranked):
        d = times[:, j] - times[:, 0]
        out["plans"].append(dict(stops=[dict(lap=int(k), compound=c) for k, c in plan], delta_s=round(cost - ranked[0][0], 2), low_s=round(float(np.percentile(d, 10)), 2), high_s=round(float(np.percentile(d, 90)), 2), quickest_share=round(float(first[:, j].mean()), 3)))
    out["close_call"] = len(ranked) > 1 and out["plans"][0]["quickest_share"] < .8
    if out["close_call"]:
        out["no_window"] = None  # "no stop pays" would claim more than the wear rates can carry
    step = choices(lap, total, costs, rules, tyre, age, used, sets, slow)
    if step and "impossible" not in out:
        best = min(DRY, key=step.get)
        if step[best] < step["stay"]:
            out["step"] = dict(stop=True, compound=best, better_by_s=round(min(step["stay"] - step[best], NEVER), 2), forced=step["stay"] >= NEVER / 2)
        else:
            out["step"] = dict(stop=False, compound=None, better_by_s=round(min(step[best] - step["stay"], NEVER), 2), forced=step[best] >= NEVER / 2)
        out["window"] = window(ranked[0][1], lap, total, costs, rules, tyre, age, used, sets, slow)
        _, act = solve(lap, total, costs, rules, age)
        out["if_caution"] = [dict(first=a, last=b, compound=c) for a, b, c in on_caution(act, lap, total, tyre, age, used, sets, rules)]
    return out


def free_change(lap, total, costs, rules, tyre, age, used, sets=1):
    """A red flag lets every car change tyres without losing time. Best set to restart on, against keeping the present one."""
    keep = fixed(lap, total, costs, rules, tyre, age, used, sets)
    best = lambda plans: min((v[0] for v in plans.values()), default=NEVER)
    fresh = {c: best(fixed(lap, total, costs, rules, c, 0, [*used, c], sets + 1)) for c in DRY}
    c = min(fresh, key=fresh.get)
    gain = best(keep) - fresh[c]
    return dict(compound=c if gain > 0 else None, gain_s=None if best(keep) >= NEVER else round(gain, 2))
