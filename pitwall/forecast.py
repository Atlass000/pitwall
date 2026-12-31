"""Pre-race winner, retirement and title forecasts on decades of results. Plan: docs/PROTOCOL_V6.md

python -m pitwall.forecast dev     development seasons, 2004-2013
python -m pitwall.forecast test    the single scoring run on 2014-2022, plus 2023-2026, and the files the app reads
"""
import json
import sys
from datetime import datetime, timezone
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from .config import REPORTS, THREADS
from .history import FEATURES, stored_features, table
from .predict import fill_to, paired, plackett, softmax

WINDOW = 8
DEV, TEST, SEEN = range(2004, 2014), range(2014, 2023), range(2023, 2027)
CORE = ["log_grid", "front_row", "q_gap", "fp_gap", "form", "team_form", "pace_form", "team_pace", "circuit_form", "sticky_grid", "penalty", "points_share", "dnf_team"]


# ------------------------------------------------------------ winner and podium
class GridTable:
    def fit(self, races):
        w, p, n = np.full(30, .02), np.full(30, .06), np.full(30, 1.)
        for d in races:
            g = d.grid.to_numpy(int)
            np.add.at(n, g, 1)
            np.add.at(w, g[d.finish.to_numpy() == 1], 1)
            np.add.at(p, g[d.finish.to_numpy() <= 3], 1)
        self.w, self.p = w / n, p / n
        return self

    def predict(self, d):
        g = d.grid.to_numpy(int)
        alive = np.ones((1, len(g)), bool)
        return dict(win=self.w[g] / self.w[g].sum(), podium=fill_to(self.p[g][None], alive, 3)[0])


class Order:
    """Plackett-Luce over the first places, linear in the features."""
    def __init__(self, cols, l2=2., depth=3):
        self.cols, self.l2, self.depth = cols, l2, depth

    def fit(self, races):
        X = [d[self.cols].to_numpy(float) for d in races]
        self.mean, self.std = np.concatenate(X).mean(0), np.concatenate(X).std(0) + 1e-9
        m = max(map(len, X))
        B, A = np.zeros((len(X), m, len(self.cols))), np.zeros((len(X), m), bool)
        for i, x in enumerate(X):  # rows are already in finishing order
            B[i, :len(x)], A[i, :len(x)] = (x - self.mean) / self.std, True

        def loss(w):
            s = np.where(A, B @ w, -1e9)
            value, grad = self.l2 * w @ w / 2, self.l2 * w
            for k in range(self.depth):
                p = softmax(s[:, k:])
                value -= np.log(p[:, 0] + 1e-300).sum() / (k + 1)
                grad = grad - (B[:, k] - np.einsum("rc,rcf->rf", p, B[:, k:])).sum(0) / (k + 1)
            return value, grad
        self.w = minimize(loss, np.zeros(len(self.cols)), jac=True).x
        return self

    def predict(self, d):
        s = (d[self.cols].to_numpy(float) - self.mean) / self.std @ self.w
        out = plackett(s[None], 3000)
        return dict(win=out["win"][0], podium=out["podium"][0])


class Trees:
    """Binary heads for win and podium, rescaled so a race has one winner and three podiums."""
    def __init__(self, kind="lgbm"):
        self.kind = kind

    def make(self):
        if self.kind == "lgbm":
            from lightgbm import LGBMClassifier
            return LGBMClassifier(num_leaves=5, n_estimators=150, learning_rate=.03, min_child_samples=60, subsample=.7, subsample_freq=1, colsample_bytree=.5, reg_lambda=20, verbose=-1, n_jobs=THREADS, random_state=0)
        if self.kind == "xgb":
            from xgboost import XGBClassifier
            return XGBClassifier(max_depth=2, n_estimators=200, learning_rate=.03, min_child_weight=5, subsample=.7, colsample_bytree=.5, reg_lambda=20, n_jobs=THREADS, random_state=0)
        if self.kind == "cat":
            from catboost import CatBoostClassifier
            return CatBoostClassifier(depth=3, iterations=250, learning_rate=.04, l2_leaf_reg=20, verbose=0, thread_count=THREADS, random_seed=0, allow_writing_files=False)
        from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
        cls = RandomForestClassifier if self.kind == "forest" else ExtraTreesClassifier
        return cls(300, min_samples_leaf=15, max_features=.4, n_jobs=THREADS, random_state=0)

    def fit(self, races):
        d = pd.concat(races)
        X = d[FEATURES].to_numpy(float)
        self.win = self.make().fit(X, d.finish.to_numpy() == 1)
        self.podium = self.make().fit(X, d.finish.to_numpy() <= 3)
        return self

    def predict(self, d):
        X = d[FEATURES].to_numpy(float)
        w = np.maximum(self.win.predict_proba(X)[:, 1], 1e-4)
        return dict(win=w / w.sum(), podium=fill_to(self.podium.predict_proba(X)[:, 1][None], np.ones((1, len(d)), bool), 3)[0])


WINNER = {
    "Grid": GridTable,
    "Grid + form": lambda: Order(["log_grid", "form", "team_form"]),
    "Order model": lambda: Order(CORE),
    "LightGBM": lambda: Trees("lgbm"), "XGBoost": lambda: Trees("xgb"), "CatBoost": lambda: Trees("cat"),
    "Random forest": lambda: Trees("forest"), "Extra trees": lambda: Trees("extra"),
}
BLEND = ("Order model", "CatBoost", "Extra trees")


def favourite(win):
    """1 when the winner, always the first row, was the favourite. Shared favourites share the credit, so row order cannot help."""
    return float(win[0] == win.max()) / (win == win.max()).sum()


def by_race(data, years):
    return [(y, [g for _, g in data[data.year == y].groupby("race_id")]) for y in years]


def history(data, year):
    return [g for _, g in data[(data.year < year) & (data.year >= year - WINDOW)].groupby("race_id")]


def winner_scores(data, years, names=None, keep=None):
    rows = []
    for y, races in by_race(data, years):
        past = history(data, y)
        fits = {m: WINNER[m]().fit(past) for m in (names or WINNER)}
        for d in races:
            preds = {m: f.predict(d) for m, f in fits.items()}
            if all(b in preds for b in BLEND):
                preds["Blend"] = {k: np.mean([preds[b][k] for b in BLEND], 0) for k in ("win", "podium")}
            if keep is not None:
                b = preds["Blend"]
                keep.append(pd.DataFrame(dict(race_id=d.race_id.astype(int), driver_id=d.driver_id.astype(str), win=b["win"], podium=b["podium"], grid_only=preds["Grid"]["win"])))
            pod = d.finish.to_numpy() <= 3
            for m, p in preds.items():
                rows.append(dict(model=m, year=y, race_id=int(d.race_id.iloc[0]), circuit=d.circuit_id.iloc[0], nll=-np.log(max(p["win"][0], 1e-4)), top1=favourite(p["win"]),
                                 podium=float(((p["podium"] - pod) ** 2).mean()), p_winner=float(p["win"][0]), top=float(p["win"].max())))
    return pd.DataFrame(rows)


def summarise(rows, base, unit="race_id", measure="nll", extra=("top1", "podium")):
    wide = rows.pivot_table(index=unit, columns="model", values=measure)
    out = {}
    for m in wide:
        s = rows[rows.model == m]
        out[m] = {measure: float(wide[m].mean()), **{e: float(s[e].mean()) for e in extra}, "vs_baseline": paired(wide[m], wide[base]), "by_year": {int(k): float(v) for k, v in s.groupby("year")[measure].mean().items()}}
    return dict(sorted(out.items(), key=lambda kv: kv[1][measure]))


# ------------------------------------------------------------ retirement
def dnf_scores(data, years, keep=None):
    from lightgbm import LGBMClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    cols = ["dnf_driver", "dnf_team", "grid", "form", "team_form", "circuit_rate", "recent_rate"]
    data = data.copy()
    per = data.groupby("race_id").agg(rate=("dnf", "mean"), circuit=("circuit_id", "first"))
    per["recent_rate"] = per.rate.shift().rolling(20, min_periods=1).mean().fillna(.3)
    ratio = per.rate / per.recent_rate
    per["circuit_rate"] = [np.mean([*ratio[:i][per.circuit[:i] == c].tail(6), 1., 1., 1.]) for i, c in enumerate(per.circuit)]
    data = data.merge(per[["recent_rate", "circuit_rate"]], left_on="race_id", right_index=True)
    rows, truth = [], {}
    for y in years:
        past, now = data[(data.year < y) & (data.year >= y - WINDOW)], data[data.year == y]
        fits = {"Logistic": make_pipeline(StandardScaler(), LogisticRegression(C=.1)), "LightGBM": LGBMClassifier(num_leaves=4, n_estimators=120, learning_rate=.03, min_child_samples=100, reg_lambda=20, verbose=-1, n_jobs=THREADS, random_state=0)}
        preds = {"Field rate": now.recent_rate.to_numpy(), **{m: f.fit(past[cols], past.dnf).predict_proba(now[cols])[:, 1] for m, f in fits.items()}}
        if keep is not None:
            keep.append(pd.DataFrame(dict(race_id=now.race_id.astype(int), driver_id=now.driver_id.astype(str), retire=np.clip(preds["Logistic"], .005, .95))))
        for m, p in preds.items():
            p = np.clip(p, .005, .95)
            t = now.assign(ll=-(now.dnf * np.log(p) + (1 - now.dnf) * np.log(1 - p)))
            truth.setdefault(m, []).append((now.dnf.to_numpy(), p))
            rows += [dict(model=m, year=y, race_id=int(k), nll=v) for k, v in t.groupby("race_id").ll.mean().items()]
    out = summarise(pd.DataFrame(rows), "Field rate", extra=())
    for m, v in truth.items():
        out[m]["auc"] = float(roc_auc_score(np.concatenate([a for a, _ in v]), np.concatenate([b for _, b in v])))
    return out


# ------------------------------------------------------------ title
def scale(year, sprint=False):
    if sprint:
        return np.array([3, 2, 1.]) if year == 2021 else np.array([8, 7, 6, 5, 4, 3, 2, 1.])
    return np.array([10, 6, 4, 3, 2, 1.]) if year < 2003 else np.array([10, 8, 6, 5, 4, 3, 2, 1.]) if year < 2010 else np.array([25, 18, 15, 12, 10, 8, 6, 4, 2, 1.])


STATE = ["form", "team_form", "pace_form", "team_pace", "points_share"]


@lru_cache(maxsize=2)
def sources():
    return stored_features(), table("results"), table("sprint"), table("races").sort_values(["year", "round"]), table("driver_standings")


@lru_cache(maxsize=64)
def strength_model(year):
    return Order(STATE, 2., 6).fit(history(sources()[0], year))


# Races on the official calendar after each round, where it changed once a season had begun: {year: {from round: total}}.
# Sources and dates are in docs/PROTOCOL_V6.md. Other seasons use the calendar as it was run.
CALENDAR = {2020: {1: 8, 2: 10, 4: 13, 7: 17}, 2021: {1: 23, 12: 22}, 2023: {1: 23, 6: 22}, 2026: {1: 24, 2: 22, 11: 23}}


def races_planned(year, after, run):
    """How many races the season was expected to have, judged after a round."""
    known = CALENDAR.get(year, {})
    return next((known[r] for r in sorted(known, reverse=True) if r <= after), run)


@lru_cache(maxsize=512)
def standing_after(year, after):
    """Points, places and recent form after a round, from results up to that round. The sprints left come from the calendar as it was run."""
    data, results, sprint, races, _ = sources()
    cal = races[races.year == year]
    ids = cal[cal["round"] <= after].id
    left = cal[cal["round"] > after]
    past = pd.concat([t.loc[t.race_id.isin(ids), ["driver_id", "constructor_id", "points"]].dropna() for t in (results, sprint)])
    points = past.groupby("driver_id").points.sum().to_dict()
    mains = results[results.race_id.isin(ids)]
    places = {k: mains[mains.position_number == k].groupby("driver_id").size().to_dict() for k in (1, 2, 3)}
    # State after the last race: recomputed from known races only, by asking what a next race would see.
    field = mains.sort_values("race_id").drop_duplicates("driver_id", keep="last")
    field = field[field["round"] >= after - 3]
    seen = data[data.race_id.isin(ids) | (data.year < year)]

    def recent(who, col, value, size, default):
        known = seen.loc[seen[who] == value, col]
        return known.tail(size).mean() if len(known) else default
    top = max(*points.values(), 1)
    rows = []
    for x in field.itertuples():
        team = recent("constructor_id", "score", x.constructor_id, 12, .4)
        tp = recent("constructor_id", "q_gap", x.constructor_id, 8, 2.5)
        rows.append((recent("driver_id", "score", x.driver_id, 6, team), team, recent("driver_id", "q_gap", x.driver_id, 5, tp), tp, points.get(x.driver_id, 0) / top))
    state = pd.DataFrame(rows, columns=STATE)
    fail = seen[seen.year >= year - 1].dnf.tail(400).mean()
    return field.reset_index(drop=True), state, points, places, fail, left, int(cal["round"].max()), past.groupby("constructor_id").points.sum().to_dict()


def title(year, after, draws=2000, drift=.5, team_drift=.5, seed=3, out=(), model=None):
    """Title chances after a round."""
    field, state, points, places, fail, left, last, con = standing_after(year, after)
    m = model or strength_model(year)
    s = (state[STATE].to_numpy(float) - m.mean) / m.std @ m.w
    drivers = field.driver_id.tolist()
    gone = [d for d in points if d not in drivers]
    rng = np.random.default_rng(seed)
    k = len(drivers)
    teams, team_of = np.unique(field.constructor_id.to_numpy(str), return_inverse=True)
    level = s + rng.normal(0, drift, (draws, k)) + rng.normal(0, team_drift, (draws, len(teams)))[:, team_of]
    level[:, [i for i, d in enumerate(drivers) if d in out]] = -1e6
    total = np.tile(np.array([points.get(d, 0.) for d in drivers]), (draws, 1))
    tie = np.tile(np.array([sum(places[j].get(d, 0) * 10. ** (-3 * j) for j in places) for d in drivers]), (draws, 1))
    races = max(races_planned(year, after, last) - after, 0)
    events = [(scale(year) * (2 if year == 2014 and i == races - 1 else 1), True) for i in range(races)]
    # The history has no sprint dates before 2024. Which races have a sprint was in the calendar, so the results table may say it.
    sprints = int((left.sprint_race_date.notna() | left.id.isin(sources()[2].race_id)).sum())
    events += [(scale(year, True), False)] * sprints
    for pts, main in events:
        key = np.where(rng.random((draws, k)) < (fail if main else fail / 3), -1e5, level) + rng.gumbel(size=(draws, k))
        rank = np.argsort(np.argsort(-key, 1), 1)
        total += np.where((rank < len(pts)) & (key > -5e4), np.append(pts, 0)[np.minimum(rank, len(pts))], 0)
        if main:
            for j in (1, 2, 3):
                tie += (rank == j - 1) * 10. ** (-3 * j)
    champion = (total + tie + rng.random(total.shape) * 1e-12).argmax(1)
    chance = np.bincount(champion, minlength=k) / draws
    best = float(sum(p[0] for p, _ in events)) + (races if 2019 <= year <= 2024 else 0)
    rows = [dict(driver=d, team=field.constructor_id.iloc[i], points=float(points.get(d, 0)), title=float(chance[i]), mean=float(total[:, i].mean()), low=float(np.percentile(total[:, i], 5)), high=float(np.percentile(total[:, i], 95)),
                 best=float(points.get(d, 0) + best), can_win=bool(points.get(d, 0) + best >= max(points.values()))) for i, d in enumerate(drivers)]
    rows += [dict(driver=d, team=None, points=float(points[d]), title=0., mean=float(points[d]), low=float(points[d]), high=float(points[d]), best=float(points[d]), can_win=False) for d in gone]
    now = np.array([points.get(d, 0.) for d in drivers])
    ct = np.stack([(total - now)[:, team_of == i].sum(1) + con.get(t, 0) for i, t in enumerate(teams)], 1)
    share = np.bincount((ct + rng.random(ct.shape) * 1e-6).argmax(1), minlength=len(teams)) / draws
    constructors = [dict(team=t, points=float(con.get(t, 0)), title=float(share[i]), mean=float(ct[:, i].mean()), low=float(np.percentile(ct[:, i], 5)), high=float(np.percentile(ct[:, i], 95))) for i, t in enumerate(teams)]
    return dict(year=year, after=after, remaining=races, sprints_left=sprints, max_points=best, kind="simulated", drivers=sorted(rows, key=lambda r: (-r["title"], -r["points"])), constructors=sorted(constructors, key=lambda r: (-r["title"], -r["points"])))


def gap_probability(points, available, beta):
    p = np.asarray(points, float)
    return softmax(beta * (p - p.max()) / max(available, 1))


def title_scores(years, drift, team_drift, beta, draws=1000):
    *_, races, standings = sources()
    rows = []
    for y in years:
        champion = standings[(standings.year == y) & (standings.position_number == 1)].driver_id.iloc[0]
        for after in range(1, int(races[races.year == y]["round"].max())):
            sim = title(y, after, draws, drift, team_drift)
            names = [d["driver"] for d in sim["drivers"]]
            pts = np.array([d["points"] for d in sim["drivers"]])
            truth = np.array([n == champion for n in names]) * 1.
            leader = (pts == pts.max()) / (pts == pts.max()).sum()
            for m, p in (("Leader", leader), ("Gap", gap_probability(pts, sim["max_points"], beta)), ("Simulation", np.array([d["title"] for d in sim["drivers"]]))):
                rows.append(dict(model=m, year=y, after=after, brier=float(((p - truth) ** 2).sum() + (0 if truth.any() else 1)), p_champion=float(p @ truth)))
    return pd.DataFrame(rows)


def fit_gap(years):
    *_, races, standings = sources()
    cases = []
    for y in years:
        champion = standings[(standings.year == y) & (standings.position_number == 1)].driver_id.iloc[0]
        for after in range(1, int(races[races.year == y]["round"].max())):
            sim = title(y, after, 2)
            cases.append((np.array([d["points"] for d in sim["drivers"]]), sim["max_points"], np.array([d["driver"] == champion for d in sim["drivers"]])))
    grid = np.linspace(1, 30, 59)
    return float(grid[np.argmin([np.mean([((gap_probability(p, a, b) - t) ** 2).sum() for p, a, t in cases]) for b in grid])])


def show(block, measure):
    for m, r in block.items():
        v = r["vs_baseline"]
        print(f"{m:15}{r[measure]:8.4f} " + " ".join(f"{k}={r[k]:.3f}" for k in ("top1", "podium", "auc") if k in r) + f"  {v['mean']:+.4f} [{v['low']:+.4f}, {v['high']:+.4f}] {v['races_better']}/{v['races']}")


SETTINGS = dict(drift=.3, team_drift=.6, beta=25.)  # best of nine on 2004-2013, frozen before the test


def main(mode):
    data = sources()[0]
    if mode == "dev":
        show(summarise(winner_scores(data, DEV), "Grid"), "nll")
        show(dnf_scores(data, DEV), "nll")
        beta = fit_gap(DEV)
        print("gap beta", beta)
        for a in (.3, .6, 1.):
            for b in (.3, .6, 1.):
                s = title_scores(DEV, a, b, beta, 600)
                print(a, b, s.groupby("model").brier.mean().round(4).to_dict())
        return
    out = dict(created_utc=datetime.now(timezone.utc).isoformat(), protocol="docs/PROTOCOL_V6.md", settings=SETTINGS, chosen=CHOSEN, decision=DECISION)
    wins, exits = [], []
    for name, years in (("development", DEV), ("test", TEST), ("seen", SEEN)):
        w = winner_scores(data, years, keep=wins)
        t = title_scores(years, **SETTINGS)
        season = t.groupby(["model", "year"], as_index=False).brier.mean()
        out[name] = dict(winner=summarise(w, "Grid"), winner_vs_form=summarise(w, "Grid + form"), retirement=dnf_scores(data, years, exits), title_vs_leader=summarise(season, "Leader", "year", "brier", ()), title_vs_gap=summarise(season, "Gap", "year", "brier", ()),
                         title_by_stage=t.assign(stage=t.after / t.groupby("year").after.transform("max")).assign(third=lambda d: np.minimum((d.stage * 3).astype(int), 2)).groupby(["model", "third"]).brier.mean().unstack().round(4).to_dict("index"))
        pw = w[w.model == CHOSEN["winner"]]
        out[name]["races"] = pw[["year", "race_id", "circuit", "nll", "top1", "p_winner"]].to_dict("records")
        print("=====", name)
        for k, m in (("winner", "nll"), ("retirement", "nll"), ("title_vs_leader", "brier"), ("title_vs_gap", "brier")):
            print("--", k)
            show(out[name][k], m)
    (REPORTS / "forecast_v6.json").write_text(json.dumps(out, indent=1, default=str))
    pd.concat(wins).merge(pd.concat(exits), on=["race_id", "driver_id"]).to_parquet(REPORTS / "prerace_v6.parquet", index=False)


# The candidates frozen before the test, then what the decision rule made of them.
CHOSEN = dict(winner="Blend", retirement="Logistic", title="Simulation")
DECISION = dict(winner="Blend", retirement="Logistic", title="Gap", note="The title simulation beat the leader rule but only tied the points-gap rule on 2014-2022, so the simpler rule is the default.")

if __name__ == "__main__":
    from pitwall import forecast
    forecast.main(sys.argv[1] if len(sys.argv) > 1 else "dev")
