"""Title forecasts scored on their own, season by season since 1958. Plan and rules: docs/CHAMPIONSHIP.md

python -m pitwall.title_study     writes reports/championship_v7.json, about ten minutes on one core
"""
import json
import sys
from datetime import datetime, timezone
from functools import lru_cache

import numpy as np
import pandas as pd

from . import points as rules
from .config import REPORTS
from .forecast import SETTINGS, STATE, WINDOW, Order, gap_probability, races_planned
from .predict import paired

FIRST, LAST = 1958, 2026
GROUPS = {"1958 to 2003, never scored before": (1958, 2003), "2004 to 2013, used to choose the settings": (2004, 2013), "2014 to 2022, used test": (2014, 2022), "2023 to 2026, seen": (2023, 2026)}
STAGES = ("first quarter", "second quarter", "third quarter", "last quarter")
MIX = .005  # share of an even forecast in every method, fixed in the plan
METHODS = ("Even", "Leader", "Gap table", "Gap rule", "Simulation")


@lru_cache(maxsize=1)
def data():
    """The pre-race table from 1950 on. The stored copy begins in 1994."""
    from .history import prerace
    return prerace(1950)


@lru_cache(maxsize=80)
def strength_model(year):
    d = data()
    return Order(STATE, 2., 6).fit([g for _, g in d[(d.year < year) & (d.year >= year - WINDOW)].groupby("race_id")])


def standing(year, after, seen):
    """What is known after a round: who races, their form, and every result so far. `seen` holds rows of finished races only."""
    t = rules.tables()
    r = t["results"]
    r = r[(r.year == year) & (r["round"] <= after)]
    field = r.sort_values("race_id").drop_duplicates("driver_id", keep="last")
    field = field[field["round"] >= after - 3].reset_index(drop=True)
    tail = lambda key, col, size: seen.groupby(key)[col].apply(lambda v: v.tail(size).mean())
    team, tp = tail("constructor_id", "score", 12).reindex(field.constructor_id).fillna(.4).to_numpy(), tail("constructor_id", "q_gap", 8).reindex(field.constructor_id).fillna(2.5).to_numpy()
    form = tail("driver_id", "score", 6).reindex(field.driver_id).to_numpy()
    pace = tail("driver_id", "q_gap", 5).reindex(field.driver_id).to_numpy()
    names, rounds, gains = rules.by_race(year)
    now = rounds <= after
    points = dict(zip(names, gains[:, now].sum(1)))
    top = max(*points.values(), 1)
    state = np.column_stack([np.where(np.isnan(form), team, form), team, np.where(np.isnan(pace), tp, pace), tp, [points.get(d, 0) / top for d in field.driver_id]])
    return field, state, (names, rounds[now], gains[:, now])


def coming(year, after, last):
    """Races and sprints still to come, as known then: (round, points scale, is it a Grand Prix)."""
    t = rules.tables()
    races = t["races"]
    left = races[(races.year == year) & (races["round"] > after)]
    n = max(races_planned(year, after, last) - after, 0)
    main = [(after + 1 + i, rules.scale(year) * (2 if year == 2014 and i == n - 1 else 1), True) for i in range(n)]
    return main + [(int(r), rules.scale(year, True), False) for r in left.loc[left.sprint_race_date.notna(), "round"]]


def simulate(year, after, draws=1000, drift=SETTINGS["drift"], team_drift=SETTINGS["team_drift"], seed=3):
    """The app's simulation with the counting rules of the season. Returns names, points now, and the chance of the title, for drivers and for constructors."""
    d = data()
    seen = d[(d.year < year) & (d.year >= year - 6) | ((d.year == year) & (d["round"] <= after))].sort_values("race_id")
    field, state, (names, rounds, gains) = standing(year, after, seen)
    if year < FIRST:  # only the points and what is within reach are used from these seasons, for the two tables
        s = np.zeros(len(field))
    else:
        m = strength_model(year)
        s = (state - m.mean) / m.std @ m.w
    last = int(rules.tables()["races"].query("year == @year")["round"].max())
    events = coming(year, after, last)
    fail = seen[seen.year >= year - 1].dnf.tail(400).mean()
    drivers = field.driver_id.astype(str).tolist()
    everyone = drivers + [n for n in names if n not in drivers]
    k, rng = len(drivers), np.random.default_rng(seed)
    makes, make_of = np.unique(field.team.to_numpy(str), return_inverse=True)
    level = s + rng.normal(0, drift, (draws, k)) + rng.normal(0, team_drift, (draws, len(makes)))[:, make_of]
    future, team_future, order_count = [], [], np.zeros((draws, len(everyone), 3))
    team_count = np.zeros((draws, len(makes), 3))
    first_only, team_points = rules.best_car_only(year), rules.team_scale(year)
    for _, scale, main in events:
        key = np.where(rng.random((draws, k)) < (fail if main else fail / 3), -1e5, level) + rng.gumbel(size=(draws, k))
        rank = np.argsort(np.argsort(-key, 1), 1)
        take = lambda pts: np.where((rank < len(pts)) & (key > -5e4), np.append(pts, 0)[np.minimum(rank, len(pts))], 0.)  # noqa: B023
        got = take(scale)
        future.append(np.pad(got, ((0, 0), (0, len(everyone) - k))))
        team_got = take(team_points) if first_only else got
        team_future.append(np.stack([team_got[:, make_of == i].max(1) if first_only else team_got[:, make_of == i].sum(1) for i in range(len(makes))], 1))
        if main:
            for j in range(3):
                order_count[:, :k, j] += rank == j
                team_count[:, :, j] += np.stack([(rank == j)[:, make_of == i].any(1) for i in range(len(makes))], 1)

    def most(e, team):
        """The most one race can still give: a win, for a constructor also second place where both cars score, and the fastest lap."""
        fast = e[2] and year in rules.FASTEST and not (team and first_only)
        return (team_points[0] if team and first_only else e[1][0]) + (e[1][1] if team and not first_only else 0) + fast

    def finish(who, known_names, known, upcoming, count, team):
        """Season totals under the counting rule, then the winner by points and by places."""
        row = {n: i for i, n in enumerate(known_names)}
        past = np.stack([known[row[n]] if n in row else np.zeros(known.shape[1]) for n in who])
        far = np.array([e[0] for e in events], int)
        # A sprint counts together with the race of its weekend. No season with dropped results had sprints.
        total = rules.counted(np.concatenate([np.repeat(past[None], draws, 0), np.stack(upcoming, 2)], 2) if upcoming else past[None], np.concatenate([rounds, far]), year, team)
        p = rules.places(year, "team" if team else "driver_id", after).reindex(who).fillna(0).to_numpy()[:, :3]
        tie = (p + count) @ np.array([1e-3, 1e-6, 1e-9])
        chance = np.bincount((total + tie + rng.random(tie.shape) * 1e-12).argmax(1), minlength=len(who)) / draws
        best = np.stack([past[:, i] for i in range(past.shape[1])] + [np.full(len(who), most(e, team)) for e in events], 1)
        return dict(names=list(who), points=rules.counted(past, rounds, year, team), chance=chance, reach=rules.counted(best, np.concatenate([rounds, far]), year, team))
    team_names, _, team_gains = rules.by_race(year, "team")
    all_makes = list(makes) + [n for n in team_names if n not in set(makes)]
    pad = len(all_makes) - len(makes)
    return dict(year=year, after=after, races_left=sum(e[2] for e in events), available=dict(driver=float(sum(most(e, False) for e in events)), team=float(sum(most(e, True) for e in events))), share=after / max(races_planned(year, after, last), after + 1),
                driver=finish(everyone, names, gains, future, order_count, False),
                team=finish(all_makes, team_names, team_gains[:, :len(rounds)], [np.pad(f, ((0, 0), (0, pad))) for f in team_future], np.pad(team_count, ((0, 0), (0, pad), (0, 0))), True))


def champions(year):
    t = rules.tables()
    pick = lambda name, col: str(t[name][(t[name].year == year) & (t[name].position_number == 1)][col].iloc[0])
    return dict(driver=pick("driver_standings", "driver_id"), team=pick("constructor_standings", "team") if year >= 1958 else None)


BINS = np.array([1e-9, .05, .1, .2, .3, .5, .75, 1.])


class Tables:
    """What earlier seasons say. `add` is called with a season only after all forecasts of that season are made."""

    def __init__(self):
        self.kept, self.of = np.full(4, 1.), np.full(4, 2.)
        self.hit, self.n = np.zeros((4, 9)), np.zeros((4, 9))
        self.seasons = 0

    @staticmethod
    def cell(points, available):
        return np.digitize((points.max() - points) / max(available, 1), BINS)

    def leader(self, points, reach, stage):
        lead, open_ = points == points.max(), reach >= points.max()
        p, others = lead / lead.sum(), open_ & ~lead
        if not others.any():
            return p
        keep = self.kept[stage] / self.of[stage]
        return p * keep + (1 - keep) * others / others.sum()

    def table(self, points, reach, available, stage):
        c = self.cell(points, available)
        every = (self.hit.sum(0) + .01) / (self.n.sum(0) + 1)
        p = (self.hit[stage] + 5 * every)[c] / (self.n[stage] + 5)[c]
        p = np.where(reach >= points.max(), p, 0)
        return p / p.sum()

    def add(self, cases):
        for points, available, stage, truth in cases:
            lead = points == points.max()
            self.kept[stage] += (lead & truth).sum() / lead.sum()
            self.of[stage] += 1
            c = self.cell(points, available)
            np.add.at(self.hit[stage], c, truth)
            np.add.at(self.n[stage], c, 1)
        self.seasons += 1


def forecasts(who, first=1950, draws=1000):
    """One row per method, round and season, and the single chances for the calibration table."""
    tab, rows, single = Tables(), [], []
    start = first if who == "driver" else 1958
    for y in range(start, LAST + 1):
        champion, cases = champions(y)[who], []
        run = int(rules.tables()["races"].query("year == @y")["round"].max())
        for after in range(1, run):
            sim = SIMS.get((y, after)) or SIMS.setdefault((y, after), simulate(y, after, draws if y >= FIRST else 2))
            v = sim[who]
            points, truth, stage = v["points"], np.array([n == champion for n in v["names"]]), min(int(4 * sim["share"]), 3)
            available = sim["available"][who]
            cases.append((points, available, stage, truth))
            if y < FIRST or tab.seasons < 5:
                continue
            open_ = v["reach"] >= points.max()
            given = {"Even": open_ / open_.sum(), "Leader": tab.leader(points, v["reach"], stage), "Gap table": tab.table(points, v["reach"], available, stage),
                     "Gap rule": gap_probability(points, available, SETTINGS["beta"]), "Simulation": v["chance"]}
            for m, p in given.items():
                p = (1 - MIX) * p + MIX / len(p)
                rows.append(dict(method=m, year=y, after=after, stage=stage, nll=float(-np.log(p[truth].sum() if truth.any() else MIX / len(p))), brier=float(((p - truth) ** 2).sum() + (not truth.any())), top1=float((p[truth] >= p.max() - 1e-12).sum() / (p >= p.max() - 1e-12).sum()), champion=float(p[truth].sum())))
                single += [(m, y, float(a), bool(b)) for a, b, o in zip(p, truth, open_) if o or b]
        tab.add(cases)
    return pd.DataFrame(rows), pd.DataFrame(single, columns=["method", "year", "p", "won"])


SIMS: dict = {}


def slope(p, won):
    """Slope and height of the outcome on the log-odds given. 1 and 0 are perfect, a slope below 1 means too sure."""
    x, w = np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))), np.array([0., 1.])
    X = np.column_stack([np.ones(len(x)), x])
    for _ in range(30):
        q = 1 / (1 + np.exp(-np.clip(X @ w, -500, 500)))
        w = w + np.linalg.solve((X * (q * (1 - q))[:, None]).T @ X + 1e-6 * np.eye(2), X.T @ (won - q))
    return w


def calibration(single, draws=200, seed=4):
    out = {}
    for m, g in single.groupby("method"):
        p, won = g.p.to_numpy(), g.won.to_numpy(float)
        b = np.minimum((p * 10).astype(int), 9)
        table = [dict(low=k / 10, high=(k + 1) / 10, given=float(p[b == k].mean()), happened=float(won[b == k].mean()), n=int((b == k).sum()), seasons=int(g.year[b == k].nunique())) for k in range(10) if (b == k).any()]
        w = slope(p, won)
        blocks, rng = [i for i in g.groupby("year").indices.values()], np.random.default_rng(seed)
        boot = []
        for _ in range(draws):
            i = np.concatenate([blocks[j] for j in rng.integers(0, len(blocks), len(blocks))])
            boot.append(slope(p[i], won[i])[1])
        out[m] = dict(bins=table, slope=float(w[1]), low=float(np.percentile(boot, 2.5)), high=float(np.percentile(boot, 97.5)), error=float(sum(t["n"] * abs(t["given"] - t["happened"]) for t in table) / len(p)))
    return out


def summary(rows, years, base="Gap rule"):
    r = rows[rows.year.between(*years)]
    season = r.groupby(["method", "year"])[["nll", "brier", "top1"]].mean()
    out = {}
    for m in METHODS:
        s = season.loc[m]
        out[m] = dict(nll=float(s.nll.mean()), brier=float(s.brier.mean()), top1=float(s.top1.mean()), seasons=len(s), against_gap_rule=paired(s.nll, season.loc[base].nll), against_leader=paired(s.nll, season.loc["Leader"].nll),
                      brier_against_gap_rule=paired(s.brier, season.loc[base].brier))
    return out


def stages(rows, years):
    r = rows[rows.year.between(*years)]
    out = {}
    for k, name in enumerate(STAGES):
        season = r[r.stage == k].groupby(["method", "year"])[["nll", "brier"]].mean()
        out[name] = {m: dict(nll=float(season.loc[m].nll.mean()), brier=float(season.loc[m].brier.mean()), seasons=len(season.loc[m]), against_gap_rule=paired(season.loc[m].nll, season.loc["Gap rule"].nll, 4000)) for m in METHODS}
    return out


def verdict(rows):
    clean, later = summary(rows, (1958, 2003)), summary(rows, (2004, 2026))
    out = {}
    for m in METHODS:
        if m != "Gap rule":
            a, b = clean[m]["against_gap_rule"], later[m]["against_gap_rule"]
            out[m] = dict(clean=a, later=b, candidate=bool(a["high"] < 0 and b["mean"] < 0), worse=bool(a["low"] > 0 and b["mean"] > 0))
    return out


def rule_table():
    return dict(driver=[rules.check(y) for y in range(1950, LAST + 1)], team=[rules.check(y, True) for y in range(1958, LAST + 1)])


def study(draws=1000):
    checks = rule_table()
    out = dict(created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), protocol="docs/CHAMPIONSHIP.md", settings=SETTINGS, draws=draws, mix=MIX, stages=STAGES, rules=checks)
    for who in ("driver", "team"):
        rows, single = forecasts(who, draws=draws)
        print(who, rows.groupby("method").nll.mean().round(4).to_dict(), flush=True)
        out[who] = dict(groups={g: summary(rows, y) for g, y in GROUPS.items()}, everything=summary(rows, (FIRST, LAST)), by_stage={"1958 to 2003": stages(rows, (1958, 2003)), "2004 to 2026": stages(rows, (2004, 2026))}, verdict=verdict(rows),
                        calibration={"1958 to 2003": calibration(single[single.year <= 2003]), "2004 to 2026": calibration(single[single.year >= 2004])},
                        seasons=rows.groupby(["year", "method"]).nll.mean().unstack().round(4).reset_index().to_dict("records"))
        rows.to_parquet(sys.argv[1] + f"/{who}.parquet") if len(sys.argv) > 1 else None
    (REPORTS / "championship_v7.json").write_text(json.dumps(out, indent=None, default=lambda v: v.item()))
    return out


if __name__ == "__main__":
    s = study()
    for who in ("driver", "team"):
        for g, block in s[who]["groups"].items():
            print("==", who, g)
            for m, r in block.items():
                v = r["against_gap_rule"]
                print(f"{m:12}{r['nll']:.3f} brier {r['brier']:.3f} top1 {r['top1']:.2f}  {v['mean']:+.3f} [{v['low']:+.3f}, {v['high']:+.3f}]")
        print({m: (v["candidate"], v["worse"]) for m, v in s[who]["verdict"].items()}, {k: {m: (round(c["slope"], 2), round(c["low"], 2), round(c["high"], 2)) for m, c in v.items()} for k, v in s[who]["calibration"].items()})
