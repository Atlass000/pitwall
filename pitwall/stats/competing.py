"""Mechanical failure against accident: competing ways to leave a race, 1980-2026."""
import numpy as np
import pandas as pd

from .data import history, race_bootstrap
from .survival import aalen_johansen

ERAS = {"1980-1988 turbo": (1980, 1988), "1989-2005 V8-V12": (1989, 2005), "2006-2013 V8": (2006, 2013), "2014-2021 hybrid": (2014, 2021), "2022-2025 ground effect": (2022, 2025), "2026": (2026, 2026)}
CAUSES = ("mechanical", "accident", "other")
GRID = np.linspace(0, 1, 51)


def entries():
    """Starters with the race fraction covered and the cause of retirement. Disqualified cars are left out: their exit is a ruling, not a failure."""
    d = history()
    d = d[d.position != "DSQ"].copy()
    d["fraction"] = (d.laps / d.groupby("race").laps.transform("max")).clip(0, 1)
    # A car without a retirement reason was running at the flag, however many laps down.
    d.loc[d.cause.isna(), "fraction"] = 1.
    d["code"] = d.cause.map({c: i + 1 for i, c in enumerate(CAUSES)}).fillna(0).astype(int)
    d = d.dropna(subset=["fraction"])
    d["era"] = pd.cut(d.season, [v[0] - 1 for v in ERAS.values()] + [2026], labels=list(ERAS)).astype(str)
    return d


def incidence(d, at=GRID):
    """Rows: causes. Columns: race fractions. Everyone left at 1.0 is censored after the events there."""
    out = aalen_johansen(d.fraction, d.code, (1, 2, 3))
    where = np.searchsorted(out["t"], at, side="right") - 1
    return np.array([out[k][where] for k in (1, 2, 3)])


def rates(d):
    """Cause-specific hazard: retirements per full race distance driven. Not distorted by the other cause."""
    distance = d.fraction.sum()
    return np.array([(d.code == k).sum() / distance for k in (1, 2, 3)])


def trend(d, code, first, last):
    """Odds ratio per decade from a logistic model, standard errors clustered by race (GEE, independence)."""
    import statsmodels.api as sm
    d = d[d.season.between(first, last)]
    fit = sm.GEE((d.code == code).astype(float), sm.add_constant((d.season - first).to_numpy() / 10), groups=pd.factorize(d.race)[0], family=sm.families.Binomial()).fit()
    low, high = np.exp(np.asarray(fit.conf_int())[1])
    return dict(cause=CAUSES[code - 1], first=first, last=last, odds_ratio_per_decade=float(np.exp(np.asarray(fit.params)[1])), low=float(low), high=float(high), p=float(np.asarray(fit.pvalues)[1]))


def study(draws=400):
    d = entries()
    table, series = [], []
    for era in ERAS:
        g = d[d.era == era]
        curve = incidence(g)
        low, high = race_bootstrap(g, "race", lambda f: np.r_[incidence(f)[:, -1], rates(f)], draws)
        r = rates(g)
        table.append(dict(era=era, races=int(g.race.nunique()), starters=len(g), **{c: dict(share=float(curve[i, -1]), low=float(low[i]), high=float(high[i]), by_half_distance=float(curve[i, 25]),
                                                                                            per_race_distance=float(r[i]), rate_low=float(low[3 + i]), rate_high=float(high[3 + i])) for i, c in enumerate(CAUSES)}))
        series.append(dict(era=era, race_fraction=GRID, mechanical=curve[0], accident=curve[1], other=curve[2]))
    yearly = d.groupby("season").apply(lambda g: pd.Series({c: float((g.code == i + 1).mean()) for i, c in enumerate(CAUSES)}), include_groups=False)
    trends = [trend(d, k, a, b) for k in (1, 2) for a, b in ((1980, 2026), (1980, 2005), (2006, 2026))]
    # First-lap share of accidents: laps == 0 or 1 completed at most.
    first = d[d.code == 2].groupby("era", sort=False).laps.apply(lambda s: float((s <= 1).mean())).to_dict()
    now, before = d[d.season == 2026], d[d.season.between(2022, 2025)]
    diff = race_bootstrap(pd.concat([now, before]), "race", lambda f: [incidence(f[f.season == 2026], [1.])[0, 0] - incidence(f[f.season < 2026], [1.])[0, 0]], draws)
    return dict(table=table, trends=trends, first_lap_share_of_accidents=first, unlisted=int((d.cause == "unlisted").sum()), starters=len(d), races=int(d.race.nunique()),
                change_2026_mechanical=dict(points=float(100 * ((now.code == 1).mean() - (before.code == 1).mean())), low=float(100 * diff[0][0]), high=float(100 * diff[1][0])),
                reasons={c: d[d.cause == c].reason.value_counts().head(12).to_dict() for c in CAUSES},
                series=dict(incidence=series, by_season=dict(season=[int(v) for v in yearly.index], **{c: yearly[c].to_numpy() for c in CAUSES})))
