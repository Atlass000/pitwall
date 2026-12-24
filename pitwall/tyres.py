"""How tyres lose pace with age, measured from cars that share a lap. python -m pitwall.tyres

Fuel burn and track changes hit every car on the same lap alike. Comparing cars on the same lap with tyres of different age
removes both, and needs no compound, so 2023 and 2024 can be used too.
"""
import json

import numpy as np
import pandas as pd

from .config import REPORTS
from .predict import paired
from .strategy import DRY, FIRST, fit_wear, lap_table, with_tyres

EDGES = np.array([0, 3, 6, 10, 15, 20, 25, 30, 35, 40, 60])
MIDDLE = np.array([1.5, 4, 7.5, 12, 17, 22, 27, 32, 37, 45])  # average age of the laps in each step
TESTS = ((2024, (2023,)), (2025, (2023, 2024)), (2026, (2023, 2024)))


def aged(laps):
    """Add stint number and laps since the last stop. Used sets count from zero, because their earlier laps are unknown before 2025."""
    laps = laps.copy()
    laps["stint_no"] = laps.groupby(["session_key", "driver_number"]).out.cumsum()
    laps["age"] = laps.groupby(["session_key", "driver_number", "stint_no"]).cumcount()
    return laps


def percent(laps):
    d = laps[laps.clean].copy()
    d["y"] = 100 * (d.lap_duration / d.groupby("session_key").lap_duration.transform("median") - 1)
    return d


def within(M, a, b, rounds=40):
    """Remove the mean of every car in a race and of every lap in a race, by turns."""
    M = M.copy()
    for _ in range(rounds):
        for k in (a, b):
            n = np.maximum(np.bincount(k), 1)
            for j in range(M.shape[1]):
                M[:, j] -= (np.bincount(k, M[:, j]) / n)[k]
    return M


def robust(Z, y, ridge=1e-6):
    w = np.ones(len(y))
    for _ in range(6):
        b = np.linalg.solve(Z.T @ (Z * w[:, None]) + ridge * np.eye(Z.shape[1]), Z.T @ (w * y))
        r = y - Z @ b
        w = np.minimum(1, 1.5 * 1.48 * np.median(np.abs(r)) / np.maximum(np.abs(r), 1e-9))
    return b


def steps(d):
    return np.eye(len(EDGES) - 1)[np.digitize(d.age, EDGES[1:-1])][:, 1:]


def fit_curve(d):
    """Pace loss in % of lap time at the ages in MIDDLE, against a new set."""
    car = pd.factorize(d.session_key * 1000 + d.driver_number)[0]
    lap = pd.factorize(d.session_key * 1000 + d.lap_number)[0]
    M = within(np.column_stack([d.y, steps(d)]), car, lap)
    used = np.r_[True, steps(d).sum(0) > 30]
    b = np.zeros(len(EDGES) - 1)
    b[1:][used[1:]] = robust(M[:, 1:][:, used[1:]], M[:, 0])
    return np.maximum.accumulate(b)  # the estimate already rises everywhere, this only guards small samples


def loss(curve, age):
    return np.interp(age, MIDDLE, curve)


def straight(d):
    car = pd.factorize(d.session_key * 1000 + d.driver_number)[0]
    lap = pd.factorize(d.session_key * 1000 + d.lap_number)[0]
    M = within(np.column_stack([d.y, np.minimum(d.age, 45)]).astype(float), car, lap)
    return float(robust(M[:, 1:], M[:, 0])[0])


def curve_interval(d, draws=60, seed=0):
    """95% interval of the curve from resampling whole races."""
    rng = np.random.default_rng(seed)
    parts = [g for _, g in d.groupby("session_key")]
    out = []
    for _ in range(draws):
        pick = [parts[i].assign(session_key=n) for n, i in enumerate(rng.integers(0, len(parts), len(parts)))]
        out.append(fit_curve(pd.concat(pick)))
    return np.percentile(out, [2.5, 97.5], axis=0)


def stop_gains(laps, clean):
    """Pace gained by each stop against cars that stayed out over the same laps. Three laps before, three after."""
    Y = clean.set_index(["session_key", "driver_number", "lap_number"]).y.unstack()
    A = clean.set_index(["session_key", "driver_number", "lap_number"]).age.unstack()
    season = clean.groupby("session_key").season.first()
    stops = laps[laps.out & (laps.lap_number > 8)]
    rows = []
    for race, g in stops.groupby("session_key"):
        y, a, when = Y.loc[race], A.loc[race], {d: set(x.lap_number) for d, x in g.groupby("driver_number")}
        for d, k in zip(g.driver_number, g.lap_number):
            before, after = [k - 4, k - 3, k - 2], [k + 1, k + 2, k + 3]
            stay = [o for o in y.index if o != d and not any(k - 5 <= q <= k + 4 for q in when.get(o, ()))]
            if d not in y.index or len(stay) < 4 or not set(before + after) <= set(y.columns) or y.loc[d, before].notna().sum() < 2 or y.loc[d, after].notna().sum() < 2:
                continue
            field = (y.loc[stay, after].mean(axis=1) - y.loc[stay, before].mean(axis=1)).median()
            rows.append((race, season[race], y.loc[d, after].mean() - y.loc[d, before].mean() - field, a.loc[d, before].mean(), a.loc[d, after].mean(),
                         a.loc[stay, before].mean(axis=1).median(), a.loc[stay, after].mean(axis=1).median()))
    return pd.DataFrame(rows, columns=["race", "season", "gain", "own_before", "own_after", "stay_before", "stay_after"]).dropna()


def expected_gain(f, g):
    return (f(g.own_after) - f(g.own_before)) - (f(g.stay_after) - f(g.stay_before))


def pace_windows(laps):
    """Pace now against pace three to five laps later in the same stint. Inputs use only laps finished by now."""
    rows = []
    for race, g in laps[laps.lap_number > 1].groupby("session_key"):
        grid = lambda c: g.pivot_table(index="lap_number", columns="driver_number", values=c, aggfunc="first")
        time, age = grid("lap_duration"), grid("age")
        flag = lambda c: grid(c).reindex_like(time).fillna(0).astype(bool)
        field = time.median(axis=1)
        slow = field > field.expanding().median().shift(1) * 1.05
        known = time.where(~flag("out") & ~flag("in")).where(~slow, axis=0)
        known = known.where(known < known.expanding().median().shift(1).fillna(np.inf) * 1.05)
        level, target = known.median(axis=1), time.where(flag("clean"))
        for d in time.columns:
            n, a = known[d], age[d]
            rel = 100 * (n / level - 1)
            for k in time.index[2:]:
                if k + 5 not in n.index or n.loc[k - 2:k].notna().sum() < 3 or target[d].loc[k + 3:k + 5].notna().sum() < 3 or a[k + 5] != a[k] + 5:
                    continue
                now, here = n.loc[k - 2:k].median(), rel.loc[k - 2:k].median()
                stint = rel.loc[k - a[k] + 1:k]
                usual = rel.loc[:k].tail(12).median()
                rows.append((race, g.season.iloc[0], a[k], 100 * (target[d].loc[k + 3:k + 5].median() / now - 1), (stint.median() if stint.notna().sum() >= 4 else usual) - here, usual - here))
    return pd.DataFrame(rows, columns=["race", "season", "age", "change", "to_stint", "to_usual"]).fillna(0)


def pace_inputs(w, curve):
    return np.column_stack([loss(curve, w.age + 5) - loss(curve, w.age), w.to_stint.clip(-3, 3), w.to_usual.clip(-3, 3)])


def per_race(error, race):
    return np.abs(error).groupby(race).mean().tolist()


# ---------------------------------------------------------------- how much longer a set stays on
LIFE_LAPS, LIFE_SHARE = 4, .06  # width of one step of the hazard, in laps or in shares of the distance


def lives_without_compound(laps, totals):
    """One row per stint of 2023 and 2024. The end is a choice of the team, unless the race ended or the whole field left the pits together."""
    d = aged(laps)
    started = d.groupby(["session_key", "lap_number"]).out.transform("mean") >= .95
    g = d.assign(together=d.out & started).groupby(["session_key", "season", "round", "circuit", "driver_number", "stint_no"], as_index=False).agg(length=("lap_number", "size"), together=("together", "max"))
    g["ended"] = (g.groupby(["session_key", "driver_number"]).stint_no.shift(-1).notna()) & ~g.groupby(["session_key", "driver_number"]).together.shift(-1, fill_value=False).astype(bool)
    return g.assign(total=g.session_key.map(totals), compound="ANY")


class Life:
    """Chance per lap that a team takes a set off, by the laps it has done in this race. A set still on at the flag, at a retirement or
    at a red flag counts as 'at least this long' and not as an end. `share` measures age against the race distance."""

    def __init__(self, share=False, by_compound=False):
        self.share, self.by_compound = share, by_compound

    def unit(self, total):
        return LIFE_SHARE * np.asarray(total, float) if self.share else np.full(np.shape(total), float(LIFE_LAPS))

    def count(self, d, bins=26):
        ends, laps = np.zeros(bins), np.zeros(bins)
        unit, n = self.unit(d.total), d.length.to_numpy(float)
        for b in range(bins):
            laps[b] = (np.clip(n - b * unit, 0, unit) / unit).sum()  # exposure in steps
        np.add.at(ends, np.minimum(((n - 1e-9) // unit).astype(int), bins - 1), d.ended.to_numpy(float))
        return ends, laps

    def fit(self, d, weight=6.):
        ends, laps = self.count(d)
        level = ends.sum() / laps.sum()
        self.rate = {"ANY": (ends + weight * level) / (laps + weight)}
        if self.by_compound:
            for c in DRY:  # each compound leans on the common curve where it has few sets
                e, n = self.count(d[d.compound == c])
                self.rate[c] = (e + weight * self.rate["ANY"]) / (n + weight)
        return self

    def stay(self, age, total, ahead, compound="ANY"):
        """Chance that the set is still on after 0, 1, ... `ahead` more laps."""
        unit = float(self.unit(total))
        rate = self.rate.get(compound, self.rate["ANY"]) / unit
        step = np.minimum((age + np.arange(ahead)) // unit, len(rate) - 1).astype(int)
        return np.r_[1., np.exp(-np.cumsum(rate[step]))]


def life_error(model, d, starts=(1, 5, 10, 15, 20, 25), ahead=15):
    """Minus the log likelihood of what happened in the next 15 laps, for sets that had reached a given age. One number per race."""
    rows = []
    for r in d.itertuples():
        for a in starts:
            if r.length > a or (r.length == a and r.ended):
                s = model.stay(a, r.total, ahead, r.compound)
                more = int(r.length - a)
                if r.ended and more == 0:
                    continue  # it came off on this very lap
                rows.append((r.session_key, -np.log(max(s[more - 1] - s[more], 1e-6)) if r.ended and more <= ahead else -np.log(max(s[min(more, ahead)], 1e-6))))
    e = pd.DataFrame(rows, columns=["race", "e"])
    return e.groupby("race").e.mean()


def remaining(model, age, total, left, compound="ANY"):
    """Laps the set would still stay on if teams behave as before. None means: most likely on until the flag."""
    s = model.stay(age, total, max(left, 0) + 1, compound)
    reach = lambda q: int(np.argmax(s <= q)) if (s <= q).any() and np.argmax(s <= q) < left else None
    return dict(low=reach(.9), median=reach(.5), high=reach(.1), to_the_flag=float(s[max(left - 1, 0)]))


def corrected_pace(lap_time, lap, reference, trend_pct, pace):
    """Lap times moved to one lap of the race. The trend is fitted and mixes fuel burn with the track getting faster. Fuel load itself is never observed."""
    return np.asarray(lap_time, float) - trend_pct / 100 * pace * (np.asarray(lap, float) - reference)


def study():
    from sklearn.linear_model import HuberRegressor
    laps = aged(lap_table())
    d = percent(laps)
    d["length"] = d.groupby(["session_key", "driver_number", "stint_no"]).age.transform("max")
    compounds = with_tyres(laps.drop(columns="age"))
    dry = compounds[compounds.compound.isin(DRY)].set_index(["session_key", "driver_number", "lap_number"]).index
    d["dry"] = (d.season <= 2024) | d.set_index(["session_key", "driver_number", "lap_number"]).index.isin(dry)
    out = dict(unit="% of lap time", ages=MIDDLE.tolist(), curves={}, checks={}, stops={}, pace={})
    for name, g in (("2023 and 2024", d[d.season <= 2024]), ("2025", d[(d.season == 2025) & d.dry]), ("2026", d[(d.season == 2026) & d.dry])):
        low, high = curve_interval(g)
        out["curves"][name] = dict(races=int(g.session_key.nunique()), laps=len(g), loss=fit_curve(g).tolist(), low=low.tolist(), high=high.tolist())
    early = d[d.season <= 2024]
    out["checks"] = {n: fit_curve(g).tolist() for n, g in (("only stints of 25 laps or more", early[early.length >= 25]), ("without the first stint", early[early.stint_no > 0]))}
    gains, windows = stop_gains(laps, d), pace_windows(laps)
    for season, past in TESTS:
        train = d[d.season.isin(past)]
        curve, rate = fit_curve(train), straight(train)
        g, usual = gains[gains.season == season], gains[gains.season.isin(past)].gain.median()
        e = dict(curve=per_race(g.gain - expected_gain(lambda a, c=curve: loss(c, a), g), g.race), straight_line=per_race(g.gain - expected_gain(lambda a, r=rate: r * np.minimum(a, 45), g), g.race), same_for_all=per_race(g.gain - usual, g.race))
        out["stops"][str(season)] = dict(trained_on=list(past), stops=len(g), median_gain=float(g.gain.median()), error={k: float(np.mean(v)) for k, v in e.items()}, curve_vs_straight=paired(e["curve"], e["straight_line"]), curve_vs_same=paired(e["curve"], e["same_for_all"]))
        a, w = windows[windows.season.isin(past)], windows[windows.season == season]
        fit = lambda ix: HuberRegressor(alpha=1., max_iter=500).fit(pace_inputs(a, curve)[:, ix], a.change).predict(pace_inputs(w, curve)[:, ix])
        p = {"no_change": 0. * w.change, "model": fit([0, 1, 2]), "model_without_wear": fit([1, 2])}
        e = {k: per_race(w.change - v, w.race) for k, v in p.items()}
        out["pace"][str(season)] = dict(trained_on=list(past), windows=len(w), error={k: float(np.mean(v)) for k, v in e.items()}, model_vs_no_change=paired(e["model"], e["no_change"]), wear_adds=paired(e["model"], e["model_without_wear"]))
    out["planner"] = shape_test(compounds, fit_curve(early))
    (REPORTS / "tyre_model_v6.json").write_text(json.dumps(out, indent=1))
    return out


def shape_test(t, curve):
    """Would the curved shape improve the planner's race fits? Fit on half the cars, score on the other half."""
    d = t[t.clean & t.compound.isin(DRY)]
    d = d[d.groupby("session_key").lap_duration.transform("size") >= 150]
    # The planner's fit is linear in age, so feeding it a transformed age gives the curved version.
    shapes = dict(straight_line=lambda a: np.minimum(a, 45).astype(float), curve=lambda a: 25 * loss(curve, a) / loss(curve, 25.))
    error = {}
    for name, f in shapes.items():
        x = d.assign(age=f(d.age.to_numpy(float)))
        raw = {k: fit_wear(g, strength=FIRST) for k, g in x.groupby("session_key")}
        season = x.groupby("session_key").season.first()
        for race, g in x.groupby("session_key"):
            prior = np.median([v["beta"] for k, v in raw.items() if v and k != race and season[k] == season[race]], 0)
            cars, parts = sorted(g.driver_number.unique()), []
            for h in (0, 1):
                a, b = g[g.driver_number.isin(cars[h::2])], g[g.driver_number.isin(cars[1 - h::2])]
                v = fit_wear(pd.concat([a] * 1), prior) if len(a) >= 150 else None
                beta = v["beta"] if v else prior
                k = np.column_stack([(b.compound == c) for c in DRY]).astype(float)
                fitted = np.column_stack([b.lap_number, k[:, 0], k[:, 2], k * b.age.to_numpy()[:, None]]) @ beta
                r = 100 * (b.lap_duration / b.lap_duration.median() - 1) - fitted
                parts.append((r - r.groupby(b.driver_number).transform("median")).abs().mean())
            error.setdefault(name, {})[race] = float(np.mean(parts))
    out = {}
    for y in (2025, 2026):
        races = [k for k in error["curve"] if season[k] == y]
        a, b = ([error[n][k] for k in races] for n in ("curve", "straight_line"))
        out[str(y)] = dict(curve=float(np.mean(a)), straight_line=float(np.mean(b)), curve_vs_straight=paired(a, b))
    return out


if __name__ == "__main__":
    r = study()
    print(json.dumps({k: r[k] for k in ("curves", "stops", "pace", "planner")}, indent=1))
