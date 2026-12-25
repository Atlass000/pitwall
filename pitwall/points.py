"""Points rules of every World Championship season, checked against the official tables. See docs/CHAMPIONSHIP.md

The rules were written from general knowledge of the sport. What makes them trustworthy is `check`: they rebuild the official totals from the race results.
"""
from functools import lru_cache

import numpy as np
import pandas as pd

from .history import table

# How many results count. One number: best of the season. Two: best of the first part and best of the second, with the length of the first part before them.
BEST = {1950: 4, 1951: 4, 1952: 4, 1953: 4, 1954: 5, 1955: 5, 1956: 5, 1957: 5, 1958: 6, 1959: 5, 1960: 6, 1961: 5, 1962: 5, 1963: 6, 1964: 6, 1965: 6, 1966: 5,
        1967: (6, 5, 4), 1968: (6, 5, 5), 1969: (6, 5, 4), 1970: (7, 6, 5), 1971: (6, 5, 4), 1972: (6, 5, 5), 1973: (8, 7, 6), 1974: (8, 7, 6), 1975: (8, 7, 5), 1976: (8, 7, 7),
        1977: (9, 8, 7), 1978: (8, 7, 7), 1979: (7, 4, 4), 1980: (7, 5, 5), **{y: 11 for y in range(1981, 1991)}}
FASTEST = {**{y: 5 for y in range(1950, 1960)}, **{y: 10 for y in range(2019, 2025)}}  # a point for the fastest lap, and the last place that could take it


def scale(year, sprint=False):
    if sprint:
        return np.array([] if year < 2021 else [3, 2, 1.] if year == 2021 else [8, 7, 6, 5, 4, 3, 2, 1.])
    if year >= 2010:
        return np.array([25, 18, 15, 12, 10, 8, 6, 4, 2, 1.])
    if year >= 2003:
        return np.array([10, 8, 6, 5, 4, 3, 2, 1.])
    if year < 1960:
        return np.array([8, 6, 4, 3, 2.])
    return np.array([10 if year >= 1991 else 8 if year == 1960 else 9, 6, 4, 3, 2, 1.])


def team_scale(year):
    """The constructors' points of the win differed from the drivers' in 1961: eight against nine."""
    s = scale(year)
    return np.array([8, *s[1:]]) if year == 1961 else s


def best_car_only(year):
    return 1958 <= year <= 1978


def counted(gains, rounds, year, team=False):
    """Total after dropped results. `gains` is [..., race], `rounds` the round number of each race.

    From 1979 on both cars of a constructor scored and all of its results counted.
    """
    gains, rounds = np.asarray(gains, float), np.asarray(rounds)
    rule = BEST.get(year)
    if rule is None or (team and year >= 1979):
        return gains.sum(-1)

    def best(x, n):
        return x.sum(-1) if x.shape[-1] <= n else np.partition(x, x.shape[-1] - n, -1)[..., -n:].sum(-1)
    if isinstance(rule, int):
        return best(gains, rule)
    first, a, b = rule
    return best(gains[..., rounds <= first], a) + best(gains[..., rounds > first], b)


@lru_cache(maxsize=1)
def tables():
    t = {n: table(n) for n in ("results", "sprint", "driver_standings", "constructor_standings", "races")}
    for n in ("results", "sprint"):
        t[n] = t[n].assign(points=t[n].points.fillna(0.), team=t[n].constructor_id.astype(str) + "/" + t[n].engine_manufacturer_id.astype(str))
    t["constructor_standings"] = t["constructor_standings"].assign(team=lambda d: d.constructor_id.astype(str) + "/" + d.engine_manufacturer_id.astype(str))
    return t


def by_race(year, who="driver_id"):
    """Points per entrant and round, races and sprints added, before results are dropped: (names, rounds, matrix)."""
    t = tables()
    r = t["results"][t["results"].year == year]
    if who == "team" and year < 1979:
        r = team_results(r, year)
    f = pd.concat([r[[who, "round", "points"]], t["sprint"].loc[t["sprint"].year == year, [who, "round", "points"]]])
    m = f.groupby([who, "round"]).points.sum().unstack(fill_value=0.).reindex(columns=sorted(t["races"].loc[t["races"].year == year, "round"]), fill_value=0.)
    return m.index.astype(str).tolist(), m.columns.to_numpy(), m.to_numpy()


def team_results(r, year):
    """Only the best placed car of a constructor scored until 1978, and without the point for the fastest lap.

    Its points are taken from the driver and not from the place, because shared cars scored nothing and Formula 2 cars in the same race were passed over.
    """
    r = r[r.position_number.notna()].sort_values("position_display_order").drop_duplicates(["round", "team"])
    pts = r.points.to_numpy(float)
    if year < 1960:
        pts = np.minimum(pts, np.append(scale(year), np.zeros(60))[r.position_number.astype(int) - 1])
    return r.assign(points=np.where(pts == scale(year)[0], team_scale(year)[0], pts))


def places(year, who="driver_id", upto=99):
    """How often each entrant finished first, second and so on. This decides ties."""
    r = tables()["results"]
    r = r[(r.year == year) & (r["round"] <= upto) & r.position_number.between(1, 20)]
    return r.groupby([who, r.position_number.astype(int)]).size().unstack(fill_value=0).reindex(columns=range(1, 21), fill_value=0)


def check(year, team=False):
    """The official table rebuilt from results. `agree` counts entrants whose total is right to 0.01 points."""
    who = "team" if team else "driver_id"
    names, rounds, m = by_race(year, who)
    ours = pd.Series(counted(m, rounds, year, team), index=names)
    official = tables()["constructor_standings" if team else "driver_standings"]
    official = official[official.year == year].copy()
    if official.empty:
        return None
    official["ours"] = official[who].astype(str).map(ours).fillna(0.)
    official["gap"] = official.points.fillna(0) - official.ours
    top = official.sort_values("position_display_order").head(10)
    wrong = official[official.gap.abs() > .01]
    # Ties on points at the front: does counting places give the official order?
    p = places(year, who)
    ranked = official[official.position_number.notna() & (official.points > 0)].sort_values("position_number")
    ties = right = 0
    for (_, a), (_, b) in zip(ranked.iterrows(), ranked.iloc[1:].iterrows()):
        if a.points == b.points and a.position_number != b.position_number:
            ties += 1
            right += tuple(p.loc[a[who]]) >= tuple(p.loc[b[who]]) if a[who] in p.index and b[who] in p.index else 0
    dropped = float(m.sum() - counted(m, rounds, year, team).sum())
    champion = ranked[who].iloc[0]
    order = sorted(ours.index, key=lambda n: (-round(ours[n], 2), *(-p.loc[n].to_numpy() if n in p.index else np.zeros(20))))
    return dict(year=year, entrants=len(official), agree=len(official) - len(wrong), top_ten=bool((top.gap.abs() <= .01).all()), champion=str(champion), champion_rebuilt=bool(order[0] == champion), points_dropped=round(dropped, 2), ties=ties, ties_right=int(right),
                wrong=[dict(who=str(r[who]), official=float(r.points or 0), ours=round(float(r.ours), 2)) for _, r in wrong.iterrows()])
