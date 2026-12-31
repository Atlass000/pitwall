"""Forecast of a race that has not happened, from what was public at a given moment. Plan: docs/PROTOCOL_V72.md, interface: docs/CONTRACT_V72.md

python -m pitwall.nextrace study dev            choices on 2004-2013, nothing is written
python -m pitwall.nextrace study amend          choice of the amendment on 2004-2013, nothing is written
python -m pitwall.nextrace study                the reporting run with frozen choices, writes reports/nextrace_v72.json
python -m pitwall.nextrace show [2027 1]        the forecast of the next race, or of one race
python -m pitwall.nextrace lock [2027 1]        write the forecast of this moment into the chain. Refused after the start
python -m pitwall.nextrace score [2027 1]       check the chain, and score the locks once the result is in the history
"""
import contextlib
import hashlib
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import history
from .config import LOCAL, REPORTS, InputError, inside
from .forecast import DEV, SEEN, TEST, WINDOW, Order, favourite
from .history import best_gap, table
from .predict import fill_to, paired, softmax

FOLDER = LOCAL / "next"
REPORT = REPORTS / "nextrace_v72.json"
STAGES = ("before_weekend", "after_practice", "after_qualifying", "on_the_grid")
FIRST = 1994
FLOOR = 1e-4  # the floor for a win chance in every log loss of the project
DRAWS, SEED = 20000, 72
EARLY = 3  # rounds in which the factor for the start of a season applies
TIMED = ("fp1", "sprint_qualifying", "fp2", "fp3")  # sessions that can come before qualifying, in this order

FORM = ["form", "team_form", "pace_form", "team_pace", "circuit_form", "points_share", "dnf_team"]
MATE = ["mate_score", "mate_pace"]
GRID = ["log_grid", "front_row", "sticky_grid"]
EXIT = ["dnf_driver", "dnf_team", "form", "team_form", "circuit_rate", "recent_rate"]

# Frozen after the development seasons and before the reporting run. mate: driver against team mate, early: factor for rounds 1 to 3, depth: places the race model learns from,
# tens: a second race model that learns from ten places gives the chance of points,
# retire: cars retire inside the drawn races, and the order is learned from cars that did not. This is the amendment in the plan, chosen on 2004-2013 after the first reporting run.
CHOICE: dict[str, dict[str, Any]] = dict(before_weekend=dict(mate=False, early=True, depth=3, tens=True, retire="finishers"), after_practice=dict(mate=False, early=False, depth=3, tens=True, retire="finishers"),
                                         after_qualifying=dict(mate=True, early=False, depth=3, tens=True, retire="finishers"), on_the_grid=dict(mate=True, early=False, depth=3, tens=True, retire="finishers"))
BASE = dict(before_weekend="Championship order", after_practice="Practice order", after_qualifying="Qualifying order", on_the_grid="Grid order")
RETIRE = "Logistic"
PERIODS = ("2014-2022", "2023-2026")


# ---------------------------------------------------------------- what is known before a race
class Form:
    """What earlier races say. `update` adds a finished race, `rows` describes an entry list before the next one."""

    def __init__(self) -> None:
        self.h: dict[str, dict[Any, list[float]]] = {k: defaultdict(list) for k in ("driver", "team", "pace", "team_pace", "exit", "team_exit", "circuit", "stick", "ratio", "mate_score", "mate_pace")}
        self.points: dict[str, float] = {}
        self.year: int | None = None
        self.field: list[float] = []

    def recent(self, kind: str, key: Any, size: int, default: float) -> float:
        v = self.h[kind].get(key)
        return sum(v[-size:]) / len(v[-size:]) if v else default

    def rows(self, drivers, teams, circuit, year) -> pd.DataFrame:
        s = self.h["stick"].get(circuit, [])[-6:]
        stick = (sum(s) + 3 * .55) / (len(s) + 3)
        points = self.points if year == self.year else {}
        top = max(points.values(), default=0) or 1
        rate = float(np.mean(self.field[-20:])) if self.field else .3
        ratio = [*self.h["ratio"].get(circuit, [])[-6:], 1., 1., 1.]
        out = []
        for d, t in zip(drivers, teams):
            team, pace = self.recent("team", t, 12, .4), self.recent("team_pace", t, 8, 2.5)
            form = self.recent("driver", d, 6, team)
            against = [sum(self.h[k].get(d, [])[-12:]) / (len(self.h[k].get(d, [])[-12:]) + 4) for k in MATE]  # four races of "equal to the team mate" are added
            out.append((form, team, self.recent("pace", d, 5, pace), pace, self.recent("circuit", (d, circuit), 4, form), points.get(d, 0.) / top, self.recent("exit", d, 15, .25), self.recent("team_exit", t, 24, .25),
                        *against, stick, float(np.mean(ratio)), rate, float(d not in self.h["driver"])))
        return pd.DataFrame(out, columns=["form", "team_form", "pace_form", "team_pace", "circuit_form", "points_share", "dnf_driver", "dnf_team", *MATE, "stickiness", "circuit_rate", "recent_rate", "new_driver"])

    def update(self, g: pd.DataFrame) -> None:
        """`g` holds the cars that started, in finishing order."""
        year, circuit = int(g.year.iloc[0]), g.circuit_id.iloc[0]
        if year != self.year:
            self.year, self.points = year, {}
        rate = float(g.dnf.mean())
        self.h["ratio"][circuit].append(rate / (float(np.mean(self.field[-20:])) if self.field else .3))
        self.field.append(rate)
        cars = list(zip(*(g[c].tolist() for c in ("driver_id", "constructor_id", "score", "q_gap", "dnf", "mechanical", "points"))))
        teams: dict[Any, list[tuple[float, float]]] = defaultdict(list)
        for _, team, score, gap, *_ in cars:
            teams[team].append((score, gap))
        for driver, team, score, gap, dnf, mechanical, points in cars:
            for kind, key, v in (("driver", driver, score), ("team", team, score), ("pace", driver, gap), ("team_pace", team, gap), ("exit", driver, dnf), ("team_exit", team, mechanical), ("circuit", (driver, circuit), score)):
                self.h[kind][key].append(v)
            n = len(teams[team])
            if n > 1:
                self.h["mate_score"][driver].append(score - (sum(x[0] for x in teams[team]) - score) / (n - 1))
                self.h["mate_pace"][driver].append(gap - (sum(x[1] for x in teams[team]) - gap) / (n - 1))
            self.points[driver] = self.points.get(driver, 0.) + (points if points == points else 0.)
        self.h["stick"][circuit].append(float(g.grid.corr(g.finish, "spearman")))


def fill_practice(gap: pd.Series, race: pd.Series, team: pd.Series) -> pd.Series:
    """A car without a lap gets the gap of its team mate, else the upper quartile of the field. Without any lap the column says nothing."""
    return gap.fillna(gap.groupby([race, team]).transform("mean")).fillna(race.map(gap.groupby(race).quantile(.75))).fillna(1.5).clip(0, 7)


def sprints(races: pd.DataFrame) -> pd.Series:
    """The history has no date of the sprint before 2024, so the results of sprints decide."""
    return races.sprint_race_date.notna() | races.id.isin(table("sprint").race_id)


def practice(races: pd.DataFrame) -> pd.DataFrame:
    """Gap of the best lap after one, two and all timed sessions before qualifying, and how many there were."""
    sprint = sprints(races)
    allowed = dict(fp1=races.id, sprint_qualifying=races.id[sprint & (races.year >= 2024)], fp2=races.id[~sprint], fp3=races.id[~sprint])
    laps = []
    for n, name in enumerate(TIMED):
        t = table(name)
        t = t[t.race_id.isin(allowed[name])]
        columns = [c for c in ("time_millis", "q1_millis", "q2_millis", "q3_millis") if c in t]
        laps.append(pd.DataFrame(dict(race_id=t.race_id, driver_id=t.driver_id, session=n, best=t[columns].min(axis=1).astype(float))))
    f = pd.concat(laps).dropna(subset=["best"])
    order = f.groupby("race_id").session.rank("dense").astype(int)
    order = order.where(f.session != 1, 3)  # a lap in sprint qualifying says as much as full practice
    count = order.groupby(f.race_id).max().clip(upper=3).rename("sessions_timed")
    out = pd.DataFrame({f"fp_{k}": best_gap(f[order <= k], ["best"]) for k in (1, 2, 3)})
    return out.join(count, on="race_id")


def ranked(place: pd.Series, race: pd.Series, driver: pd.Series) -> pd.Series:
    """Places from 1 on in each race. Cars with the same value, such as those without a time, are ordered by name, because the rows are in finishing order."""
    order = pd.DataFrame(dict(place=place, race=race, driver=driver.astype(str))).sort_values(["race", "place", "driver"])
    return (order.groupby("race").cumcount() + 1.).reindex(place.index)


def entered(first=FIRST) -> pd.DataFrame:
    """Everybody who started or was entered and did not start, with what each stage knew. Only the form is missing here."""
    races = table("races").sort_values(["year", "round"])
    r = table("results")
    r = r[(r.year >= first - 6) & (r.started | (r.position_text == "DNS"))].merge(races[["id", "circuit_id"]].rename(columns={"id": "race_id"}), on="race_id").drop_duplicates(["race_id", "driver_id"])
    r = r.sort_values(["race_id", "started", "position_display_order"], ascending=[True, False, True]).reset_index(drop=True)
    by = r.groupby("race_id")
    n, on_grid = by.driver_id.transform("size"), by.started.transform("sum")
    r["finish"] = by.cumcount() + 1
    r["grid"] = r.grid_position_number.fillna(on_grid.where(r.started, n)).clip(upper=n).astype(float)
    r["score"] = 1 - (r.finish - 1) / (on_grid - 1)
    key = pd.MultiIndex.from_frame(r[["race_id", "driver_id"]])
    q = table("qualifying")
    r["q_gap"] = best_gap(q, [c for c in ("time_millis", "q1_millis", "q2_millis", "q3_millis") if c in q]).reindex(key).to_numpy()
    r["q_gap"] = r.q_gap.fillna(r.groupby("race_id").q_gap.transform("max").fillna(3)).clip(0, 7)
    place = q.drop_duplicates(["race_id", "driver_id"]).set_index(["race_id", "driver_id"]).position_display_order.reindex(key).to_numpy(float)
    r["qpos"] = ranked(pd.Series(np.where(np.isnan(place), 999, place)), r.race_id, r.driver_id)  # never filled from the grid, which is not known then
    p = practice(races).reindex(key).reset_index(drop=True)
    r["sessions_timed"] = p.sessions_timed.groupby(r.race_id).transform("max").fillna(0).astype(int)
    for k in (1, 2, 3):
        r[f"fp_{k}"] = fill_practice(p[f"fp_{k}"], r.race_id, r.constructor_id)
    r["practice_order"] = pd.Series(p.fp_3.fillna(99).to_numpy()).groupby(r.race_id).rank("min")
    r["dnf"] = r.kind.isin(["accident", "mechanical"]).fillna(False).astype(float)
    r["mechanical"] = r.kind.eq("mechanical").fillna(False).astype(float)
    r["sprint_made_grid"] = r.race_id.isin(races.id[sprints(races) & races.year.isin([2021, 2022])])
    return orders(r)


def orders(r: pd.DataFrame) -> pd.DataFrame:
    """Rank of each car in the race before and in the championship before this race. Whoever has none comes last."""
    after = table("round_standings")
    after = {k: dict(zip(g.driver_id, g.position_display_order)) for k, g in after.groupby("race_id")}
    last: dict[str, float] = {}
    championship: dict[str, float] = {}
    found: dict[str, list[float]] = dict(last_race=[], championship=[])
    for race_id, g in r.groupby("race_id", sort=True):  # `r` is sorted the same way
        drivers = g.driver_id.tolist()
        for name, before in (("last_race", last), ("championship", championship)):
            order = {d: i + 1. for i, d in enumerate(sorted((d for d in drivers if d in before), key=lambda d: before[d]))}
            found[name] += [order.get(d, float(len(g))) for d in drivers]
        last = {d: f for d, f, s in zip(drivers, g.finish, g.started) if s}
        championship = after.get(race_id, championship)
    return r.assign(**found)


def grid_columns(grid, stickiness, qpos=None):
    """The part of the inputs that depends on the grid, for one grid or for many drawn ones."""
    lg = np.log(grid)
    out = dict(log_grid=lg, front_row=(grid <= 2) * 1., sticky_grid=lg * (stickiness - .55) * 5)
    return out if qpos is None else out | dict(penalty=np.clip(grid - qpos, 0, 20))


def walk(until: int | None = None) -> tuple[pd.DataFrame, Form]:
    """All races up to a race id, each described by the races before it, and the form after the last one."""
    r = entered()
    if until is not None:
        r = r[r.race_id <= until]
    form, parts = Form(), []
    for _, g in r.groupby("race_id", sort=True):  # race ids are chronological
        year = int(g.year.iloc[0])
        if year >= FIRST:
            parts.append(form.rows(g.driver_id, g.constructor_id, g.circuit_id.iloc[0], year).set_index(g.index))
        form.update(g[g.started])
    r = r.join(pd.concat(parts), how="inner")
    r = r.assign(**grid_columns(r.grid, r.stickiness, r.qpos))
    return r.reset_index(drop=True), form


@lru_cache(maxsize=2)
def _known(until: int | None) -> tuple[pd.DataFrame, Form]:
    return walk(until)


def known(until: int | None = None) -> tuple[pd.DataFrame, Form]:
    return _known(until)


# ---------------------------------------------------------------- the models
class Slip:
    """From qualifying to the grid: how often a car drops, and how far. Places gained come from others who drop."""

    def fit(self, d: pd.DataFrame) -> "Slip":
        d = d[d.started & ~d.sprint_made_grid]
        lost = (d.grid - d.qpos)[d.grid > d.qpos]
        pit = d.grid_position_number.isna()
        self.last, self.drop = float(pit.mean()), float(((d.grid > d.qpos) & ~pit).mean())
        self.sizes = np.sort(lost[~pit].to_numpy(float)) if (~pit[lost.index]).any() else np.array([5.])
        return self

    def draw(self, qpos: np.ndarray, u: np.ndarray, fixed: np.ndarray) -> np.ndarray:
        """Sorting keys. `u` are uniform numbers per draw and car. A car in `fixed` has a known penalty and gets no second one."""
        v = np.where(fixed, 1., u)
        inside = np.clip((v - self.last) / max(self.drop, 1e-9), 0, 1 - 1e-9)
        size = self.sizes[(inside * len(self.sizes)).astype(int)]
        return qpos + np.where(v < self.last, 1000, np.where(v < self.last + self.drop, size + .5, 0))


def early_factor(m: Order, races: list[pd.DataFrame]) -> float:
    """One factor for all scores in the first rounds of a season, where last year's form says less."""
    scores = [((d[m.cols].to_numpy(float) - m.mean) / m.std @ m.w) for d in races if d["round"].iloc[0] <= EARLY]
    if len(scores) < 6:
        return 1.
    grid = np.arange(.3, 1.51, .05)
    loss = [sum(-np.log(softmax(c * s[k:])[0]) / (k + 1) for s in scores for k in range(min(m.depth, len(s) - 1))) for c in grid]
    return round(float(grid[int(np.argmin(loss))]), 2)


class Stage:
    """The two models of one stage: how the grid may look, and what the race makes of a grid."""

    def __init__(self, qualifying: bool, grid: bool, sessions: int, mate: bool, early: bool, depth: int, tens: bool = False, retire: str = "first"):
        self.qualifying, self.grid, self.sessions, self.early, self.depth, self.tens, self.retire = qualifying, grid, sessions, early, depth, tens, retire
        self.known = FORM + (MATE if mate else []) + ([f"fp_{sessions}"] if sessions else []) + (["q_gap"] if qualifying else [])

    def fit(self, past: pd.DataFrame) -> "Stage":
        races = [g for _, g in past.groupby("race_id")]
        ends = [g[g.started & (g.dnf == 0)] for g in races] if self.retire == "finishers" else races  # retirement is then only in the draws and not a second time in the order
        columns = GRID + (["penalty"] if self.qualifying else []) + self.known
        self.race = Order(columns, 2., self.depth).fit(ends)
        self.ten = Order(columns, 2., 10).fit(ends) if self.tens else None
        self.exit = Exit().fit(past)
        self.slip = Slip().fit(past)
        self.start = Order(self.known, 2., 10).fit([g.sort_values(["grid", "qpos"]) for g in races]) if not (self.qualifying or self.grid) else None
        self.factors = (early_factor(self.race, ends), early_factor(self.start, [g.sort_values(["grid", "qpos"]) for g in races]) if self.start else 1.) if self.early else (1., 1.)
        return self

    def weights(self) -> dict[str, Any]:
        pack = lambda m: {c: [float(v) for v in x] for c, x in zip(m.cols, zip(m.w, m.mean, m.std))}
        return dict(race=pack(self.race), points=pack(self.ten) if self.ten else None, grid=pack(self.start) if self.start else None, factors=self.factors, drop=[self.slip.last, self.slip.drop, self.slip.sizes.tolist()], retire=self.exit.weights(), draws=self.retire)

    def grids(self, d: pd.DataFrame, noise: "Noise", moves: dict[str, float | None]) -> np.ndarray:
        """Drawn grids, one row per draw. `moves` holds known penalties: places, or None for the pit lane."""
        ids = d.driver_id.tolist()
        lane = np.array([i in moves and moves[i] is None for i in ids])
        drop = np.array([moves.get(i) or 0. for i in ids])
        if self.grid:
            key = np.where(lane, 1000, d.grid.to_numpy(float))[None] + np.arange(len(d)) * 1e-6
            return np.argsort(np.argsort(key, 1), 1) + 1. if lane.any() else d.grid.to_numpy(float)[None]
        if self.start is None:
            key = self.slip.draw(d.qpos.to_numpy(float), noise.u, lane | (drop > 0))
        else:
            s = ((d[self.start.cols].to_numpy(float) - self.start.mean) / self.start.std @ self.start.w) * (self.factors[1] if d["round"].iloc[0] <= EARLY else 1)
            key = np.argsort(np.argsort(-(s + noise.grid), 1), 1) + 1.
        key = key + np.where(drop > 0, drop + .5, 0) + np.where(lane, 2000, 0)
        return np.argsort(np.argsort(key + d.qpos.to_numpy(float) * 1e-3 + np.arange(len(d)) * 1e-6, 1), 1) + 1.

    def predict(self, d: pd.DataFrame, noise: "Noise", moves: dict[str, float | None] | None = None) -> dict[str, np.ndarray]:
        grid = self.grids(d, noise, moves or {})
        moving = grid_columns(grid, float(d.stickiness.iloc[0]), d.qpos.to_numpy(float) if self.qualifying else None)
        factor = self.factors[0] if d["round"].iloc[0] <= EARLY else 1

        def score(m: Order) -> np.ndarray:
            return factor * sum(w * ((moving[c] if c in moving else d[c].to_numpy(float)) - mean) / std for c, w, mean, std in zip(m.cols, m.w, m.mean, m.std)) + np.zeros(grid.shape)
        retire = self.exit.predict(d)
        gone = None if self.retire == "first" else retired(noise.exit, retire)
        out = chances(score(self.race), noise.race, gone)
        if self.ten:
            total = out["points"].sum()
            out["points"] = settle(chances(score(self.ten), noise.race, gone)["points"], out["podium"], np.ones(len(d)) if gone is None else 1 - gone.mean(0), total)
        out["retire"] = retire if gone is None else gone.mean(0)
        low, middle, high = np.percentile(grid, [5, 50, 95], axis=0, method="nearest")
        return out | dict(low=low, middle=middle, high=high)


class Noise:
    """Random numbers per driver, so that a forecast with and without news, or with another order of the entry list, uses the same luck."""

    def __init__(self, drivers, draws: int = DRAWS):
        n = len(drivers)
        self.u, self.grid, self.race, self.exit = (np.empty((draws, n)) for _ in range(4))
        for i, d in enumerate(drivers):
            rng = np.random.default_rng([SEED, int(hashlib.sha256(str(d).encode()).hexdigest()[:12], 16)])
            self.u[:, i], self.grid[:, i], self.race[:, i], self.exit[:, i] = rng.random(draws), rng.gumbel(size=draws), rng.gumbel(size=draws), rng.random(draws)


def retired(u: np.ndarray, chance: np.ndarray) -> np.ndarray:
    """Which cars retire in each drawn race. Ten always finish, or three in a race of ten cars or fewer: the cars closest to staying in stay in."""
    n = len(chance)
    most = n - (10 if n > 10 else min(3, n))
    ratio = u / chance
    return (ratio < 1) & (np.argsort(np.argsort(ratio, 1), 1) < most)


def settle(p: np.ndarray, low: np.ndarray, high: np.ndarray, total: float) -> np.ndarray:
    """Scale chances to a fixed sum, each between its own limits."""
    a, b = 0., 1e6
    for _ in range(80):
        m = (a + b) / 2 if b < 4 else (a * b) ** .5 if a else b / 1000
        a, b = (m, b) if np.clip(p * m, low, high).sum() < total else (a, m)
    return np.clip(p * b, low, high)


def chances(score: np.ndarray, noise: np.ndarray, gone: np.ndarray | None = None) -> dict[str, np.ndarray]:
    """Win exactly for every drawn grid, the other places from drawn races. The sums are 1, 3 and 10, and win <= podium <= points <= 1 - retire.

    `gone` marks the cars that retire in a draw. They cannot win and take no place."""
    if gone is not None:
        score = np.where(gone, -1e9, score)
    rank = np.argsort(np.argsort(-(score + noise), 1), 1)
    n = rank.shape[1]
    there = np.ones(rank.shape, bool) if gone is None else ~gone
    win = np.broadcast_to(softmax(score), rank.shape).mean(0)
    podium = win + ((rank > 0) & (rank < 3) & there).mean(0)
    points = podium + ((rank > 2) & (rank < 10) & there).mean(0)
    high = there.mean(0)
    podium = settle(podium, win, high, min(3, n))
    return dict(win=win, podium=podium, points=settle(points, podium, high, 10. if n > 10 else high.sum()))


class RankTable:
    """Baseline: what cars with this rank did in the training seasons. With the grid it is the `Grid` baseline of V6."""

    def __init__(self, column: str):
        self.column = column

    def fit(self, past: pd.DataFrame) -> "RankTable":
        g = past[self.column].to_numpy(int)
        self.t = {}
        for name, k, start in (("win", 1, .02), ("podium", 3, .06), ("points", 10, .2)):
            hits, n = np.full(40, start), np.ones(40)
            np.add.at(n, g, 1)
            np.add.at(hits, g[past.finish.to_numpy() <= k], 1)
            self.t[name] = hits / n
        return self

    def predict(self, d: pd.DataFrame) -> dict[str, np.ndarray]:
        g = d[self.column].to_numpy(int)
        everyone = np.ones((1, len(g)), bool)
        w = self.t["win"][g]
        return dict(win=w / w.sum(), **{n: fill_to(self.t[n][g][None], everyone, min(k, len(g)))[0] for n, k in (("podium", 3), ("points", 10))})


class Direct:
    """Comparison without drawn grids. After qualifying it takes the qualifying order as the grid."""

    def __init__(self, stage: str, sessions: int):
        self.qualifying = stage == "after_qualifying"
        self.cols = (GRID if self.qualifying else []) + FORM + ([f"fp_{sessions}"] if sessions else []) + (["q_gap"] if self.qualifying else [])

    def seen(self, d: pd.DataFrame) -> pd.DataFrame:
        return d.assign(**grid_columns(d.qpos, d.stickiness)) if self.qualifying else d

    def fit(self, past: pd.DataFrame) -> "Direct":
        self.m = Order(self.cols, 2., 3).fit([self.seen(g) for _, g in past.groupby("race_id")])
        return self

    def predict(self, d: pd.DataFrame, noise: Noise) -> dict[str, np.ndarray]:
        return chances(((self.seen(d)[self.cols].to_numpy(float) - self.m.mean) / self.m.std @ self.m.w)[None], noise.race)


class Exit:
    """Chance to retire, from earlier races only."""

    def __init__(self, kind: str = RETIRE):
        self.kind = kind

    def fit(self, past: pd.DataFrame) -> "Exit":
        from sklearn.linear_model import LogisticRegression
        past = past[past.started]
        X = past[EXIT].to_numpy(float)
        self.mean, self.std = X.mean(0), X.std(0) + 1e-9
        m = LogisticRegression(C=.1).fit((X - self.mean) / self.std, past.dnf)
        self.w, self.b = m.coef_[0], float(m.intercept_[0])
        return self

    def weights(self) -> dict[str, Any]:
        return dict(columns=EXIT, weights=[float(v) for v in self.w], mean=[float(v) for v in self.mean], std=[float(v) for v in self.std], base=self.b)

    def predict(self, d: pd.DataFrame) -> np.ndarray:
        if self.kind == "Field rate":
            return np.clip(d.recent_rate.to_numpy(float), .005, .95)
        return np.clip(1 / (1 + np.exp(-((d[EXIT].to_numpy(float) - self.mean) / self.std @ self.w + self.b))), .005, .95)


def window(data: pd.DataFrame, year: int) -> pd.DataFrame:
    return data[(data.year < year) & (data.year >= max(year - WINDOW, 1996))]


@lru_cache(maxsize=32)
def fitted(season: int, until: int | None, qualifying: bool, grid: bool, sessions: int) -> Stage:
    """The models of one season, fitted on the eight before it. This takes well under a second, so nothing has to be stored."""
    past = window(known(until)[0], season)
    if past.race_id.nunique() < 30:
        raise InputError("The history has too few races before this season for a forecast.")
    stage = "on_the_grid" if grid else "after_qualifying" if qualifying else "after_practice" if sessions else "before_weekend"
    return Stage(qualifying, grid, sessions, **CHOICE[stage]).fit(past[past.started] if grid else past)


# ---------------------------------------------------------------- study
BASELINES = {"before_weekend": {"Championship order": "championship", "Last race order": "last_race"}, "after_practice": {"Practice order": "practice_order", "Championship order": "championship", "Last race order": "last_race"},
             "after_qualifying": {"Qualifying order": "qpos"}, "on_the_grid": {"Grid order": "grid"}}


def candidates(stage: str) -> dict[str, dict[str, Any]]:
    early = (False, True) if stage in STAGES[:2] else (False,)
    return {f"{'form + mate' if m else 'form'}, {'early' if e else 'plain'}, depth {k}": dict(mate=m, early=e, depth=k) for m in (False, True) for e in early for k in (3, 10)}


def measure(p: dict[str, np.ndarray], d: pd.DataFrame) -> dict[str, float]:
    f = d.finish.to_numpy()  # the winner is always the first row
    out = dict(nll=float(-np.log(max(p["win"][0], FLOOR))), top1=favourite(p["win"]), podium=float(((p["podium"] - (f <= 3)) ** 2).mean()), points=float(((p["points"] - (f <= 10)) ** 2).mean()), p_winner=float(p["win"][0]))
    if "low" in p:
        g = d.grid.to_numpy()
        out |= dict(grid_inside=float(((g >= p["low"]) & (g <= p["high"])).mean()), grid_width=float((p["high"] - p["low"]).mean()))
    return out


def run(data: pd.DataFrame, years, every: bool | dict[str, dict[str, Any]], draws: int = 4000, keep: list | None = None) -> pd.DataFrame:
    """One row per race, stage and model. `every` scores all candidates, otherwise only the frozen ones."""
    rows = []
    for year in years:
        past = window(data, year)
        races = [g for _, g in data[data.year == year].groupby("race_id")]
        noise = {int(d.race_id.iloc[0]): Noise(d.driver_id, draws) for d in races}
        for stage in STAGES:
            grid, qualifying = stage == "on_the_grid", stage in STAGES[2:]
            learn = past[past.started] if grid else past
            tables = {n: RankTable(c).fit(learn) for n, c in BASELINES[stage].items()}
            fits: dict[Any, Any] = {}
            for d in races:
                k = int(d.sessions_timed.iloc[0]) if stage != "before_weekend" else 0
                n = noise[int(d.race_id.iloc[0])]
                if grid:
                    n = Noise(d[d.started].driver_id, draws) if not d.started.all() else n
                    d = d[d.started]
                preds = {name: t.predict(d) for name, t in tables.items()}
                for name, c in (every.get(stage, {}) if isinstance(every, dict) else candidates(stage) if every else {"Model": CHOICE[stage]}).items():
                    if (name, k) not in fits:
                        fits[name, k] = Stage(qualifying, grid, k, **c).fit(learn)
                    preds[name] = fits[name, k].predict(d, n)
                if not grid:
                    if ("Direct", k) not in fits:
                        fits["Direct", k] = Direct(stage, k).fit(learn)
                    preds["Direct"] = fits["Direct", k].predict(d, n)
                about = dict(stage=stage, year=year, round=int(d["round"].iloc[0]), race_id=int(d.race_id.iloc[0]), sessions=k)
                rows += [about | dict(model=name) | measure(p, d) for name, p in preds.items()]
                if keep is not None:
                    keep.append(pd.DataFrame({**about, "driver_id": d.driver_id.to_numpy(str), "finish": d.finish.to_numpy(), **{x: preds["Model"][x] for x in ("win", "podium", "points")}}))
    return pd.DataFrame(rows)


def summary(rows: pd.DataFrame, base: str) -> dict[str, Any]:
    """Means of each model at one stage, and the difference to the baseline with its interval."""
    wide = {m: g.set_index("race_id") for m, g in rows.groupby("model")}
    out: dict[str, dict[str, Any]] = {}
    for m, g in wide.items():
        b = wide[base].loc[g.index]
        out[m] = {k: float(g[k].mean()) for k in ("nll", "podium", "points", "top1", "grid_inside", "grid_width") if g[k].notna().any()} | dict(races=len(g))
        if m != base:
            out[m]["vs_baseline"] = {k: paired(g[k], b[k]) for k in ("nll", "podium", "points", "top1")}
    return dict(sorted(out.items(), key=lambda kv: kv[1]["nll"]))


BINS = np.array([0, .02, .05, .1, .2, .35, .5, .7, 1.0001])


def calibration(k: pd.DataFrame) -> dict[str, Any]:
    out = {}
    for name, n in (("win", 1), ("podium", 3), ("points", 10)):
        p, y = k[name].to_numpy(), (k.finish <= n).to_numpy(float)
        b = np.digitize(p, BINS) - 1
        bins = [dict(low=float(BINS[i]), high=float(min(BINS[i + 1], 1)), cars=int((b == i).sum()), predicted=round(float(p[b == i].mean()), 4), happened=round(float(y[b == i].mean()), 4)) for i in range(len(BINS) - 1) if (b == i).any()]
        out[name] = dict(bins=bins, error=round(sum(x["cars"] * abs(x["predicted"] - x["happened"]) for x in bins) / len(p), 4))
    return out


def exits(data: pd.DataFrame, years) -> dict[str, Any]:
    loss: dict[str, list] = {"Field rate": [], "Logistic": []}
    for y in years:
        now = data[(data.year == y) & data.started]
        for kind, v in loss.items():
            p = Exit(kind).fit(window(data, y)).predict(now)
            ll = -(now.dnf * np.log(p) + (1 - now.dnf) * np.log(1 - p))
            v += ll.groupby(now.race_id).mean().tolist()
    return {k: dict(nll=float(np.mean(v)), **({} if k == "Field rate" else dict(vs_baseline=paired(v, loss["Field rate"])))) for k, v in loss.items()}


def pick(rows: pd.DataFrame) -> str:
    """Rule 1 of the plan: within 0.005 of the best log loss, the lowest Brier score for the top ten."""
    m = rows.groupby("model")[["nll", "points"]].mean()
    return str(m[m.nll <= m.nll.min() + .005].points.idxmin())


def print_block(block: dict[str, Any]) -> None:
    for m, r in block.items():
        v = r.get("vs_baseline", {}).get("nll")
        print(f"  {m:32}{r['nll']:.4f} podium={r['podium']:.4f} points={r['points']:.4f} top1={r['top1']:.3f}" + (f" inside={r['grid_inside']:.3f} width={r['grid_width']:.1f}" if "grid_inside" in r else "")
              + (f"  {v['mean']:+.4f} [{v['low']:+.4f}, {v['high']:+.4f}] {v['races_better']}/{v['races']}" if v else ""))


def amend_dev() -> dict[str, Any]:
    """The amendment in the plan: retirement inside the draws, chosen on 2004 to 2013 for all stages at once."""
    names = ("first", "whole", "finishers")
    rows = run(known()[0], DEV, {s: {n: CHOICE[s] | dict(retire=n) for n in names} for s in STAGES})
    rows = rows[rows.model.isin(names)]
    mean = rows[rows.model != "first"].groupby(["stage", "model"])[["nll", "points"]].mean().groupby("model").mean()
    near = mean[mean.nll <= mean.nll.min() + .005]
    out: dict[str, Any] = dict(chosen=str(near.points.idxmin()), mean=mean.to_dict("index"), stages={s: summary(rows[rows.stage == s], "first") for s in STAGES})
    for s in STAGES:
        print("== amendment,", s)
        print_block(out["stages"][s])
    print("== chosen:", out["chosen"], json.dumps(out["mean"]))
    return out


def study_dev() -> dict[str, Any]:
    data = known()[0]
    rows = run(data, DEV, True)
    out: dict[str, Any] = {}
    for stage in STAGES:
        r = rows[rows.stage == stage]
        base = str(r[r.model.isin(BASELINES[stage])].groupby("model").nll.mean().idxmin())
        chosen = pick(r[r.model.isin(candidates(stage))])
        out[stage] = dict(baseline=base, chosen=chosen, models=summary(r, base))
        print("==", stage, "| baseline:", base, "| chosen:", chosen)
        print_block(out[stage]["models"])
    step = {s: {"one": candidates(s)[out[s]["chosen"]], "tens": candidates(s)[out[s]["chosen"]] | dict(tens=True)} for s in STAGES}
    rows = run(data, DEV, step)
    for stage in STAGES:
        r = rows[(rows.stage == stage) & rows.model.isin(["one", "tens"])]
        out[stage]["tens"] = summary(r, "one")["tens"]
        print("==", stage, "a second model for points:", json.dumps({k: out[stage]["tens"]["vs_baseline"][k] for k in ("nll", "podium", "points")}))
    out["retirement"] = exits(data, DEV)
    print("== retirement", json.dumps(out["retirement"]))
    return out


# ---------------------------------------------------------------- one future race
KINDS = dict(power_unit="a new engine part has no defined effect unless a penalty follows", upgrade="nobody can say from a headline how much a new part gains", other="this kind of news has no defined effect")


def moment(text: Any) -> datetime | None:
    """A time in UTC, or None if it is missing or cannot be read."""
    if not isinstance(text, str):
        return None
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        return None
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def digest(thing: Any) -> str:
    return hashlib.sha256(json.dumps(thing, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def listed(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def rows_of(value: Any) -> list[dict[str, Any]]:
    """Rows of a result that name a driver. Everything else in there is dropped."""
    return [x for x in listed(value) if isinstance(x.get("driver_id"), str)]


def results_of(state: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    r = state.get("results")
    return {n: rows for n, v in r.items() if (rows := rows_of(v))} if isinstance(r, dict) else {}


def sessions_of(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [x for x in listed(state.get("sessions")) if isinstance(x.get("name"), str)]


def checked(state: Any) -> dict[str, Any]:
    """The state comes from other programs, so its shape is checked before anything is counted on."""
    if not isinstance(state, dict) or not all(isinstance(state.get(k), int) for k in ("season", "round")) or not isinstance(state.get("circuit_id"), str):
        raise InputError("The file of this race weekend is damaged. Read the weekend again.")
    if len(listed(state.get("entries"))) > 60 or len(listed(state.get("facts"))) > 2000:
        raise InputError("The file of this race weekend is longer than a weekend can be. Read it again.")
    return state


def race_start(state: dict[str, Any]) -> datetime | None:
    return moment(state.get("race_utc")) or next((moment(s.get("start_utc")) for s in sessions_of(state) if s["name"] == "race"), None)


@lru_cache(maxsize=1)
def results_known() -> pd.DataFrame:
    """The races with a result and when they were surely over. Before 2024 the history has no start times, so the next noon counts."""
    r = table("races")
    r = r[r.id.isin(table("results").race_id)].sort_values("id")
    day = [datetime.fromisoformat(str(d)[:10]).replace(tzinfo=timezone.utc) for d in r.date]
    over = [d + (timedelta(hours=36) if pd.isna(t) else timedelta(hours=int(str(t)[:2]) + 4, minutes=int(str(t)[3:5]))) for d, t in zip(day, r.time)]
    return pd.DataFrame(dict(id=r.id.astype(int), year=r.year.astype(int), round=r["round"].astype(int), over=pd.to_datetime(over, utc=True)))


def past_races(season: int, rd: int, cut: datetime) -> pd.DataFrame:
    r = results_known()
    r = r[((r.year < season) | ((r.year == season) & (r["round"] < rd))) & (r.over <= cut)]
    if r.empty:
        raise InputError("The history has no race before this one.")
    return r


@lru_cache(maxsize=1)
def names() -> dict[str, dict[str, str]]:
    d = table("drivers")
    return dict(driver=dict(zip(d.id.astype(str), d.name.astype(str))), code=dict(zip(d.id.astype(str), d.abbreviation.astype(str))), team=dict(zip(*(table("constructors")[c].astype(str) for c in ("id", "name")))),
                circuit=dict(zip(*(table("circuits")[c].astype(str) for c in ("id", "name")))))


def lap_of(row: dict[str, Any]) -> float:
    laps = [row.get(k) for k in ("best_ms", "q1_ms", "q2_ms", "q3_ms")]
    good = [float(v) for v in laps if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e7]
    return min(good, default=np.nan)


def finished(state: dict[str, Any], cut: datetime) -> dict[str, list[dict[str, Any]]]:
    """Results of the sessions that were over at `cut`. A session counts one hour after its start, or by the time of reading if its start is unknown."""
    read, results = moment(state.get("read_utc")), results_of(state)
    start = {s["name"]: moment(s.get("start_utc")) for s in sessions_of(state)}
    dropped = {s["name"] for s in sessions_of(state) if s.get("state") in ("cancelled", "waiting")}
    q = start.get("qualifying")

    def over(n: str) -> bool:
        at = start.get(n)
        return at + timedelta(hours=1) <= cut if at else read is not None and read <= cut

    def before(n: str) -> bool:
        """Practice after qualifying is not an input."""
        at = start.get(n)
        return n == "qualifying" or not (q and at and at > q)
    return {n: rows for n, rows in results.items() if n not in dropped and n in (*TIMED, "qualifying") and over(n) and before(n)}


def news(state: dict[str, Any], entries: list[dict[str, Any]], grid_known: bool, cut: datetime) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, float | None], list[dict[str, Any]], list[dict[str, Any]]]:
    """The entry list without and with the news, the known moves on the grid, and for each fact what it did or why it did nothing.

    The entry list of the weekend already holds a stand-in. If the fact says whom he `replaces`, the forecast without news gets that driver back."""
    before, entries, used, ignored = list(entries), list(entries), [], []
    moves: dict[str, float | None] = {}
    facts: list[dict[str, Any]] = []
    open_seats: list[dict[str, Any]] = []
    for f in listed(state.get("facts")):
        at = moment(f.get("published_utc"))
        contained = not grid_known and f.get("kind") == "grid_penalty" and str(f.get("why_not")).startswith("the official grid")  # true only where the grid is used
        why = ("no time of publication is known" if at is None else "published after the time of this forecast" if at > cut else str(f.get("why_not") or "not clear enough to use") if not (f.get("usable") or contained) else
               KINDS.get(str(f.get("kind"))) or (None if f.get("kind") in ("grid_penalty", "pit_lane_start", "substitution", "not_racing") else KINDS["other"]))
        why = why or (None if f.get("driver_id") else "it names no driver")
        if why:
            ignored.append(dict(fact_id=f.get("id"), why=why))
        else:
            facts.append(f)
    order = ["not_racing", "substitution", "pit_lane_start", "grid_penalty"]
    places = lambda f: f["places"] if isinstance(f.get("places"), int) and not isinstance(f.get("places"), bool) and f["places"] > 0 else 0
    # Of several reports about one car the official one counts, then the largest. Two reports of one penalty must not become two penalties.
    facts.sort(key=lambda f: (order.index(f["kind"]), f.get("status") != "official", -places(f), str(f.get("id"))))
    done: set[tuple[str, str]] = set()
    for f in facts:
        kind, d, effect, why = f["kind"], str(f["driver_id"]), "", ""
        here = next((e for e in entries if e["driver_id"] == d), None)
        if (kind, d) in done:
            why = "another report about the same car is already counted"
        elif kind == "substitution":
            out = str(f.get("replaces") or "")
            gone = next((e for e in entries if e["driver_id"] == out), None)
            if here and out and not gone:
                before = [dict(driver_id=out, constructor_id=e["constructor_id"]) if e["driver_id"] == d else e for e in before]
                effect = f"drives instead of {out}"
            elif here:
                effect = "races for this team, already in the entry list"
            elif gone:
                entries = [dict(driver_id=d, constructor_id=e["constructor_id"], new=True) if e is gone else e for e in entries]
                effect = f"drives instead of {out}"
            elif not f.get("constructor_id"):
                why = "it does not say for which team"
            else:
                seat = next((e for e in open_seats if e["constructor_id"] == f["constructor_id"]), None)
                if seat or sum(e["constructor_id"] == f["constructor_id"] for e in entries) < 2:
                    if seat:
                        open_seats.remove(seat)
                    entries.append(dict(driver_id=d, constructor_id=str(f["constructor_id"]), new=True))
                    effect = "added to the entry list"
                else:
                    why = "it does not say whose seat, and both cars of the team have a driver"
        elif here is None:
            why = "this driver is not in the entry list"
        elif kind == "not_racing":
            entries.remove(here)
            open_seats.append(here)
            effect = "taken off the entry list"
        elif kind == "pit_lane_start":
            moves[d], effect = None, "starts behind all others"
        elif grid_known:
            why = "the official grid already contains it"
        elif d in moves:
            why = "the car starts from the pit lane anyway"
        elif not places(f):
            why = "the number of places is not known"
        else:
            moves[d], effect = float(places(f)), f"drops {places(f)} places on the grid"
        if why:
            ignored.append(dict(fact_id=f.get("id"), why=why))
        else:
            done.add((kind, d))
            used.append(dict(fact_id=f.get("id"), driver_id=d, effect=effect))
    return before, entries, moves, used, ignored


def field(state: dict[str, Any], entries: list[dict[str, Any]], form: Form, sessions: dict[str, list[dict[str, Any]]], grid: list[dict[str, Any]] | None) -> tuple[pd.DataFrame, int]:
    """One row per car with the inputs of the models, and how much practice there was (0 to 3)."""
    d = pd.DataFrame(dict(driver_id=[e["driver_id"] for e in entries], constructor_id=[str(e.get("constructor_id")) for e in entries]))
    d = d.join(form.rows(d.driver_id, d.constructor_id, state["circuit_id"], state["season"])).assign(round=state["round"], year=state["season"])
    timed = [n for n in TIMED if n in sessions and any(lap_of(x) > 0 for x in sessions[n])]
    amount = 3 if "sprint_qualifying" in timed else min(len(timed), 3)
    best = pd.Series(np.nan, d.index)
    for name in timed:
        best = np.fmin(best, d.driver_id.map({x.get("driver_id"): lap_of(x) for x in sessions[name]}).astype(float))
    if amount:
        d[f"fp_{amount}"] = fill_practice(100 * (best / best.min() - 1), pd.Series(0, d.index), d.constructor_id)
    n = len(d)
    if "qualifying" in sessions:
        rows = sessions["qualifying"]
        lap = d.driver_id.map({x.get("driver_id"): lap_of(x) for x in rows}).astype(float)
        gap = 100 * (lap / lap.min() - 1)
        d["q_gap"] = gap.fillna(gap.max() if gap.notna().any() else 3).clip(0, 7)
        d["qpos"] = place_of(d.driver_id, rows)
    else:
        d["qpos"] = np.zeros(n)
    if grid:
        place = d.driver_id.map({x.get("driver_id"): x.get("position") for x in grid}).astype(float)
        d["grid"] = place.fillna(n).clip(1, n)
    return d, amount


def place_of(drivers: pd.Series, rows: list[dict[str, Any]]) -> pd.Series:
    place = {x.get("driver_id"): float(x["position"]) if isinstance(x.get("position"), int) else 500. + i for i, x in enumerate(rows)}
    return ranked(drivers.map(place).astype(float).fillna(999), pd.Series(0, drivers.index), drivers)


def last_entries(until: int) -> list[dict[str, Any]]:
    r = table("results")
    r = r[(r.race_id == until) & r.position_text.ne("DNQ")].drop_duplicates("driver_id")
    return [dict(driver_id=str(d), constructor_id=str(c)) for d, c in zip(r.driver_id, r.constructor_id)]


def doubts(stage: str, rd: int) -> list[str]:
    """What the report says against the model at this stage: rule 2 of the plan, the first rounds, and high chances that came true less often."""
    if not REPORT.exists():
        return ["The scores of this model are not here, so nothing shows that it is better than a simple baseline."]
    out, stages = [], json.loads(REPORT.read_text(encoding="utf8"))["stages"]
    r, first, last = stages[stage], *(p.replace("-", " to ") for p in PERIODS)
    if not stages[stage]["better_than_baseline"]:
        out.append("At this stage the model was not shown to be better than its simple baseline.")
    elif rd <= EARLY and r["2014-2022"]["subsets"]["rounds 1 to 3"]["Model"]["vs_baseline"]["nll"]["high"] >= 0:
        out.append(f"In the first {EARLY} rounds of the seasons {first} the model was not shown to be better than its simple baseline.")
    if rd <= EARLY:
        early = {s: stages[s][PERIODS[1]]["subsets"]["rounds 1 to 3"]["Model"] for s in STAGES}
        worse = {s: x["vs_baseline"]["nll"] for s, x in early.items() if x["vs_baseline"]["nll"]["mean"] > 0}
        if worse:
            told = "; ".join(f"{s.replace('_', ' ').replace('before weekend', 'before the weekend')} by {v['mean']:.3f} ({v['low']:+.3f} to {v['high']:+.3f})" for s, v in worse.items())
            out.append(f"In rounds 1 to {EARLY} of {last} ({early[stage]['races']} races) the forecast was worse than the simple table at these stages, by the error for the winner: {told}. " + ("Where the range contains zero, this may be chance." if any(v["low"] <= 0 for v in worse.values()) else ""))
            out[-1] = out[-1].strip()
    top = [r[p]["calibration"]["points"]["bins"][-1] for p in PERIODS]
    said, happened = (sum(b["cars"] * b[k] for b in top) / sum(b["cars"] for b in top) for k in ("predicted", "happened"))
    if said - happened > .03:
        out.append(f"High chances of points are too high. Where the model said {said:.0%} on average, {happened:.0%} came true in the test seasons.")
    return out


def forecast(state: dict[str, Any], now: datetime, draws: int = DRAWS) -> dict[str, Any]:
    """The forecast of the contract. Only what was public at `now`, and nothing from after the start, can change it."""
    state = checked(state)
    season, rd = state["season"], state["round"]
    now = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
    start, read, missing = race_start(state), moment(state.get("read_utc")), []
    cut = min(now, start) if start else now
    past = past_races(season, rd, cut)
    until = int(past.id.iloc[-1])
    form = known(until)[1]
    seen: dict[str, dict[str, Any]] = {}
    for e in listed(state.get("entries")):
        if isinstance(e.get("driver_id"), str) and isinstance(e.get("constructor_id"), str):
            seen.setdefault(e["driver_id"], e)
    if not seen:
        seen = {e["driver_id"]: e for e in last_entries(until)}
        missing.append(f"The entry list is not known. The cars of the last race in the history are used ({past.year.iloc[-1]}, round {past['round'].iloc[-1]}).")
    elif read and read > cut:
        missing.append("The entry list was read after the time of this forecast. It has no history of its own.")
    entries = list(seen.values())
    sessions = finished(state, cut)
    if not any(isinstance(x.get("position"), int) for x in sessions.get("qualifying", [])):
        sessions.pop("qualifying", None)
    started = start is not None and now >= start  # the official grid is always out before the start, so a later reading of it is no later knowledge
    grid = [x for x in rows_of(state.get("grid")) if isinstance(x.get("position"), int)] if started or (read and read <= cut) else []
    if grid and len({x.get("driver_id") for x in grid} & set(seen)) < len(seen) / 2:
        missing.append("The published grid does not fit the entry list, so it is not used.")
        grid = []
    if grid and read and read > cut:
        missing.append("The official grid was read after the start. It was published before it.")
    entries, with_news, moves, used, ignored = news(state, entries, bool(grid), cut)
    if len(with_news) < 3:
        raise InputError("Fewer than three cars are left in the entry list, so there is nothing to forecast.")

    def ask(cars: list[dict[str, Any]], shift: dict[str, float | None]) -> tuple[pd.DataFrame, dict[str, np.ndarray], Stage]:
        d, amount = field(state, cars, form, sessions, grid)
        m = fitted(season, until, "qualifying" in sessions, bool(grid), amount)
        return d, m.predict(d, Noise(d.driver_id, draws), shift), m
    d, p, m = ask(with_news, moves)
    changed = len(with_news) != len(entries) or moves or [e["driver_id"] for e in with_news] != [e["driver_id"] for e in entries]
    d0, p0, _ = ask(entries, {}) if changed else (d, p, m)
    plain = {i: {k: round(float(p0[k][n]), 5) for k in ("win", "podium", "points")} for n, i in enumerate(d0.driver_id)}
    stage = "on_the_grid" if grid else "after_qualifying" if m.qualifying else "after_practice" if m.sessions else "before_weekend"
    call, known_entry = names(), {e["driver_id"]: e for e in with_news}
    called = {i: str(e.get("name") or call["driver"].get(i) or i.replace("-", " ").title()) for i, e in known_entry.items()}
    team = {t: call["team"].get(t) or t.replace("-", " ").title() for t in d.constructor_id}
    missing += gaps(state, d, form, past, sessions, grid, stage, called, team)
    rows = []
    for i, x in enumerate(d.itertuples()):
        e = known_entry[x.driver_id]
        rows.append(dict(driver_id=x.driver_id, name=called[x.driver_id], code=e.get("code") or call["code"].get(x.driver_id), constructor_id=x.constructor_id,
                         team=team[x.constructor_id], **{k: round(float(p[k][i]), 5) for k in ("win", "podium", "points")}, retire=round(float(p["retire"][i]), 5),
                         grid=dict(middle=int(p["middle"][i]), low=int(p["low"][i]), high=int(p["high"][i]), known=bool(grid)), without_news=plain.get(x.driver_id, dict(win=0., podium=0., points=0.))))
    last = past.over.iloc[-1].to_pydatetime()
    return dict(season=season, round=rd, name=state.get("name"), stage=stage, made_utc=stamp(now), known_until_utc=stamp(min(cut, read) if read else min(cut, last)), model="Order model on drawn grids" if not grid else "Order model on the official grid",
                version=f"7.2-{digest(json.loads(json.dumps(m.weights()), parse_float=lambda v: round(float(v), 6)))[:8]}", kind="predicted", drivers=sorted(rows, key=lambda r: (-r["win"], -r["podium"], r["driver_id"])), used=used, ignored=ignored, missing=missing)


def gaps(state: dict[str, Any], d: pd.DataFrame, form: Form, past: pd.DataFrame, sessions: dict[str, Any], grid: list[dict[str, Any]], stage: str, called: dict[str, str], team: dict[str, str]) -> list[str]:
    """What a reader should know is not in the forecast."""
    out = []
    absent = state["round"] - 1 - int((past.year == state["season"]).sum())
    if absent > 0:
        out.append(f"The history has no result of {absent} earlier race{'s' if absent > 1 else ''} of this season. Form and points end before {'them' if absent > 1 else 'it'}.")
    for s in sessions_of(state):
        n, label = s["name"], s["name"].replace("_", " ")
        if s.get("state") == "cancelled":
            out.append(f"Session {label}: cancelled.")
        elif s.get("state") == "done" and n in (*TIMED, "qualifying") and n not in results_of(state):
            out.append(f"Session {label}: over, but without a result here.")
        elif s.get("state") == "unknown" and n in (*TIMED, "qualifying") and n not in sessions:
            out.append(f"Session {label}: it is not known whether it took place.")
    if grid and "qualifying" not in sessions:
        out.append("The grid is known, but not the times of qualifying.")
    for i in sorted(set(d.driver_id) - {x.get("driver_id") for x in grid}) if grid else []:
        out.append(f"{called[i]} is not on the published grid and is counted from the back.")
    for i in d.driver_id[d.new_driver > 0]:
        out.append(f"{called[i]} has no race in the history. The form of the team stands in.")
    for t in dict.fromkeys(d.constructor_id):
        if t not in form.h["team"]:
            out.append(f"{team[t]} has no race in the history. It starts from an assumed value a little below the middle of the field.")
    if state["circuit_id"] not in form.h["stick"]:
        out.append("The history since 1988 has no race at this circuit, so nothing is known about form or overtaking there.")
    if state.get("weather"):
        out.append("The weather forecast is shown but is not an input of the model.")
    return out + doubts(stage, state["round"])


# ---------------------------------------------------------------- calendar and files
def folder(season: int, rd: int) -> Path:
    return inside(FOLDER, f"{season}-{rd:02}")


def read_json(file: Path) -> Any:
    if file.stat().st_size > 5_000_000:
        raise InputError(f"{file.name} is too large to be the file of a race weekend.")
    try:
        return json.loads(file.read_text(encoding="utf8"))
    except (ValueError, UnicodeDecodeError):
        raise InputError(f"{file.name} cannot be read. Read the weekend again.") from None


SEASONS = Path(__file__).parent


def calendar() -> list[dict[str, Any]]:
    """Every future race that is known, from the season files and the weekends already read. The weekend counts where both have a value."""
    out: dict[tuple[int, int], dict[str, Any]] = {}
    for file in sorted(SEASONS.glob("season_[0-9][0-9][0-9][0-9].json")):
        s = read_json(file)
        for r in listed(s.get("races")):
            out[s["season"], r["round"]] = dict(season=s["season"], round=r["round"], name=r.get("name"), circuit_id=r.get("circuit_id"), race_utc=r.get("race_utc"), date=r.get("date"), sprint=bool(r.get("sprint")), has_state=False, file=file)
    for file in sorted(FOLDER.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]/state.json")):
        season, rd = (int(v) for v in file.parent.name.split("-"))
        with contextlib.suppress(InputError):  # one damaged weekend must not hide the others. Asking for it directly says what is wrong
            s = checked(read_json(file))
            row = out.setdefault((season, rd), dict(season=season, round=rd, date=None, file=None))
            row |= {k: s[k] for k in ("name", "circuit_id", "race_utc", "sprint") if s.get(k) is not None or k not in row} | dict(has_state=True)
    return [out[k] for k in sorted(out)]


def ends(race: dict[str, Any]) -> datetime | None:
    """When a race can no longer count as the next one: at its start, or without a start time at the end of its day."""
    day = moment(race.get("date"))
    return moment(race.get("race_utc")) or (day + timedelta(days=1) if day else None)


def next_race(now: datetime) -> dict[str, Any] | None:
    ahead = [(e, r["season"], r["round"], r) for r in calendar() if (e := ends(r)) and e > now]
    return min(ahead, key=lambda x: x[:3])[3] if ahead else None


def planned(season: int, rd: int) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The season file and its row for this race, untouched by what a weekend file says."""
    file = inside(SEASONS, f"season_{season}.json")
    s = read_json(file) if file.exists() else {}
    row = next((r for r in listed(s.get("races")) if r.get("round") == rd), None)
    return (s, row) if row else None


def official_starts(season: int, rd: int) -> list[datetime]:
    """Start times from outside the weekend file: the season file, and the history where it lists the race with a time."""
    found = planned(season, rd)
    out = [moment(found[1].get("race_utc"))] if found else []
    if history.DB.exists():
        r = table("races")
        r = r[(r.year == season) & (r["round"] == rd) & r.time.notna()]
        out += [moment(f"{str(d)[:10]}T{t}:00Z") for d, t in zip(r.date, r.time)]
    return [t for t in out if t]


def real_start(state: dict[str, Any]) -> tuple[datetime | None, str | None]:
    """The earliest start any source names, and what is wrong if the sources are more than a day apart."""
    own, others = race_start(state), official_starts(state["season"], state["round"])
    if own is None:
        return min(others, default=None), None
    far = next((t for t in others if abs(t - own) > timedelta(days=1)), None)
    return min([own, *others]) if far is None else own, None if far is None else f"The weekend file says that the race starts at {stamp(own)}, but the calendar says {stamp(far)}."


def state_of(season: int, rd: int) -> tuple[dict[str, Any], bool]:
    """The weekend file, or what the calendar says when no weekend was read yet."""
    file = folder(season, rd) / "state.json"
    if file.exists():
        s = checked(read_json(file))
        if (s["season"], s["round"]) != (season, rd):
            raise InputError("The file of this race weekend belongs to another race.")
        return s, True
    found = planned(season, rd)
    if found is None:
        raise LookupError("No such race in the calendar.")
    s, row = found
    sessions = [dict(name=x, start_utc=None, state="unknown") if isinstance(x, str) else dict(name=x.get("name"), start_utc=x.get("start_utc"), state="waiting") for x in row.get("sessions") or []]
    return checked(dict(season=season, round=rd, name=row.get("name"), circuit_id=row.get("circuit_id"), race_utc=row.get("race_utc"), sprint=bool(row.get("sprint")), read_utc=None, sessions=sessions, entries=listed(s.get("entries")),
                        results={}, grid=None, weather=None, facts=[], sources=[dict(read_utc=s.get("read_utc"), state="ok", note=None) | x for x in listed(s.get("sources"))])), False


# ---------------------------------------------------------------- locks
ZERO = "0" * 64


@contextlib.contextmanager
def alone(file: Path):
    """Only one writer at a time, as in registry.py."""
    file.parent.mkdir(parents=True, exist_ok=True)
    guard = file.with_suffix(".lock")
    for _ in range(100):
        try:
            os.close(os.open(guard, os.O_CREAT | os.O_EXCL))
            break
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - guard.stat().st_mtime > 60:
                    guard.unlink(missing_ok=True)
            time.sleep(.1)
    else:
        raise RuntimeError(f"{guard} is still there. Delete it if no other lock is being written.")
    try:
        yield
    finally:
        guard.unlink(missing_ok=True)


def locks(season: int, rd: int) -> tuple[list[dict[str, Any]], list[str]]:
    """The locks of a race and everything that is wrong with the chain. An empty list means that no line was changed, removed from the middle or added in between."""
    file, rows, bad, before = folder(season, rd) / "locks.jsonl", [], [], ZERO
    if not file.exists():
        return [], []
    for n, line in enumerate(file.read_text(encoding="utf8", errors="replace").splitlines(), 1):
        try:
            row = json.loads(line)
            body = {k: v for k, v in row.items() if k != "sha256"}
            if row["seq"] != n or row["previous_sha256"] != before:
                bad.append(f"Line {n} does not follow the line before it.")
            if digest(body) != row["sha256"]:
                bad.append(f"Line {n} was changed.")
            if (row["forecast"]["season"], row["forecast"]["round"], row["forecast"]["stage"], row["forecast"]["made_utc"]) != (season, rd, row["stage"], row["made_utc"]):
                bad.append(f"Line {n} holds the forecast of another moment.")
            before = row["sha256"]
            rows.append(row)
        except (ValueError, KeyError, TypeError):
            bad.append(f"Line {n} cannot be read.")
            before = ""
    return rows, bad


def lock(season: int, rd: int, now: datetime | None = None) -> dict[str, Any]:
    """Add the forecast of this moment to the chain. The same state at the same stage is one lock."""
    state, _ = state_of(season, rd)
    start, wrong = real_start(state)
    if race_start(state) is None or start is None:
        raise InputError("The start time of this race is not known, so nobody could check that the lock was made before it.")
    if wrong:
        raise InputError(f"{wrong} No lock is made until they agree. Read the weekend again.")
    if (now or datetime.now(timezone.utc)) >= start:
        raise InputError("The race has started. A lock is only made before the start.")
    with alone(folder(season, rd) / "locks.jsonl"):
        live, now = now is None, now or datetime.now(timezone.utc)
        rows, bad = locks(season, rd)
        if bad:
            raise InputError("The chain of locks is damaged, so nothing is added. " + bad[0])
        f = forecast(state, now)
        if live and datetime.now(timezone.utc) >= start:
            raise InputError("The race started while the forecast was calculated, so no lock was made.")
        if rows and moment(rows[-1]["made_utc"]) > now:  # type: ignore[operator]
            raise InputError("The last lock is newer than the clock of this computer. Check the clock.")
        if rows and (rows[-1]["stage"], rows[-1]["sha256_of_state"]) == (f["stage"], digest(state)):
            return rows[-1]
        row = dict(seq=len(rows) + 1, stage=f["stage"], made_utc=f["made_utc"], sha256_of_state=digest(state), forecast=f, previous_sha256=rows[-1]["sha256"] if rows else ZERO)
        row["sha256"] = digest(row)
        with (folder(season, rd) / "locks.jsonl").open("a", encoding="utf8", newline="\n") as out:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            os.fsync(out.fileno())
        return row


def last_lock(state: dict[str, Any]) -> dict[str, Any] | None:
    """The newest lock from before the start, if the chain is whole."""
    rows, bad = locks(state["season"], state["round"])
    start = min((t for t in (race_start(state), *official_starts(state["season"], state["round"])) if t), default=None)
    return next((r for r in reversed(rows) if start and (made := moment(r["made_utc"])) and made < start), None) if not bad else None


def result(season: int, rd: int) -> list[str] | None:
    """Drivers who started, in finishing order, once the history has the race."""
    r = table("results")
    r = r[(r.year == season) & (r["round"] == rd) & r.started].sort_values("position_display_order").drop_duplicates("driver_id")
    return r.driver_id.astype(str).tolist() or None


def score(season: int, rd: int) -> dict[str, Any]:
    """The last lock of each stage against the official result. A damaged chain is not scored, nor a lock from after the start."""
    rows, bad = locks(season, rd)
    out: dict[str, Any] = dict(season=season, round=rd, locks=len(rows), chain="damaged" if bad else "ok", problems=bad, stages={})
    order = result(season, rd)
    if bad or not rows or order is None:
        return out | dict(note="The chain is damaged, so nothing is scored." if bad else "No lock was made for this race." if not rows else "The history has no result of this race yet.")
    over = results_known().set_index(["year", "round"]).over
    start = over[season, rd].to_pydatetime() - timedelta(hours=4)  # the official start, not the one of a file that may have changed since
    for row in rows:
        if moment(row["made_utc"]) < start:  # type: ignore[operator]
            p = {d["driver_id"]: d for d in row["forecast"]["drivers"]}
            cars = sorted(set(p) | set(order))
            brier = lambda k, n: float(np.mean([((p[c][k] if c in p else 0.) - (c in order[:n])) ** 2 for c in cars]))
            best = max(d["win"] for d in p.values())
            top = [c for c in p if p[c]["win"] == best]
            chance = p[order[0]]["win"] if order[0] in p else 0.
            out["stages"][row["stage"]] = dict(seq=row["seq"], made_utc=row["made_utc"], p_winner=chance, nll=float(-np.log(max(chance, FLOOR))), top1=(order[0] in top) / len(top), podium=brier("podium", 3), points=brier("points", 10))
    return out


def lock_scores() -> list[dict[str, Any]]:
    return [score(*(int(v) for v in f.parent.name.split("-"))) for f in sorted(FOLDER.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]/locks.jsonl"))]


# ---------------------------------------------------------------- the reporting run and the command line
def study(development: dict[str, Any], amendment: dict[str, Any]) -> dict[str, Any]:
    data = known()[0]
    out: dict[str, Any] = dict(created_utc=stamp(datetime.now(timezone.utc)), protocol="docs/PROTOCOL_V72.md", kind="measured", note="2014 to 2026 are used test seasons. These scores are development evidence. The next clean test is 2027.",
                               history=json.loads((history.H / "report.json").read_text())["sha256"], choice=CHOICE, development=development, stages={s: {} for s in STAGES})
    sprint = set(table("races").loc[sprints, "id"])
    kept: dict[str, tuple[pd.DataFrame, pd.DataFrame]] = {}
    for period, years in zip(PERIODS, (TEST, SEEN)):
        cars: list[pd.DataFrame] = []
        rows = run(data, years, {s: {"Model": CHOICE[s], "first": CHOICE[s] | dict(retire="first")} for s in STAGES}, keep=cars)
        kept[period] = (rows, together := pd.concat(cars))
        out.setdefault("retirement", {})[period] = exits(data, years)
        out.setdefault("next_stage", {})[period] = {}
        model = {s: rows[(rows.stage == s) & (rows.model == "Model")].set_index("race_id") for s in STAGES}
        for a, b in zip(STAGES, STAGES[1:]):
            out["next_stage"][period][f"{a} to {b}"] = {k: paired(model[b][k], model[a][k].loc[model[b].index]) for k in ("nll", "podium", "points")}
        for s in STAGES:
            r = rows[rows.stage == s]
            some = {"rounds 1 to 3": r["round"] <= EARLY, "sprint weekends": r.race_id.isin(sprint)}
            out["stages"][s][period] = dict(models=summary(r, BASE[s]), versus={b: paired(model[s].nll, r[r.model == b].set_index("race_id").nll.loc[model[s].index]) for b in BASELINES[s]}, calibration=calibration(together[together.stage == s]), subsets={n: summary(r[w], BASE[s]) for n, w in some.items() if w.any()},
                                            races=[dict(year=int(x.year), round=int(x.round), nll=round(x.nll, 4), p_winner=round(x.p_winner, 4), top1=x.top1) for x in model[s].itertuples()])
        print("=====", period)
        for s in STAGES:
            print("==", s)
            print_block(out["stages"][s][period]["models"])
        print("== retirement", json.dumps(out["retirement"][period]))
    file = REPORTS / "prerace_v6.parquet"
    if file.exists():  # the stored V6 blend, for the same races
        old = pd.read_parquet(file).set_index(["race_id", "driver_id"]).win
        for period, (rows, together) in kept.items():
            g = together[(together.stage == "on_the_grid") & (together.finish == 1)].set_index("race_id")
            v6 = np.array([-np.log(max(old.get((i, w), 0), FLOOR)) for i, w in g.driver_id.items()])
            new = rows[(rows.stage == "on_the_grid") & (rows.model == "Model")].set_index("race_id").nll.loc[g.index]
            out["stages"]["on_the_grid"][period]["v6_blend"] = dict(nll=float(v6.mean()), model_minus_blend=paired(new, v6))
    for s in STAGES:
        out["stages"][s]["better_than_baseline"] = bool(out["stages"][s]["2014-2022"]["models"]["Model"]["vs_baseline"]["nll"]["high"] < 0)
    changed = {p: {s: {k: paired(*(rows[(rows.stage == s) & (rows.model == m)].set_index("race_id")[k] for m in ("Model", "first"))) for k in ("nll", "podium", "points")} for s in STAGES} for p, (rows, _) in kept.items()}
    out["amendment"] = dict(name="Amendment after the first reporting run: retirement inside the drawn races", reason="Coherence, seen on the page: points 99% and retire 9% on one row. Not a score.", development=amendment, model_minus_first=changed,
                            used=not any(changed[PERIODS[0]][s]["nll"]["low"] > 0 for s in STAGES))
    out["retirement"]["better_than_baseline"] = bool(out["retirement"]["2014-2022"]["Logistic"]["vs_baseline"]["high"] < 0)
    return out


def show(f: dict[str, Any]) -> None:
    print(f"{f['season']} round {f['round']}, {f['name']}: {f['stage']}, known until {f['known_until_utc']}, {f['version']}")
    for r in f["drivers"]:
        g = r["grid"]
        print(f"  {r['name']:24}{r['team']:18}win {r['win']:6.1%}  podium {r['podium']:6.1%}  points {r['points']:6.1%}  retire {r['retire']:4.0%}  grid {g['middle']} ({g['low']} to {g['high']})")
    for u in f["used"]:
        print("  used:", u["driver_id"], u["effect"])
    for u in [*[f"{i['fact_id']}: {i['why']}" for i in f["ignored"]], *f["missing"]]:
        print("  -", u)


def main(argv: list[str]) -> int:
    task, rest = argv[0] if argv else "", argv[1:]
    if task == "study" and rest[:1] == ["amend"]:
        amend_dev()
        return 0
    if task == "study":
        development, amendment = study_dev(), amend_dev()
        if rest[:1] != ["dev"]:
            old = json.loads(REPORT.read_text(encoding="utf8")) if REPORT.exists() else {}
            out = study(development, amendment) | {k: old[k] for k in ("first_scored", "before_amendment", "before_tie_repair") if k in old}  # rule 4 of the plan: earlier scores stay
            REPORT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf8")
        return 0
    if task not in ("show", "lock", "score") or len(rest) not in (0, 2) or not all(v.isdigit() for v in rest):
        print(__doc__)
        return 2
    now = datetime.now(timezone.utc)
    try:
        if task == "score" and not rest:
            print(json.dumps(lock_scores(), indent=1))
            return 0
        race = None if rest else next_race(now)
        if not rest and race is None:
            print("No race ahead is known. Read the calendar or the weekend first.")
            return 1
        season, rd = (int(v) for v in rest) if rest else (race["season"], race["round"])  # type: ignore[index]
        if task == "score":
            s = score(season, rd)
            print(json.dumps(s, indent=1))
            return int(s["chain"] != "ok")
        if task == "lock":
            row = lock(season, rd)
            print(f"Lock {row['seq']} for {season} round {rd}, {row['stage']}, made {row['made_utc']}: {row['sha256']}")
        else:
            show(forecast(state_of(season, rd)[0], now))
    except (InputError, LookupError, RuntimeError) as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    from pitwall import nextrace
    raise SystemExit(nextrace.main(sys.argv[1:]))
