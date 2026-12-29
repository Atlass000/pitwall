"""Tyre wear, pit loss and race strategy, fitted on real laps.

Tyre compounds exist for 2025-2026 only, so wear uses those seasons. Pit loss uses all seasons.
Fuel load is never observed: the per-lap trend mixes fuel burn and track evolution and is labelled so.
"""
import json
from functools import lru_cache

import numpy as np
import pandas as pd

from .config import REPORTS, InputError
from .etl import load
from .features import NOMINAL, scheduled

DRY = ("SOFT", "MEDIUM", "HARD")
MAX_AGE = 45
FIRST = 1.


def lap_table():
    """All race laps with flags. 'clean' = green, not lap 1, not an in-lap or out-lap, near the driver's own pace."""
    laps = load("laps").merge(load("races").dropna(subset=["session_key"])[["session_key", "season", "round", "circuit"]].astype({"session_key": "int64"}), on="session_key")
    laps = laps[["session_key", "season", "round", "circuit", "driver_number", "lap_number", "date_start", "lap_duration", "is_pit_out_lap", "source"]]
    laps = laps.sort_values(["session_key", "driver_number", "lap_number"], ignore_index=True)
    laps["out"] = laps.is_pit_out_lap.fillna(False).astype(bool) & (laps.lap_number > 1)
    g = laps.groupby(["session_key", "driver_number"])
    laps["in"] = g.out.shift(-1, fill_value=False)
    field = laps.groupby(["session_key", "lap_number"]).lap_duration.transform("median")
    best = laps.assign(f=field).groupby("session_key").f.transform(lambda s: s.quantile(.15))
    laps["slow_field"] = field > best * 1.10  # safety car, VSC, red flag or heavy rain, inferred from the whole field
    normal = laps.lap_duration.where(~(laps.out | laps["in"] | laps.slow_field | (laps.lap_number == 1)))
    laps["own"] = normal.groupby([laps.session_key, laps.driver_number]).transform("median")
    laps["clean"] = normal.notna() & (normal < laps.own * 1.04) & (normal > laps.own * .95)
    return laps


def with_tyres(laps):
    stints = load("stints").dropna(subset=["lap_start", "lap_end"])
    stints = stints[stints.lap_end >= stints.lap_start]
    rows = [(s.session_key, s.driver_number, k, s.compound, s.stint_number, s.tyre_age_at_start + k - s.lap_start)
            for s in stints.itertuples() for k in range(int(s.lap_start), int(s.lap_end) + 1)]
    t = pd.DataFrame(rows, columns=["session_key", "driver_number", "lap_number", "compound", "stint", "age"])
    t = t.drop_duplicates(["session_key", "driver_number", "lap_number"], keep="last")
    return laps.merge(t, on=["session_key", "driver_number", "lap_number"])


def fit_wear(tyres, prior=None, strength=40.):
    """One race: lap time (% of pace) = driver + trend*lap + compound offset + wear*age. Ridge toward a prior."""
    d = tyres[tyres.clean & tyres.compound.isin(DRY)]
    if len(d) < 150:
        return None
    pace = d.lap_duration.median()
    y = (d.lap_duration / pace - 1).to_numpy() * 100
    cars = pd.get_dummies(d.driver_number).to_numpy(float)
    lap = d.lap_number.to_numpy(float)
    age = d.age.clip(0, MAX_AGE).to_numpy(float)
    c = np.column_stack([(d.compound == k) for k in DRY]).astype(float)
    Z = np.column_stack([lap, c[:, 0], c[:, 2], c * age[:, None]])  # offsets are relative to MEDIUM
    prior = np.zeros(6) if prior is None else np.asarray(prior, float)
    A = np.column_stack([cars, Z])
    n = cars.shape[1]
    scale = np.concatenate([np.full(n, 1e-6), [strength * 100, strength / 4, strength / 4, *[strength * 100] * 3]])
    target = np.concatenate([np.zeros(n), prior])
    w = np.ones(len(y))
    for _ in range(4):  # Huber weights: traffic and errors should not set the wear rate
        H = A.T @ (A * w[:, None]) + np.diag(scale)
        b = np.linalg.solve(H, A.T @ (w * y) + scale * target)
        r = y - A @ b
        s = 1.48 * np.median(np.abs(r)) + 1e-6
        w = np.minimum(1, 1.5 * s / np.maximum(np.abs(r), 1e-9))
    laps_on = {k: int(v) for k, v in zip(DRY, c.sum(0))}
    return dict(beta=b[n:], se=np.sqrt(np.diag(np.linalg.inv(H))[n:]) * s, sigma=float(s), pace=float(pace), laps=laps_on)


def pool(fits):
    """Median per coefficient, counting only races with enough laps on the compound concerned."""
    fits = list(fits)
    out = []
    for i, need in enumerate(((), ("SOFT", "MEDIUM"), ("HARD", "MEDIUM"), ("SOFT",), ("MEDIUM",), ("HARD",))):
        good = [v["beta"][i] for v in fits if all(v["laps"][c] >= 60 for c in need)]
        out.append(np.median(good) if good else 0.)
    return np.array(out)


def wear_models(laps=None):
    t = with_tyres(lap_table() if laps is None else laps)
    races = {k: g for k, g in t.groupby(["season", "round", "circuit"])}
    # First pass is almost unpenalised. Shrinking it toward zero would erase wear before pooling.
    first = {k: fit_wear(g, strength=FIRST) for k, g in races.items()}
    prior = {}
    for season in sorted({k[0] for k in races}):
        prior[season] = pool(v for k, v in first.items() if v and k[0] == season)
    out = {k: fit_wear(g, prior[k[0]]) for k, g in races.items()}
    return {k: v for k, v in out.items() if v}, prior, t


def causal_fits(first, season, round_):
    """Fits of earlier races only, pooled toward earlier races only."""
    past = {k: v for k, v in first.items() if v and k[:2] < (season, round_)}
    if not past:
        raise InputError("No earlier race with tyre data, so there is nothing to base a strategy on.")
    era = {k: v for k, v in past.items() if k[0] == season} or past
    return past, era, pool(era.values())


def wear_backtest(t, season=2026):
    """Next-5-lap change inside a stint. Test: 2025 fits scored on 2026. Baseline: no change.

    With season=2025 the first 12 races supply the numbers and the last 12 are scored (development only)."""
    models, _, _ = wear_models(t.drop(columns=["compound", "stint", "age"]))
    source = {k: v for k, v in models.items() if k[0] == 2025 and (season == 2026 or k[1] <= 12)}
    venue = {k[2]: v["beta"] for k, v in source.items()}
    prior = {2025: pool(source.values())}
    rows = []
    t = t if season == 2026 else t[t["round"] > 12]
    for (key, car, stint), g in t[(t.season == season) & t.clean & t.compound.isin(DRY)].groupby(["session_key", "driver_number", "stint"]):
        g = g.set_index("lap_number")
        beta = venue.get(g.circuit.iloc[0], prior[2025])
        for k in g.index:
            now, later = g.lap_duration.reindex(range(k - 2, k + 1)), g.lap_duration.reindex(range(k + 3, k + 6))
            if now.notna().all() and later.notna().all():
                base = now.median()
                slope = beta[0] + beta[3 + DRY.index(g.compound[k])]
                rows.append((key, 100 * (later.median() / base - 1), 5 * slope, 5 * (prior[2025][0] + prior[2025][3 + DRY.index(g.compound[k])])))
    r = pd.DataFrame(rows, columns=["race", "actual", "venue", "era"])
    per = r.groupby("race").apply(lambda d: pd.Series(dict(none=d.actual.abs().mean(), venue=(d.actual - d.venue).abs().mean(), era=(d.actual - d.era).abs().mean())), include_groups=False)
    return dict(unit="% of lap time", windows=len(r), races=len(per), no_change=float(per.none.mean()), venue_2025=float(per.venue.mean()), pooled_2025=float(per.era.mean()))


def pit_losses(laps):
    """In-lap plus out-lap time above the driver's own clean pace. One row per stop."""
    p = laps.copy()
    p["next_duration"] = p.groupby(["session_key", "driver_number"]).lap_duration.shift(-1)
    p["next_slow"] = p.groupby(["session_key", "driver_number"]).slow_field.shift(-1)
    p = p[p["in"] & p.own.notna() & p.next_duration.notna() & (p.lap_number > 1)]
    field = laps.groupby(["session_key", "lap_number"]).lap_duration.median()
    ref = lambda k: field.reindex(pd.MultiIndex.from_arrays([p.session_key, p.lap_number + k])).to_numpy()
    slow = p.slow_field | p.next_slow.fillna(False).astype(bool)
    green = p.lap_duration + p.next_duration - 2 * p.own
    # Under caution the fair comparison is the field's own slow laps.
    loss = np.where(slow, p.lap_duration + p.next_duration - ref(0) - ref(1), green)
    out = p[["season", "round", "circuit", "session_key", "driver_number", "lap_number"]].assign(loss=loss, caution=slow)
    return out[(out.loss > 5) & (out.loss < 60)]


def pit_table(stops, before=9999):
    """Circuit median pit loss from seasons before the given one, shrunk to the global median."""
    early = stops.season < before if (stops.season < before).any() else stops.season > 0  # 2023 has no earlier season
    past = stops[early & ~stops.caution]
    overall = past.loss.median()
    g = past.groupby("circuit").loss.agg(["median", "size"])
    table = ((g["median"] * g["size"] + overall * 8) / (g["size"] + 8)).to_dict()
    caution = stops[early & stops.caution].loss.median()
    return table, float(overall), float(caution)


def pit_backtest(stops):
    table, overall, _ = pit_table(stops, 2026)
    test = stops[(stops.season == 2026) & ~stops.caution]
    per = test.assign(c=(test.loss - test.circuit.map(table).fillna(overall)).abs(), g=(test.loss - overall).abs()).groupby("session_key")[["c", "g"]].mean()
    return dict(unit="s", stops=len(test), races=len(per), circuit_history=float(per.c.mean()), single_average=float(per.g.mean()))


def caution_rate(before=(9999, 0)):
    """Cautions per lap in earlier races. A stated assumption, 0.01 per lap worth five races, steadies small samples."""
    races = load("races")
    races = races[(races.season >= 2025) & (races.season * 100 + races["round"] < before[0] * 100 + before[1])]
    counts = load("neutral").merge(races[["session_key"]], on="session_key").groupby("kind").size()
    distance = sum(scheduled(c, p) for c, p in zip(races.circuit, races.get("planned", [None] * len(races))))
    return {k: float((counts.get(k, 0) + 300 * a) / (distance + 300)) for k, a in (("SC", .01), ("VSC", .01), ("RED", .001))}


@lru_cache(maxsize=1)
def knowledge():
    laps = lap_table()
    models, prior, t = wear_models(laps)
    stops = pit_losses(laps)
    groups = {k: g for k, g in t.groupby(["season", "round", "circuit"])}
    first = {k: fit_wear(g, strength=FIRST) for k, g in groups.items()}
    return dict(models=models, prior=prior, stops=stops, laps=laps, caution=caution_rate(), groups=groups, first=first)


@lru_cache(maxsize=256)
def parameters(season, circuit, round_):
    """Values available before the event: this circuit's latest earlier race, otherwise the median of earlier races."""
    k = knowledge()
    past, era, prior = causal_fits(k["first"], season, round_)
    here = [key for key in past if key[2] == circuit]
    if here:
        key = max(here)
        v = fit_wear(k["groups"][key], prior)
        beta, se, sigma, source = v["beta"], v["se"], v["sigma"], f"{circuit} {key[0]} race fit"
    else:
        beta, sigma = prior, float(np.median([v["sigma"] for v in era.values()]))
        se = np.std([v["beta"] for v in era.values()], 0) if len(era) > 2 else np.abs(prior) * .5
        source = f"median of {len(era)} earlier race fits, no earlier race here"
    table, overall, caution = pit_table(k["stops"], season)
    return dict(beta=np.array(beta), se=np.array(se), sigma=sigma, source=source, races=len(era), pit_loss=float(table.get(circuit, overall)),
                pit_loss_caution=caution, caution=caution_rate((season, round_)))


def plan_cost(plan, start, total, tyre, age, beta, wet=False):
    """Expected % lap-time cost of a plan, relative to a fresh MEDIUM. plan = [(lap, compound), ...]"""
    cost, stops = 0., dict(plan)
    for lap in range(start + 1, total + 1):
        i = DRY.index(tyre)
        offset = (beta[1], 0., beta[2])[i]
        cost += offset + beta[3 + i] * age
        age += 1
        if lap in stops:
            tyre, age = stops[lap], 0
    return cost


def candidates(start, total, used, stops_max=2):
    left = total - start
    wet = bool(set(used) - set(DRY))  # the two-compound rule lapses once a wet-weather tyre has been used
    kinds = 1 if wet else 2
    used = set(used) & set(DRY)
    out = [[]] if len(used) >= kinds or not left else []
    grid = range(start + 1, total - 3)
    out += [[(a, c)] for a in grid for c in DRY if len(used | {c}) >= kinds]
    if stops_max > 1:
        out += [[(a, c), (b, e)] for a in list(grid)[::2] for b in list(grid)[::2] if b >= a + 7 for c in DRY for e in DRY if len(used | {c, e}) >= kinds]
    return out


def allowed_plan(plan, start, total, used, completed_age, rules):
    """Check actual sets, distinct dry compounds and the age of every stint."""
    if len(used) + len(plan) < rules.sets:
        return False
    kinds = set(used) & set(DRY)
    previous, age = start, completed_age
    for lap, compound in plan:
        if not previous < lap < total or compound not in DRY:
            return False
        if rules.max_laps is not None and age + lap - previous > rules.max_laps:
            return False
        previous, age = lap, 0
        kinds.add(compound)
    return len(kinds) >= rules.kinds and (rules.max_laps is None or age + total - previous <= rules.max_laps)


def event_candidates(start, total, used, completed_age, rules):
    """The comparison page models up to two further stops, on fresh dry tyres."""
    if rules.sets == 1 and rules.max_laps is None:
        return candidates(start, total, used)
    # Event-specific requirements can force a stop, even on the penultimate lap.
    # Enumerate legal laps first, then compounds. Never let a coarse grid hide the only legal stop.
    options = [[]]
    for a in range(start + 1, total):
        if rules.max_laps is not None and completed_age + a - start > rules.max_laps:
            break
        for c in DRY:
            options.append([(a, c)])
            for b in range(a + 1, total):
                if rules.max_laps is not None and b - a > rules.max_laps:
                    break
                options.extend([(a, c), (b, e)] for e in DRY)
    return [q for q in options if allowed_plan(q, start, total, used, completed_age, rules)]


def advise(season, circuit, lap, tyre, age, pace, used=None, gaps_behind=(), round_=1, draws=1500, seed=5, total=None, completed_age=None):
    """Rank strategies. Returns time relative to the best plan with Monte Carlo uncertainty."""
    if tyre not in DRY:
        raise InputError("Dry-weather model only. Wet tyres have too few comparable laps.")
    if not np.isfinite(pace):
        raise InputError("Too early: this car has no normal lap time yet.")
    total = total or NOMINAL[circuit]
    if not 0 <= lap < total:
        raise InputError(f"Lap must be between 0 and {total - 1}")
    p = parameters(season, circuit, round_)
    used = list(used or [tyre])
    from .planner import rules_for
    rules = rules_for(season, circuit, used)
    completed_age = age + 1 if completed_age is None else completed_age
    plans = event_candidates(lap, total, used, completed_age, rules)
    if not plans and (rules.sets > 1 or rules.max_laps is not None):
        raise InputError("No legal plan with up to two further stops fits the event tyre limits and laps remaining.")
    if not plans:
        raise InputError("No plan fits: this car has used one dry compound and too few laps remain for a normal stop.")
    unit = pace / 100
    point = np.array([plan_cost(q, lap, total, tyre, age, p["beta"]) * unit + len(q) * p["pit_loss"] for q in plans])
    keep, seen = [], {}
    for i in np.argsort(point):  # best few per stop count and compound sequence
        shape = tuple(c for _, c in plans[i])
        if seen.setdefault(shape, 0) < 1:
            seen[shape] += 1
            keep.append(i)
        if len(keep) == 7:
            break
    rng = np.random.default_rng(seed)
    beta = p["beta"] + rng.normal(size=(draws, 6)) * np.maximum(p["se"], [.002, .1, .1, .01, .01, .01])
    beta[:, 3:] = np.maximum(beta[:, 3:], -.02)
    rate = p["caution"]["SC"] + p["caution"]["VSC"]
    hit = rng.random((draws, total + 1)) < rate
    for back in range(1, 4):  # a caution lasts about four laps
        hit[:, back:] |= hit[:, :-back] & (rng.random((draws, total + 1 - back)) < .8)
    noise = rng.normal(0, 1.2, (draws, 3))
    times = np.empty((draws, len(keep)))
    for j, i in enumerate(keep):
        q = plans[i]
        design = np.zeros(6)
        fixed = plan_cost(q, lap, total, tyre, age, np.zeros(6))
        for f in range(1, 6):
            e = np.zeros(6)
            e[f] = 1
            design[f] = plan_cost(q, lap, total, tyre, age, e) - fixed
        times[:, j] = (beta @ design + fixed) * unit
        for s, (when, _) in enumerate(q):
            times[:, j] += np.where(hit[:, when], p["pit_loss_caution"], p["pit_loss"]) + noise[:, s]
    base = times[:, 0]
    best = times.argmin(1)
    result = []
    for j, i in enumerate(keep):
        diff = times[:, j] - base
        q = plans[i]
        result.append(dict(stops=[dict(lap=int(a), compound=c) for a, c in q], delta_s=float(diff.mean()), low_s=float(np.percentile(diff, 10)),
                           high_s=float(np.percentile(diff, 90)), best_share=float((best == j).mean())))
    now = p["pit_loss"]
    window = []
    first = plans[keep[0]]
    if first:
        for shift in range(-8, 9):
            when = first[0][0] + shift
            q = [(when, first[0][1])] + first[1:]
            special = rules.sets > 1 or rules.max_laps is not None
            if (special or (when < total - 2 and (len(q) == 1 or when < q[1][0] - 3))) and allowed_plan(q, lap, total, used, completed_age, rules):
                window.append(dict(lap=when, loss_s=float(plan_cost(q, lap, total, tyre, age, p["beta"]) * unit + len(q) * now - point[keep[0]])))
    return dict(season=season, circuit=circuit, lap=lap, total=total, plans=result, window=window, pit_loss_s=now, pit_loss_caution_s=p["pit_loss_caution"],
                cars_passed_if_stop_now=int(np.sum(np.asarray(gaps_behind, float) < now)), wear_source=p["source"],
                wear={c: dict(per_lap_s=float(p["beta"][3 + i] * unit), offset_s=float((p["beta"][1], 0, p["beta"][2])[i] * unit)) for i, c in enumerate(DRY)},
                caution_per_lap=rate, kind="simulated", assumptions=[
                    "Compares one car's total time. Traffic, overtaking difficulty and rival reactions are not simulated.",
                    "Wear is a straight line in tyre age. Measured wear levels off after about 25 laps, so the cost of very long stints is probably overstated.",
                    "Safety car rates come from earlier races, steadied by an assumed rate of 1 per 100 laps.",
                    "Checks the 2025 Monaco minimum of three sets and 2025 Qatar limit of 25 laps per set. Other special rules require review.",
                    "SOFT, MEDIUM and HARD are weekend labels. The underlying C1 to C5 compound is not in the data."])


def curves():
    k = knowledge()
    rows = []
    for (season, rd, circuit), v in sorted(k["models"].items()):
        rows.append(dict(season=int(season), round=int(rd), circuit=circuit, pace_s=v["pace"], residual_pct=v["sigma"], trend_s=float(v["beta"][0] * v["pace"] / 100),
                         tyres={c: dict(laps=v["laps"][c], wear_s=float(v["beta"][3 + i] * v["pace"] / 100), se_s=float(v["se"][3 + i] * v["pace"] / 100),
                                        offset_s=float((v["beta"][1], 0, v["beta"][2])[i] * v["pace"] / 100)) for i, c in enumerate(DRY)}))
    return rows


def study():
    k = knowledge()
    t = with_tyres(k["laps"])
    out = dict(wear=wear_backtest(t), wear_development=wear_backtest(t, 2025), pit_loss=pit_backtest(k["stops"]), caution_per_lap=k["caution"],
               era={str(s): dict(zip(("trend", "soft_offset", "hard_offset", "soft_wear", "medium_wear", "hard_wear"), map(float, b))) for s, b in k["prior"].items()})
    (REPORTS / "strategy_model.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    print(json.dumps(study(), indent=1))
