"""Scores of the strategy work, written to reports/strategy_v7.json. python -m pitwall.strategy_study [forecast|compound|life|pairs|advice]

The plan and the choice rule are in docs/STRATEGY_V7.md and were committed before the first run.
"""
import json
import sys
from dataclasses import replace

import numpy as np
import pandas as pd

from . import horizon, planner, strategy, tyres, undercut
from .config import REPORTS, InputError
from .etl import load
from .features import dataset
from .predict import paired
from .strategy import DRY

FILE = REPORTS / "strategy_v7.json"
FOLDS = ((12, 17), (17, 22), (22, 30), (30, 38), (38, 46))


def choose(errors):
    """`errors` = {name: one error per race}, simple to complex. Best mean first, then the simplest that is not measurably worse."""
    names = list(errors)
    best = min(names, key=lambda n: np.mean(errors[n]))
    for n in names:
        if n == best or paired(errors[n], errors[best])["low"] <= 0:
            return n, best


def log_loss(y, p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def calibration(y, p, bins=10):
    """Average gap between said and seen, and the table behind it. Bins hold equally many cases."""
    edges = np.unique(np.quantile(p, np.linspace(0, 1, bins + 1)))
    k = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, max(len(edges) - 2, 0))
    rows = [(int((k == b).sum()), float(p[k == b].mean()), float(y[k == b].mean())) for b in np.unique(k)]
    return dict(error=float(sum(n * abs(a - b) for n, a, b in rows) / len(p)), said=[r[1] for r in rows], seen=[r[2] for r in rows], cases=[r[0] for r in rows])


# ---------------------------------------------------------------- 1. stop within the next laps
def by_race(d, y, p, **kw):
    """Mean log loss per horizon on laps that still allow a stop."""
    w, m = horizon.within(y, **kw), d["alive"] & (horizon.room(d) > 0)[:, None]
    return [float(log_loss(w[..., h], p[..., h])[m & np.isfinite(w[..., h])].mean()) for h in range(len(horizon.HORIZONS))]


def quality(races, answers, preds, base):
    """Scores of one model against the chained table on the same races."""
    from sklearn.metrics import average_precision_score
    out = {}
    for h, n in enumerate(horizon.HORIZONS):
        Y, P, ap, rate = [], [], [], []
        for d, a, p in zip(races, answers, preds):
            w = horizon.within(a)[..., h]
            m = d["alive"] & (horizon.room(d) > 0)[:, None] & np.isfinite(w)
            y, q = w[m], p[..., h][m]
            Y.append(y)
            P.append(q)
            if y.sum():
                ap.append(float(average_precision_score(y, q)))
                rate.append(float(y.mean()))
        y, q = np.concatenate(Y), np.concatenate(P)
        mine, table = ([by_race(d, a, p)[h] for d, a, p in zip(races, answers, x)] for x in (preds, base))
        out[str(n)] = dict(cases=len(y), base_rate=float(y.mean()), log_loss=float(np.mean(mine)), table=float(np.mean(table)), vs_table=paired(mine, table), brier=float(np.mean([((a - b) ** 2).mean() for a, b in zip(Y, P)])),
                           pr_auc=float(average_precision_score(y, q)), pr_auc_per_race=float(np.mean(ap)), pr_auc_minus_rate={k: v for k, v in paired(ap, rate).items() if k in ("mean", "low", "high")}, calibration=calibration(y, q))
    return out


def forecast():
    data, laps = dataset(), dict(tuple(load("laps").groupby("session_key")))
    y = [horizon.answers(d, laps[d["session_key"]]) for d in data]
    clean = [horizon.answers(d, laps[d["session_key"]], drop_processions=True) for d in data]
    n = sum(d["season"] <= 2024 for d in data)
    parts, held = {name: [] for name in horizon.CANDIDATES}, []
    for a, b in FOLDS:
        for name, make in horizon.CANDIDATES.items():
            model = make().fit(data[:a], y[:a])
            parts[name] += [model.predict(d) for d in data[a:b]]
        held += range(a, b)
        print("fold", a, {k: round(float(np.mean([by_race(data[i], y[i], p) for i, p in zip(held, v)])), 4) for k, v in parts.items()}, flush=True)
    loss = {k: np.array([by_race(data[i], y[i], p) for i, p in zip(held, v)]) for k, v in parts.items()}
    chosen, best = choose({k: v.mean(1) for k, v in loss.items()})
    out = dict(kind="predicted", horizons=list(horizon.HORIZONS), chosen=chosen, best_mean=best,
               folds=dict(races=len(held), log_loss={k: dict(zip(map(str, horizon.HORIZONS), v.mean(0).tolist()), mean=float(v.mean())) for k, v in loss.items()},
                          chosen_vs={k: paired(loss[chosen].mean(1), v.mean(1)) for k, v in loss.items() if k != chosen},
                          quality=quality([data[i] for i in held], [y[i] for i in held], parts[chosen], parts["table_chained"])))
    models = {k: make().fit(data[:n], y[:n]) for k, make in horizon.CANDIDATES.items() if k in (chosen, "table_chained", "v6_trees_chained")}
    for season in (2025, 2026):
        ix = [i for i, d in enumerate(data) if d["season"] == season]
        p = {k: [m.predict(data[i]) for i in ix] for k, m in models.items()}
        races, ans = [data[i] for i in ix], [y[i] for i in ix]
        score = lambda name, a, **kw: [float(np.mean(by_race(d, b, q, **kw))) for d, b, q in zip(races, a, p[name])]
        q = quality(races, ans, p[chosen], p["table_chained"])
        out[str(season)] = dict(note="used season, development score", races=len(ix), quality=q, vs_v6_chained=paired(score(chosen, ans), score("v6_trees_chained", ans)),
                                retired_as_no=paired(score(chosen, ans, retired_as_no=True), score("table_chained", ans, retired_as_no=True)),
                                without_processions=paired(score(chosen, [clean[i] for i in ix]), score("table_chained", [clean[i] for i in ix])))
    last = [(d["X"][:, 0, horizon.I["laps_left"]] <= 1)[:, None] & d["alive"] for d in data]
    out["last_lap"] = dict(cases=int(sum(m.sum() for m in last)), stops_in_the_archive=int(sum(np.nansum(a[..., 0][m]) for a, m in zip(y, last))), chance_given=0.)
    return out


# ---------------------------------------------------------------- 2. the next compound
def order(d):
    return d.season * 100 + d["round"]


def walk(d, make, races):
    """Predictions for each race from a model fitted on the races before it."""
    return {r: make().fit(d[order(d) < r]).predict(d[order(d) == r]) for r in races}


def compound():
    from sklearn.metrics import average_precision_score
    c = horizon.changes()
    races = sorted(order(c).unique())
    first = [r for r in races if 202509 <= r < 202600]
    names = list(horizon.COMPOUNDS)
    out = dict(kind="predicted", source="2025 and 2026 only, both used seasons. 2023 and 2024 have no tyre records.", stops=len(c), races=len(races))
    truth = lambda r: np.array([horizon.DRY.index(k) for k in c.next[order(c) == r]])
    score = lambda p: [float(-np.log(np.clip(p[r][np.arange(len(p[r])), truth(r)], 1e-3, 1)).mean()) for r in p]
    for label, part in (("2025", first), ("2026", [r for r in races if r > 202600])):
        p = {n: walk(c, horizon.COMPOUNDS[n], part) for n in names}
        e = {n: score(v) for n, v in p.items()}
        if label == "2025":
            out["chosen"], out["best_mean"] = choose(e)
        chosen, y = out["chosen"], np.concatenate([truth(r) for r in part])
        q = np.concatenate([p[chosen][r] for r in part])
        out[label] = dict(note="chosen here" if label == "2025" else "development score", races=len(part), stops=len(y), log_loss={n: float(np.mean(v)) for n, v in e.items()},
                          hit_rate={n: float((np.concatenate([p[n][r] for r in part]).argmax(1) == y).mean()) for n in names},
                          chosen_vs={n: paired(e[chosen], e[n]) for n in names if n != chosen},
                          pr_auc={k: dict(value=float(average_precision_score(y == i, q[:, i])), base_rate=float((y == i).mean())) for i, k in enumerate(horizon.DRY)},
                          calibration_error=float(np.mean([calibration((y == i) * 1., q[:, i], 6)["error"] for i in range(3)])))
    return out


# ---------------------------------------------------------------- 3. how long a set stays on
def lives():
    """Sets of 2023 and 2024 without a compound, and sets of 2025 and 2026 with one."""
    from .features import scheduled
    from .stats.survival import stint_lives
    from .strategy import lap_table
    races = load("races").dropna(subset=["session_key"]).astype({"session_key": "int64"})
    totals = {r.session_key: scheduled(r.circuit, getattr(r, "planned", None)) for r in races.itertuples()}
    laps = lap_table()
    old = tyres.lives_without_compound(laps[laps.season <= 2024], totals)
    new = stint_lives()
    return old, new.assign(total=new.session_key.map(totals))


def life():
    old, new = lives()
    keys = sorted(old.assign(o=order(old)).o.unique())
    laps, share = (lambda: tyres.Life()), (lambda: tyres.Life(share=True))
    e = {"laps": [], "share": []}
    for a, b in FOLDS:
        train, test = old[order(old) < keys[a]], old[order(old).isin(keys[a:b])]
        for name, make in (("laps", laps), ("share", share)):
            e[name] += tyres.life_error(make().fit(train), test).tolist()
    scale, _ = choose(e)
    out = dict(kind="predicted", what="Laps a set stays on, as teams use it. This is not the lap at which the rubber fails, which nobody records.",
               folds=dict(races=len(e["laps"]), error={k: float(np.mean(v)) for k, v in e.items()}, share_vs_laps=paired(e["share"], e["laps"]), chosen=scale))
    models = {"one curve": lambda: tyres.Life(share=scale == "share"), "curve per compound": lambda: tyres.Life(share=scale == "share", by_compound=True)}
    races = sorted(order(new).unique())
    for label, part in (("2025", [r for r in races if 202509 <= r < 202600]), ("2026", [r for r in races if r > 202600])):
        e, cover = {n: [] for n in models}, {n: [] for n in models}
        for r in part:
            for n, make in models.items():
                m = make().fit(new[order(new) < r])
                e[n].append(float(tyres.life_error(m, new[order(new) == r]).iloc[0]))
                cover[n].append((m, new[order(new) == r]))
        if label == "2025":
            out["chosen"], _ = choose(e)
        out[label] = dict(races=len(part), sets=int(order(new).isin(part).sum()), error={k: float(np.mean(v)) for k, v in e.items()}, per_compound_vs_one=paired(e["curve per compound"], e["one curve"]),
                          came_off_before_stated_share=pooled(cover[out["chosen"]]))
    return out


def pooled(pairs):
    from .stats.survival import kaplan_meier, step
    u, seen = [], []
    for model, d in pairs:
        for r in d.itertuples():
            for a in (5, 10, 15, 20):
                if r.length > a:
                    u.append(1 - model.stay(a, r.total, int(r.length - a), r.compound)[-1])
                    seen.append(bool(r.ended))
    k = kaplan_meier(u, seen)
    return {str(q): float(1 - step(k, q)) for q in (.1, .5, .9)}


# ---------------------------------------------------------------- 4. stopping first, double stacks, coming out of the pits
def split(d, keys):
    """(training rows, test rows) of the folds of 2023 and 2024, then of 2025 and 2026."""
    folds = [(d[order(d) < keys[a]], d[order(d).isin(keys[a:b])]) for a, b in FOLDS]
    return folds, {str(y): (d[d.season <= 2024], d[d.season == y]) for y in (2025, 2026)}


def compare(d, keys, makers, target, need=20):
    """Absolute error per race for every candidate, on the folds and on the two used seasons."""
    folds, later = split(d, keys)
    miss = lambda m, t: (t[target] - m.predict(t)).abs().groupby(t.race).mean().tolist()
    e = {n: sum((miss(make().fit(a), b) for a, b in folds if len(a) >= need and len(b)), []) for n, make in makers.items()}
    chosen, best = choose(e)
    first = next(iter(makers))
    out = dict(chosen=chosen, best_mean=best, folds=dict(races=len(e[first]), error_s={n: float(np.mean(v)) for n, v in e.items()}, chosen_vs_nothing=paired(e[chosen], e[first])))
    for y, (a, b) in later.items():
        e = {n: miss(make().fit(a), b) for n, make in makers.items()}
        out[y] = dict(note="used season, development score", cases=len(b), races=len(e[first]), error_s={n: float(np.mean(v)) for n, v in e.items()}, chosen_vs_nothing=paired(e[chosen], e[first]))
    return out


def chance_score(races, y, p, rate):
    """Brier score per race of a chance against a constant rate from the training races."""
    d = pd.DataFrame(dict(race=races, a=(y - p) ** 2, b=(y - rate) ** 2)).groupby("race").mean()
    return dict(chance=float(d.a.mean()), base_rate_only=float(d.b.mean()), rate=float(np.mean(y)), difference=paired(d.a, d.b), calibration=calibration(np.asarray(y, float), np.asarray(p, float), 5))


def spread(g):
    from .stats.data import race_bootstrap
    low, high = race_bootstrap(g, "race", lambda x: x.gain.median(), 1000)
    return dict(pairs=len(g), races=int(g.race.nunique()), median_s=float(g.gain.median()), low_s=float(low), high_s=float(high), share_gaining=float((g.gain > 0).mean()))


def stops_table(d, before):
    """Pit loss per circuit from races before the given one."""
    from .strategy import pit_table
    past = d[order(d) < before]
    table, overall, _ = pit_table(past.assign(caution=False))
    return table, overall, past.loss.to_numpy() - past.circuit.map(table).fillna(overall).to_numpy()


def coming_out(x, keys):
    names = ("keeps_its_place", "one_loss", "loss_per_circuit")

    def run(d):
        rows = []
        for r in sorted(order(d).unique()):
            table, overall, error = stops_table(x, r)
            for s in d[order(d) == r].itertuples():
                loss = table.get(s.circuit, overall)
                places = (s.now, undercut.rejoin(s.times, s.own, overall, s.lap_time)[0], undercut.rejoin(s.times, s.own, loss, s.lap_time)[0])
                # Traffic: the stop may be slower or quicker than planned, so ask for a sample of earlier misses.
                near = np.mean([undercut.rejoin(s.times, s.own, loss + e, s.lap_time)[1] < undercut.TRAFFIC for e in np.quantile(error, np.linspace(.025, .975, 20))])
                rows.append((s.race, *(abs(s.place - p) for p in places), s.ahead < undercut.TRAFFIC, near, s.place - places[2]))
        return pd.DataFrame(rows, columns=["race", *names, "traffic", "chance", "off"])
    test = run(x[order(x).isin(keys[FOLDS[0][0]:FOLDS[-1][1]])])
    e = {n: test.groupby("race")[n].mean().tolist() for n in names}
    chosen, best = choose(e)
    rate = float(test.traffic.mean())
    out = dict(chosen=chosen, best_mean=best, traffic_means=f"less than {undercut.TRAFFIC:.0f} s behind another car at the end of the out-lap, lapped cars included")
    for label, t in (("folds", test), ("2025", run(x[x.season == 2025])), ("2026", run(x[x.season == 2026]))):
        e = {n: t.groupby("race")[n].mean().tolist() for n in names}
        out[label] = dict(stops=len(t), races=len(e[chosen]), error_places={n: float(np.mean(v)) for n, v in e.items()}, chosen_vs_keeps=paired(e[chosen], e["keeps_its_place"]), exact=float((t[chosen] == 0).mean()), within_two=float((t[chosen] <= 2).mean()),
                          traffic=chance_score(t.race, t.traffic.astype(float), t.chance, rate))
    return out


def pairs():
    from .strategy import lap_table
    p, s, x = undercut.tables(lap_table(), load("results"))
    races = load("races").dropna(subset=["session_key"])
    keys = sorted(order(races[races.season <= 2024]))
    out = dict(kind="estimated", rule=f"Two cars within {undercut.NEAR:.0f} s, the second stop within {undercut.REPLY} laps of the first, no slow lap of the field in between, dry races as far as known.")
    out["measured"] = {"all": spread(p), "from behind": spread(p[p.from_behind]), "from ahead": spread(p[~p.from_behind]), **{f"answer after {k} laps" if k > 1 else "answer on the next lap": spread(p[p.wait == k]) for k in (1, 2, 3)},
                       "answer after 4 laps or more": spread(p[p.wait >= 4]), **{str(y): spread(p[p.season == y]) for y in (2023, 2024, 2025, 2026)}}
    out["measured"]["passed_from_behind"] = float((p[p.from_behind].before + p[p.from_behind].gain > 0).mean())
    out["gain"] = compare(p, keys, undercut.GAINS, "gain")
    make = undercut.GAINS[out["gain"]["chosen"]]
    folds, later = split(p, keys)
    out["ahead_after_both_stopped"] = {}
    for label, part in (("folds", folds), *((y, [v]) for y, v in later.items())):
        rows = []
        for a, b in part:
            a_b, b_b, m = a[a.from_behind], b[b.from_behind], make().fit(a)
            low, high = np.percentile(m.side[True], [10, 90])
            miss = b_b.gain - m.predict(b_b)
            rows.append(pd.DataFrame(dict(race=b_b.race, y=(b_b.before + b_b.gain > 0).astype(float), p=undercut.ahead_chance(m, b_b), shared=undercut.ahead_chance(m, b_b, by_side=False), rate=(a_b.before + a_b.gain > 0).mean(), inside=(miss >= low) & (miss <= high))))
        r = pd.concat(rows)
        out["ahead_after_both_stopped"][label] = dict(chance_score(r.race, r.y, r.p, r.rate), first_version_sharing_all_errors=chance_score(r.race, r.y, r.shared, r.rate)["chance"], inside_80=float(r.inside.mean()), pairs=len(r))
    out["double_stack"] = dict(compare(s, keys, undercut.STACKS, "extra"), measured=dict(cases=len(s), under_caution=int(s.caution.sum()), median_extra_s=float(s.extra.median()), close_median_s=float(s[s.gap < 3].extra.median()), close=int((s.gap < 3).sum()), apart_median_s=float(s[s.gap >= 6].extra.median()), apart=int((s.gap >= 6).sum())))
    q = undercut.Queue().fit(s[s.season <= 2024])
    out["double_stack"]["queue"] = dict(service_s=float(q.service), base_s=float(q.base))
    lane = undercut.lane_stacks(load("pit").merge(races[["session_key", "season", "round"]], on="session_key"), load("results"))
    out["double_stack"]["pit_lane_records"] = [dict(gap_s=label, cases=len(g), median_extra_s=float(g.extra.median()), low_s=float(g.extra.quantile(.25)), high_s=float(g.extra.quantile(.75)))
                                               for label, g in (("under 8", lane[lane.gap < 8]), ("8 to 15", lane[lane.gap.between(8, 15)]), ("15 to 60", lane[lane.gap > 15]))]
    out["coming_out"] = coming_out(x, keys)
    return out


# ---------------------------------------------------------------- 5 to 8. the advice
WORTHS = (5, 0, 20)  # 5 first: it is the weight V6 already gives to its caution rate


def prior_costs(season, circuit, rd, pace, worth=planner.WORTH):
    """What the planner may know before a race: wear, pit loss and caution rate from earlier races."""
    return planner.known_costs(strategy.parameters(season, circuit, rd), pace, worth)


def one_stop_at_half(lap, total, tyre, age, used):
    other = "HARD" if tyre != "HARD" else "MEDIUM"
    if lap >= total - 1 or (len(set(used)) > 1 and lap >= total // 2):
        return []
    return [(max(total // 2, lap + 1), other)]


def usual_life(model, lap, total, tyre, age, used):
    """Stop when a set reaches the age at which half of all sets have come off, unless fewer than eight laps are left. Then swap between medium and hard."""
    life, plan, kinds = tyres.remaining(model, 0, total, total)["median"] or total // 2, [], set(used)
    k = max(lap + 1, lap + life - age)
    while k < total - 8:
        tyre = "HARD" if tyre != "HARD" else "MEDIUM"
        plan.append((k, tyre))
        kinds.add(tyre)
        k += life
    if len(kinds) < 2 and lap < total - 1:
        plan.append((max(lap + 1, total - 9), "HARD" if tyre != "HARD" else "MEDIUM"))
    return plan


def v6_plan(lap, total, costs, tyre, age, used):
    plans = strategy.candidates(lap, total, used)
    return min(plans, key=lambda q: planner.quiet_cost(q, lap, total, costs, tyre, age)) if plans else None


def dry_races():
    """Races of 2025 and 2026 without wet tyres or a red flag: total laps, caution per lap and the sets every finisher used."""
    from .features import scheduled
    from .stats.data import caution_windows
    from .stats.survival import stint_lives
    races = load("races").dropna(subset=["session_key"]).astype({"session_key": "int64"})
    windows, sets, wet = caution_windows(), stint_lives(), undercut.wet_races()
    laps = strategy.knowledge()["laps"]
    results = load("results")
    out = []
    for r in races[races.season >= 2025].sort_values(["season", "round"]).itertuples():
        w = windows[windows.session_key == r.session_key]
        g = laps[laps.session_key == r.session_key]
        if r.session_key in wet or (w.kind == "RED").any():
            continue
        final = results[(results.season == r.season) & (results["round"] == r.round)]
        total = int(final.laps.max())
        if total != scheduled(r.circuit, getattr(r, "planned", None)):
            continue
        at = (g.date_start + pd.to_timedelta(g.lap_duration, unit="s")).groupby(g.lap_number).median()
        slow = np.array([k in at.index and bool(((w.start <= at[k]) & (w.end > at[k])).any()) for k in range(1, total + 1)])
        cars = {}
        for n, c in sets[sets.session_key == r.session_key].sort_values("set").groupby("driver_number"):
            f = final[final.driver_number == n].iloc[0]
            if f.classified and f.laps >= total - 3 and c.lap_start.iloc[0] == 1 and (c.lap_start.to_numpy()[1:] == c.lap_end.to_numpy()[:-1] + 1).all() and c.lap_end.iloc[-1] >= f.laps - 1:
                plan = [(int(e), str(t)) for e, t in zip(c.lap_end[:-1], c.compound[1:])]
                cars[int(n)] = dict(tyre=str(c.compound.iloc[0]), age0=int(c.age0.iloc[0]), plan=[q for q in plan if q[0] < total], position=int(f.position))
        out.append(dict(season=int(r.season), round=int(r.round), circuit=r.circuit, key=int(r.session_key), total=total, slow=slow, cars=cars, pace=float(g[g.clean].lap_duration.median())))
    return out


def state_at(car, lap):
    """Tyre, its age and the compounds used once `lap` laps are done, before any stop at the end of that lap."""
    tyre, start, age0, used = car["tyre"], 0, car["age0"], [car["tyre"]]
    for k, c in car["plan"]:
        if k < lap:
            tyre, start, age0 = c, k, 0
            used.append(c)
    return tyre, age0 + lap - start, used


def optimisers(races, old, new):
    """Every method plans from the same real situations and is played in the same 400 random races. Only the optimiser differs."""
    names = ("dp_reacting", "dp_fixed_plan", "v6_search", "monte_carlo", "half_distance", "usual_life")
    rows, quiet, worst = [], [], 0.
    for r in races:
        if (r["season"], r["circuit"]) in planner.EVENTS:
            continue
        try:
            costs = prior_costs(r["season"], r["circuit"], r["round"], r["pace"])
        except InputError:
            continue
        rng, total, rules = np.random.default_rng(r["key"]), r["total"], planner.Rules()
        life_model = tyres.Life(share=True).fit(old if len(new[order(new) < r["season"] * 100 + r["round"]]) < 200 else new[order(new) < r["season"] * 100 + r["round"]])
        picks = sorted(r["cars"])[:: max(1, len(r["cars"]) // 3)][:3]
        for n in picks:
            for share in (.1, .4, .7):
                lap = int(round(share * total))
                tyre, age, used = state_at(r["cars"][n], lap)
                _, act = planner.solve(lap, total, costs, rules, age)
                plans = planner.fixed(lap, total, costs, rules, tyre, age, used)
                best = min(plans.values(), key=lambda v: v[0])[1]
                old_plan = v6_plan(lap, total, costs, tyre, age, used)
                mc = planner.sampled_plan(lap, total, costs, rules, tyre, age, used, 1, rng)
                every = dict(dp_reacting=act, dp_fixed_plan=best, v6_search=old_plan, monte_carlo=mc, half_distance=one_stop_at_half(lap, total, tyre, age, used), usual_life=usual_life(life_model, lap, total, tyre, age, used))
                slow = planner.luck(lap, total, costs, 400, rng)
                rows.append((r["key"], *(planner.play(every[k], slow, lap, total, costs, tyre, age, used, rules=rules)[0].mean() for k in names)))
                calm = replace(costs, slow_starts=0.)
                exact = min(v[0] for v in planner.fixed(lap, total, calm, rules, tyre, age, used).values())
                quiet.append((r["key"], planner.quiet_cost(v6_plan(lap, total, calm, tyre, age, used), lap, total, calm, tyre, age) - exact))
                worst = min(worst, quiet[-1][1])
    d = pd.DataFrame(rows, columns=["race", *names]).groupby("race").mean()
    q = pd.DataFrame(quiet, columns=["race", "gap"])
    return dict(kind="simulated", races=len(d), situations=len(rows), draws=400, extra_seconds_against_dp_reacting={n: paired(d[n], d.dp_reacting) for n in names[1:]},
                without_cautions=dict(v6_search_behind_exact_s=float(q.gap.mean()), largest_s=float(q.gap.max()), search_equals_exact=float((q.gap < .01).mean()), lowest_s=worst))


def hindsight(r):
    """What the race turned out to cost: wear fitted on the race itself and the pit loss measured there."""
    k = strategy.knowledge()
    fit = k["models"].get((r["season"], r["round"], r["circuit"]))
    s = k["stops"][k["stops"].session_key == r["key"]]
    if fit is None or (~s.caution).sum() < 5:
        return None
    q = strategy.parameters(r["season"], r["circuit"], r["round"])
    return planner.Costs(tuple(map(float, fit["beta"])), r["pace"], float(s[~s.caution].loss.median()), float(s[s.caution].loss.median()) if s.caution.sum() >= 3 else q["pit_loss_caution"], 0.)


def curved(costs, curve):
    """The same race fit with the measured shape of wear, which levels off, instead of a straight line. Equal at 25 laps of age."""
    shape = tyres.loss(np.asarray(curve), np.arange(200.)) / tyres.loss(np.asarray(curve), 25.) * 25
    return lambda plan, slow, tyre, age, total: drive(plan, slow, tyre, age, total, costs, shape)


def drive(plan, slow, tyre, age, total, costs, shape):
    offset, wear, stops, cost, i = costs.offset(), costs.wear(), dict(plan), 0., DRY.index(tyre)
    for k in range(2, total + 1):
        cost += 0 if slow[k - 1] else offset[i] + wear[i] * shape[age]
        age += 1
        if k in stops:
            cost += costs.stop_slow if slow[k - 1] else costs.stop
            i, age = DRY.index(stops[k]), 0
    return cost


def follow(act, slow, tyre, age, total, rules):
    """The stops a reacting driver makes when the real cautions arrive one by one."""
    i, m, s, plan = DRY.index(tyre), planner.bits([tyre]), 0, []
    for k in range(2, total):
        c = int(act[k][int(slow[k - 1]), i, age, m, s])
        age += 1
        if c >= 0:
            plan.append((k, DRY[c]))
            i, age, m, s = c, 0, planner.AFTER[m, c], min(s + 1, rules.sets - 1)
    return plan


def backtest(races, old, new, worth):
    """Advice made on lap 1 with earlier races only, costed with what the race later turned out to be."""
    curve = json.loads((REPORTS / "tyre_model_v6.json").read_text())["curves"]["2023 and 2024"]["loss"]
    names = ("team", "advice_reacting", "advice_fixed", "half_distance", "usual_life")
    rows, kept = [], []
    for r in races:
        try:
            costs, true = prior_costs(r["season"], r["circuit"], r["round"], r["pace"], worth), hindsight(r)
        except InputError:  # the first races have no earlier one to learn from
            continue
        if true is None:
            continue
        rules, past = planner.EVENTS.get((r["season"], r["circuit"]), planner.Rules()), new[order(new) < r["season"] * 100 + r["round"]]
        life_model = tyres.Life(share=True).fit(old if len(past) < 200 else past)
        bent = curved(true, curve)
        for n, car in r["cars"].items():
            tyre, age, total = car["tyre"], car["age0"] + 1, r["total"]
            if any(k < 2 for k, _ in car["plan"]) or not planner.legal(car["plan"], 1, total, rules, tyre, age, [tyre]):
                continue
            _, act = planner.solve(1, total, costs, rules, age)
            options = planner.fixed(1, total, costs, rules, tyre, age, [tyre])
            plans = dict(team=car["plan"], advice_reacting=follow(act, r["slow"], tyre, age, total, rules), advice_fixed=min(options.values(), key=lambda v: v[0])[1],
                         half_distance=one_stop_at_half(1, total, tyre, age, [tyre]), usual_life=usual_life(life_model, 1, total, tyre, age, [tyre]))
            slow = r["slow"][None, 1:]
            cost = {k: float(planner.play(p, slow, 1, total, true, tyre, age)[0][0]) for k, p in plans.items()}
            bend = {k: float(bent(p, r["slow"], tyre, age, total)) for k, p in plans.items()}
            best = min(v[0] for v in planner.fixed(1, total, replace(true, slow_starts=0.), rules, tyre, age, [tyre]).values())
            rows.append(dict(race=r["key"], season=r["season"], circuit=r["circuit"], car=n, special=rules != planner.Rules(), best=best, **cost, **{k + "_bent": v for k, v in bend.items()}, **{k + "_stops": len(p) for k, p in plans.items()}, **{k + "_slow": sum(bool(r["slow"][x - 1]) for x, _ in p) for k, p in plans.items()}))
            kept.append((r, n, car, plans))
    d = pd.DataFrame(rows)
    by = d.groupby("race")
    free = d[~d.special].groupby("race")
    vs = lambda a, b, g=by: paired(g[a].mean(), g[b].mean())
    out = dict(kind="simulated", races=int(d.race.nunique()), cars=len(d), costed_with="Wear fitted on the race itself, pit loss and cautions as they really were. The advice saw none of this.",
               seconds_against_the_team={n: vs(n, "team", by if n.startswith("advice") else free) for n in names[1:]},
               with_curved_wear={n: vs(n + "_bent", "team_bent", by if n.startswith("advice") else free) for n in names[1:]},
               advice_against_half_distance=vs("advice_reacting", "half_distance", free), reacting_against_fixed=vs("advice_reacting", "advice_fixed"), share_of_cars_where_advice_was_quicker=float((d.advice_reacting < d.team).mean()),
               stops={n: float(d[n + "_stops"].mean()) for n in names}, stops_under_caution={n: float(d[n + "_slow"].sum() / max(d[n + "_stops"].sum(), 1)) for n in names},
               seconds_per_stop_against_team=float((d.advice_reacting - d.team).sum() / d.team_stops.sum()),
               by_season={str(y): paired(g.groupby("race").advice_reacting.mean(), g.groupby("race").team.mean()) for y, g in d.groupby("season")},
               worst_races=[dict(circuit=c, season=int(y), advice_minus_team_s=float(v)) for (c, y), v in (d.advice_reacting - d.team).groupby([d.circuit, d.season]).mean().sort_values(ascending=False).head(6).items()])
    return out, kept, d


def places(kept, data):
    """Average finishing place in the race simulator, from lap 1, with the same luck for each plan. The simulator knows one kind of tyre only."""
    from .config import load_model
    from .sim.race import simulate
    p, frames, rows = load_model("simulator.pkl"), {(d["season"], d["round"]): d for d in data}, []
    seen = {}
    for r, n, car, plans in sorted(kept, key=lambda x: (x[0]["key"], x[2]["position"])):
        seen.setdefault(r["key"], []).append((r, n, plans))
    for group in seen.values():
        for r, n, plans in group[:: max(1, len(group) // 3)][:3]:
            d = frames[r["season"], r["round"]]
            i = d["numbers"].index(n)
            if not d["alive"][0, i]:
                continue
            place = lambda q: float(simulate(p, d["X"][0], d["alive"][0], r["circuit"], r["pace"], 300, seed=r["key"], policy={i: {k for k, _ in q}}, total=r["total"], lap=1)[:, i].mean())
            rows.append((r["key"], *(place(plans[k]) for k in ("team", "advice_fixed", "half_distance"))))
    d = pd.DataFrame(rows, columns=["race", "team", "advice", "half"]).groupby("race").mean()
    return dict(kind="simulated", races=len(d), starts=len(rows), draws=300, mean_place=d.mean().to_dict(), advice_against_team=paired(d.advice, d.team), half_distance_against_team=paired(d.half, d.team))


def rule_evidence():
    """What the archive says about rules: sets used, longest life, cautions and red flags."""
    from .stats.data import caution_windows
    from .stats.survival import stint_lives
    s, raw, results = stint_lives(), load("stints"), load("results")
    r = load("races").dropna(subset=["session_key"]).astype({"session_key": "int64"})
    ok = results[results.classified][["season", "round", "driver_number"]]
    sets = raw.merge(r[["session_key", "season", "round", "circuit"]], on="session_key").merge(ok, on=["season", "round", "driver_number"])
    count = sets.groupby(["season", "circuit", "driver_number"]).size().groupby(["season", "circuit"]).min()
    life_ = (s.length + s.age0).groupby([s.season, s.circuit])
    top, at_top = life_.max(), life_.apply(lambda x: int((x == x.max()).sum()))
    k = strategy.knowledge()["stops"]
    k, windows, kind = k[k.season >= 2025], caution_windows(), []
    laps = strategy.knowledge()["laps"].set_index(["session_key", "driver_number", "lap_number"])
    for q in k.itertuples():
        t = laps.loc[(q.session_key, q.driver_number, q.lap_number)]
        end = t.date_start + pd.Timedelta(seconds=float(t.lap_duration))
        w = windows[(windows.session_key == q.session_key) & (windows.start <= end) & (windows.end > end)]
        kind.append(w.kind.iloc[0] if len(w) else "green")
    by = k.assign(kind=kind).groupby("kind").loss
    red = s[s.reason == "red flag"]
    wet = raw[raw.compound.isin(["INTERMEDIATE", "WET"])].session_key.nunique()
    return dict(kind="measured", monaco_2025=dict(fewest_sets_of_a_classified_car=int(count[2025, "monaco"]), cars=int((sets.season.eq(2025) & sets.circuit.eq("monaco")).groupby(sets.driver_number).any().sum()), elsewhere_in_2025=int(count[2025].drop("monaco").min())),
                losail_2025=dict(longest_life=int(top[2025, "losail"]), sets_that_reached_exactly_that=int(at_top[2025, "losail"]), longest_life_2026=int(top[2026, "losail"]), longest_life_anywhere_else_in_2025=int(top[2025].drop("losail").max())),
                pit_loss_by_state={n: dict(stops=int(v.size), median_s=float(v.median()), low_s=float(v.quantile(.25)), high_s=float(v.quantile(.75))) for n, v in by},
                red_flag=dict(sets_changed=len(red), races=int(red.session_key.nunique())), wet=dict(races=int(wet), dry_to_wet=int((s.reason == "wet tyres").sum())))


def rules():
    return rule_evidence()


def optimiser():
    return optimisers(dry_races(), *lives())


def advice():
    """First run: no steadying (worth 0). It lost to a stop at half distance, because wear fitted on one or two races was wild.
    The weights were added after that and are chosen on 2025. 2026 is a development score."""
    races, sets = dry_races(), lives()
    tried = {w: backtest(races, *sets, w) for w in WORTHS}
    cost = {w: d[d.season == 2025].groupby("race").advice_reacting.mean() for w, (_, _, d) in tried.items()}
    chosen, best = choose({w: v.tolist() for w, v in cost.items()})
    out = dict(tried[chosen][0], worth=chosen, best_mean=best, tried={str(w): {k: o[k] for k in ("seconds_against_the_team", "with_curved_wear", "advice_against_half_distance", "by_season", "worst_races")} for w, (o, _, _) in tried.items()})
    print(json.dumps(out), flush=True)
    return dict(out, places=places(tried[chosen][1], dataset()))


def save():
    """Fit what the app needs on 2023 and 2024 and store it in models/."""
    from .config import save_model
    from .strategy import lap_table
    data, laps = [d for d in dataset() if d["season"] <= 2024], dict(tuple(load("laps").groupby("session_key")))
    chosen = json.loads(FILE.read_text())
    save_model("stop_horizon.pkl", horizon.CANDIDATES[chosen["forecast"]["chosen"]]().fit(data, [horizon.answers(d, laps[d["session_key"]]) for d in data]))
    p, _, _ = undercut.tables(lap_table(), load("results"))
    save_model("first_stop.pkl", undercut.GAINS[chosen["pairs"]["gain"]["chosen"]]().fit(p[p.season <= 2024]))
    return dict(races=len(data), pairs=int((p.season <= 2024).sum()))


PARTS = dict(forecast=forecast, compound=compound, life=life, pairs=pairs, rules=rules, optimiser=optimiser, advice=advice, save=save)


def main(names):
    out = json.loads(FILE.read_text()) if FILE.exists() else {}
    for n in names:
        out[n] = PARTS[n]()
        FILE.write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    main(sys.argv[1:] or tuple(PARTS))
