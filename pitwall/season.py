"""Pre-race forecasts, championship simulation and driver ratings from official results and real laps."""
import json
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from .config import REPORTS, InputError
from .etl import load
from .features import form_table
from .forecast import races_planned
from .predict import paired, softmax

POINTS = np.array([25, 18, 15, 12, 10, 8, 6, 4, 2, 1])
SPRINT = np.array([8, 7, 6, 5, 4, 3, 2, 1])
# Sprint weekends come from the session list, so the count is known. Sprint results are not in the archive.


def entries():
    r = load("results")
    r = r[~r.status.isin(["Did not start", "Withdrew"])].copy()
    r["order"] = r.season * 100 + r["round"]
    return r.merge(form_table(load("results")), on=["order", "driver_id"]).sort_values(["order", "position"], ignore_index=True)


def design(d, grid):
    n = len(d)
    form = d[["form_driver", "form_team", "form_grid"]].to_numpy(float)
    if not grid:
        return form
    g = d.grid.where(d.grid > 0, n).to_numpy(float)
    return np.column_stack([form, np.log(g), g / 10])


def fit_order(races, grid, l2=1., top=10):
    """Plackett-Luce over the first ten finishers."""
    X = [design(d, grid) for d in races]  # rows already in finishing order
    mean, std = np.concatenate(X).mean(0), np.concatenate(X).std(0)
    X = [(x - mean) / std for x in X]

    def loss(w):
        value, grad = l2 * (w @ w) / 2, l2 * w
        for x in X:
            s = x @ w
            for k in range(min(top, len(s) - 1)):
                p = softmax(s[k:])
                value -= np.log(p[0]) / top
                grad = grad - (x[k] - p @ x[k:]) / top
        return value, grad
    return dict(w=minimize(loss, np.zeros(X[0].shape[1]), jac=True).x, mean=mean, std=std, grid=grid)


def strength(model, d):
    return (design(d, model["grid"]) - model["mean"]) / model["std"] @ model["w"]


def prerace_study():
    e = entries()
    races = {k: d for k, d in e.groupby("order")}
    dev = [d for k, d in races.items() if k < 202500 and k >= 202306]  # earlier races have no form history
    full, form_only = fit_order(dev, True), fit_order(dev, False)
    table = np.full(30, .3)
    for d in dev:
        table[int(d.grid.iloc[0]) if d.grid.iloc[0] > 0 else len(d)] += 1
    out = {}
    for season in (2025, 2026):
        rows = {"Grid only": [], "Form only": [], "Grid + form": []}
        hits = {k: [] for k in rows}
        for d in (v for k, v in races.items() if k // 100 == season):
            g = d.grid.where(d.grid > 0, len(d)).astype(int).to_numpy()
            ps = {"Grid only": table[g] / table[g].sum(), "Form only": softmax(strength(form_only, d)), "Grid + form": softmax(strength(full, d))}
            for k, p in ps.items():
                rows[k].append(-np.log(p[0]))
                hits[k].append(p.argmax() == 0)
        out[str(season)] = {k: dict(nll=float(np.mean(v)), top1=float(np.mean(hits[k])), vs_grid=paired(v, rows["Grid only"])) for k, v in rows.items()}
    return out


@lru_cache(maxsize=4)
def season_model(before=2025):
    e = entries()
    dev = [d for k, d in e.groupby("order") if 202306 <= k < before * 100]
    if not dev:
        raise InputError("Title chances are learned from the seasons 2023 and 2024, which are not in this archive.")
    order = fit_order(dev, False)
    dnf = np.mean([d.status.isin(["Retired", "Accident", "Undertray"]).mean() for d in dev])
    return order, float(dnf)


def simulate(season, after, draws=4000, seed=9, drift=.35, out=(), remaining=None, bonus=None, gains=None):
    """Title chances after a round. Only results up to that round are read.

    Strength = recent form through a Plackett-Luce model, plus a season-long random error (drift).
    'out' lists drivers assumed to miss every remaining race. 'bonus' adds points, for example a penalty.
    'gains' holds one simulated race as points per draw for each code, see sim/title.py.
    """
    results = load("results")
    past = results[(results.season == season) & (results["round"] <= after)]
    if past.empty and after:
        raise InputError("No results for that round")
    calendar = load("races")
    rounds = calendar[(calendar.season == season)]["round"]
    # The races planned at that moment, not the ones that were run in the end: the calendar changed during 2023 and 2026.
    left = max(races_planned(season, after, int(rounds.max())) - after, 0) if remaining is None else int(remaining)
    # Everyone who has raced keeps their points. A driver missing for up to three rounds is assumed to return,
    # a longer absence is treated as permanent.
    grid = past.sort_values("round").drop_duplicates("driver_id", keep="last")
    gone = set(grid[grid["round"] < after - 3].code)
    model, dnf = season_model(min(season, 2025) if season > 2023 else 2025)
    # Form for the next, unseen race, computed by appending a placeholder event to known results.
    known = results[results.season * 100 + results["round"] <= season * 100 + after]
    ghost = grid.assign(round=after + 1)
    form = form_table(pd.concat([known, ghost]))
    form = form[form.order == season * 100 + after + 1]
    field = grid[["driver_id", "driver", "code", "constructor"]].merge(form, on="driver_id")
    s = strength(model, field)
    points = past.groupby("driver_id").points.sum().reindex(field.driver_id).fillna(0).to_numpy()
    for driver, value in (bonus or {}).items():
        points = points + np.where(field.code == driver, value, 0)
    s = np.where(field.code.isin(set(out) | gone), -1e3, s)
    rng = np.random.default_rng(seed)
    m = len(field)
    total = np.repeat(points[None], draws, 0).astype(float)
    # Equal points are settled by the number of wins, then second and third places, as the rules say.
    settle = np.array([1e-3, 1e-6, 1e-9])
    place = np.stack([past[past.position == k].groupby("driver_id").size().reindex(field.driver_id).fillna(0).to_numpy() for k in (1, 2, 3)], 1)
    tie = np.repeat((place @ settle)[None], draws, 0)
    if gains is not None:
        total += np.column_stack([gains.get(c, np.zeros(draws)) for c in field.code])
    level = s + rng.normal(0, drift, (draws, m))
    for _ in range(left):
        fail = rng.random((draws, m)) < dnf
        key = np.where(fail, -1e4, level) + rng.gumbel(size=(draws, m))
        rank = np.argsort(np.argsort(-key, 1), 1)
        gain = np.where(rank < 10, np.append(POINTS, 0)[np.minimum(rank, 10)], 0)
        running = ~fail & (level > -500)
        total += np.where(running, gain, 0)
        tie += np.where(running & (rank < 3), settle[np.minimum(rank, 2)], 0)
    title = np.zeros(m)
    np.add.at(title, (total + tie + rng.random(total.shape) * 1e-12).argmax(1), 1 / draws)
    teams = sorted(field.constructor.unique())
    team_now = past.groupby("constructor").points.sum()
    team_total = np.stack([total[:, (field.constructor == t).to_numpy()].sum(1) + team_now.get(t, 0) - points[(field.constructor == t).to_numpy()].sum() for t in teams], 1)
    team_place = np.stack([past[past.position == k].groupby("constructor").size().reindex(teams).fillna(0).to_numpy() for k in (1, 2, 3)], 1) @ settle
    team_tie = np.stack([(tie - (place @ settle))[:, (field.constructor == t).to_numpy()].sum(1) for t in teams], 1) + team_place
    team_title = np.bincount((team_total + team_tie + rng.random(team_total.shape) * 1e-12).argmax(1), minlength=len(teams)) / draws
    # Sprint results are unknown, so allow the most they could ever swing. Nobody is ruled out wrongly.
    sessions = load("sessions")
    sprints = int(((sessions.year == season) & (sessions.session_name == "Sprint") & ~sessions.is_cancelled.fillna(False).astype(bool)).sum())
    most = 26 if season <= 2024 else 25  # the fastest lap gave a point until 2024
    lead = points.max()
    drivers = [dict(code=r.code, driver=r.driver, team=r.constructor, points=float(points[i]), title=float(title[i]), mean=float(total[:, i].mean()),
                    low=float(np.percentile(total[:, i], 5)), high=float(np.percentile(total[:, i], 95)), can_win=bool(points[i] + most * left + 8 * sprints >= lead))
               for i, r in enumerate(field.itertuples())]
    constructors = [dict(team=t, points=float(team_now.get(t, 0)), title=float(team_title[i]), mean=float(team_total[:, i].mean()),
                         low=float(np.percentile(team_total[:, i], 5)), high=float(np.percentile(team_total[:, i], 95))) for i, t in enumerate(teams)]
    return dict(season=season, after=after, remaining=left, kind="simulated", drivers=sorted(drivers, key=lambda d: (-d["title"], -d["mean"])),
                constructors=sorted(constructors, key=lambda d: (-d["title"], -d["mean"])),
                note="Grand Prix points only. Sprint results are missing from the archive, so totals sit below the official tables."
                + (" The 2023 view is illustrative: that season also trained the model." if season == 2023 else ""))


def championship_study():
    """Score title forecasts after every round against the Grand Prix points champion."""
    results = load("results")
    out = {}
    for season in (2024, 2025, 2026):
        r = results[results.season == season]
        champion = r.groupby("code").points.sum().idxmax()
        last = int(r["round"].max())
        rows = []
        for after in range(1, last):
            sim = simulate(season, after, draws=1500)
            p = {d["code"]: d["title"] for d in sim["drivers"]}
            now = r[r["round"] <= after].groupby("code").points.sum()
            rows.append(dict(after=after, p_champion=p.get(champion, 0.), leader=now.idxmax(), leader_correct=bool(now.idxmax() == champion),
                             brier=float(sum((v - (c == champion)) ** 2 for c, v in p.items()))))
        leader_brier = float(np.mean([0 if x["leader_correct"] else 2 for x in rows]))
        out[str(season)] = dict(champion_gp_points=champion, brier=float(np.mean([x["brier"] for x in rows])), points_leader_brier=leader_brier, rounds=rows)
    return out


def reconcile():
    """Official totals minus Grand Prix points. The gap must equal sprint points."""
    s, r = load("standings"), load("results")
    sessions = load("sessions")
    out = {}
    for season in (2025, 2026):
        official = s[(s.season == season) & (s.kind == "driver")].set_index("entrant").points
        if official.empty:
            continue  # this archive has no official table of the season
        ours = r[r.season == season].groupby("driver_id").points.sum()
        gap = (official - ours.reindex(official.index).fillna(0))
        sprints = int(((sessions.year == season) & (sessions.session_name == "Sprint") & ~sessions.is_cancelled.fillna(False).astype(bool)).sum())
        out[str(season)] = dict(official=float(official.sum()), grand_prix=float(ours.sum()), gap=float(gap.sum()), sprints=sprints,
                                expected_gap=float(sprints * SPRINT.sum()), smallest_driver_gap=float(gap.min()))
    return out


@lru_cache(maxsize=1)
def driver_table():
    """Pace against team-mate and a joint driver + car model on clean green laps."""
    from .strategy import knowledge
    laps = knowledge()["laps"]
    laps = laps[laps.clean]
    res = load("results")
    key = ["season", "round", "driver_number"]
    laps = laps.merge(res[[*key, "code", "driver", "constructor"]], on=key)
    ref = laps.groupby(["session_key", "lap_number"]).lap_duration.transform("median")
    laps = laps.assign(rel=100 * (laps.lap_duration / ref - 1))
    race = laps.groupby(["season", "round", "code", "driver", "constructor"]).agg(rel=("rel", "median"), spread=("rel", lambda v: 1.48 * np.median(np.abs(v - np.median(v)))), n=("rel", "size")).reset_index()
    race = race[race.n >= 15]
    D, C = pd.get_dummies(race.code), pd.get_dummies(race.constructor + race.season.astype(str))
    A = np.column_stack([D.to_numpy(float), C.to_numpy(float)])
    lam = np.concatenate([np.full(D.shape[1], 6.), np.full(C.shape[1], .5)])
    H = np.linalg.inv(A.T @ A + np.diag(lam))
    b = H @ A.T @ race.rel.to_numpy()
    sigma = (race.rel - A @ b).std()
    skill = pd.Series(b[:D.shape[1]] - b[:D.shape[1]].mean(), index=D.columns)
    se = pd.Series(np.sqrt(np.diag(H))[:D.shape[1]] * sigma, index=D.columns)
    rows = []
    for (season, code), d in race.groupby(["season", "code"]):
        r = res[(res.season == season) & (res.code == code)]
        mates = res[(res.season == season)].merge(r[["round", "constructor"]], on=["round", "constructor"])
        mates = mates[mates.code != code].merge(r, on="round", suffixes=("_m", ""))
        mate_pace = race[(race.season == season)].merge(d[["round", "constructor", "rel"]], on=["round", "constructor"], suffixes=("_m", ""))
        mate_pace = mate_pace[mate_pace.code != code]
        fin = r[r.classified & (r.grid > 0)]
        rows.append(dict(season=int(season), code=code, driver=d.driver.iloc[0], team=r.constructor.iloc[-1], races=len(r), points=float(r.points.sum()), wins=int((r.position == 1).sum()),
                         podiums=int((r.position <= 3).sum()), pace_pct=float(d.rel.median()), spread_pct=float(d.spread.median()),
                         teammate_gap_pct=float((mate_pace.rel - mate_pace.rel_m).median()) if len(mate_pace) else None,
                         grid_wins=int((mates.grid.replace(0, 99) < mates.grid_m.replace(0, 99)).sum()), grid_races=len(mates),
                         race_wins=int((mates.position < mates.position_m).sum()), gained=float((fin.grid - fin.position).mean()) if len(fin) else None,
                         rating_pct=float(skill[code]), rating_se=float(se[code])))
    return rows


def constructor_table():
    from .strategy import knowledge
    laps = knowledge()["laps"]
    laps = laps[laps.clean].merge(load("results")[["season", "round", "driver_number", "constructor"]], on=["season", "round", "driver_number"])
    ref = laps.groupby(["session_key", "lap_number"]).lap_duration.transform("median")
    t = laps.assign(rel=100 * (laps.lap_duration / ref - 1)).groupby(["season", "round", "constructor"]).rel.median().reset_index()
    return [dict(season=int(r.season), round=int(r["round"]), team=r.constructor, pace_pct=float(r.rel)) for _, r in t.iterrows()]


def study():
    out = dict(prerace=prerace_study(), championship=championship_study(), reconcile=reconcile())
    (REPORTS / "season_model.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    s = study()
    print(json.dumps(dict(prerace=s["prerace"], reconcile=s["reconcile"], championship={k: {a: b for a, b in v.items() if a != "rounds"} for k, v in s["championship"].items()}), indent=1))
