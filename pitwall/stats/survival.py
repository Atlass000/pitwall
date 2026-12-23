"""Kaplan-Meier, Aalen-Johansen and Cox: how long tyre stints last, and what ends a race early."""
import numpy as np
import pandas as pd
from scipy.stats import norm

from ..etl import load
from ..strategy import DRY
from .data import caution_windows, race_bootstrap


def kaplan_meier(time, event, level=.95):
    """Product-limit estimate with Greenwood variance and log(-log) intervals. Event times only, plus time 0."""
    time, event = np.asarray(time, float), np.asarray(event, bool)
    t = np.unique(time[event])
    s = np.sort(time)
    n = len(s) - np.searchsorted(s, t, side="left")
    dead = np.sort(time[event])
    d = np.searchsorted(dead, t, side="right") - np.searchsorted(dead, t, side="left")
    surv = np.cumprod(1 - d / n)
    with np.errstate(divide="ignore", invalid="ignore"):
        green = np.cumsum(d / (n * (n - d)))
        width = norm.ppf(.5 + level / 2) * np.sqrt(green) / np.log(surv)
        low, high = surv ** np.exp(-width), surv ** np.exp(width)
    low, high = np.where(surv > 0, low, 0), np.where(surv > 0, high, 0)
    return dict(t=np.r_[0, t], s=np.r_[1, surv], low=np.r_[1, low], high=np.r_[1, high], at_risk=np.r_[len(time), n], events=np.r_[0, d])


def median_life(curve):
    """First time at which survival is 0.5 or less. NaN when the curve never gets there."""
    below = np.flatnonzero(curve["s"] <= .5 + 1e-12)
    return float(curve["t"][below[0]]) if len(below) else np.nan


def restricted_mean(curve, horizon):
    """Area under the survival curve up to the horizon."""
    keep = curve["t"] < horizon
    return float(np.sum(np.diff(np.r_[curve["t"][keep], horizon]) * curve["s"][keep]))


def step(curve, at, key="s"):
    return np.asarray(curve[key])[np.searchsorted(curve["t"], at, side="right") - 1]


def aalen_johansen(time, cause, causes):
    """Cumulative incidence for competing causes. cause == 0 means censored."""
    time, cause = np.asarray(time, float), np.asarray(cause)
    t = np.unique(time[cause != 0])
    s = np.sort(time)
    n = len(s) - np.searchsorted(s, t, side="left")
    count = {k: np.bincount(np.searchsorted(t, time[cause == k]), minlength=len(t)) for k in causes}
    alive = np.cumprod(1 - sum(count.values()) / n)
    before = np.r_[1, alive[:-1]]
    return {"t": np.r_[0, t], **{k: np.r_[0, np.cumsum(before * count[k] / n)] for k in causes}}


def stint_lives():
    """One row per physical set of dry tyres used in a 2025-2026 race.

    Feed rows that continue the same set (same compound, age carried on) are joined. ended = the team chose to stop.
    Censored: chequered flag, retirement, tyre change under a red flag, or a switch to wet-weather tyres.
    """
    races = load("races").dropna(subset=["session_key"]).astype({"session_key": "int64"})
    results = load("results")[["season", "round", "driver_number", "laps", "status"]]
    s = load("stints")
    s = s[s.lap_end >= s.lap_start].sort_values(["session_key", "driver_number", "stint_number"])
    s = s.merge(races[["session_key", "season", "round", "circuit"]], on="session_key").merge(results, on=["season", "round", "driver_number"])
    s = s[s.laps > 0]
    car = s.groupby(["session_key", "driver_number"])
    carried = (s.compound == car.compound.shift()) & (s.tyre_age_at_start == car.tyre_age_at_start.shift() + car.lap_end.shift() - car.lap_start.shift() + 1) & (s.tyre_age_at_start > 0)
    s["set"] = (~carried).groupby([s.session_key, s.driver_number]).cumsum()
    g = s.groupby(["session_key", "season", "round", "circuit", "driver_number", "set"], as_index=False).agg(
        lap_start=("lap_start", "min"), lap_end=("lap_end", "max"), compound=("compound", "first"), age0=("tyre_age_at_start", "first"), laps=("laps", "first"), status=("status", "first"))
    g["next"] = g.groupby(["session_key", "driver_number"]).compound.shift(-1)
    g["lap_end"] = np.minimum(g.lap_end, g.laps)
    g = g[g.lap_end >= g.lap_start].copy()
    laps = load("laps")[["session_key", "driver_number", "lap_number", "date_start", "lap_duration"]].rename(columns={"lap_number": "lap_end"})
    g = g.merge(laps, on=["session_key", "driver_number", "lap_end"], how="left")
    end = g.date_start + pd.to_timedelta(g.lap_duration.fillna(120), unit="s")
    red, caution = np.zeros(len(g), bool), np.zeros(len(g), bool)
    for w in caution_windows().itertuples():
        hit = ((g.session_key == w.session_key) & (g.date_start < w.end) & (end + pd.Timedelta(seconds=20) > w.start)).to_numpy()
        target = red if w.kind == "RED" else caution
        target |= hit
    g["length"] = g.lap_end - g.lap_start + 1
    g["reason"] = np.select([g.next.isna() & (g.status == "Retired"), g.next.isna(), red, ~g.next.isin(DRY), caution],
                            ["retired", "race end", "red flag", "wet tyres", "stop under caution"], "green stop")
    g["ended"] = g.reason.isin(["green stop", "stop under caution"])
    return g[g.compound.isin(DRY)].reset_index(drop=True)


def cox_stints(d):
    """Hazard ratios of stopping, with standard errors clustered by race, and a Schoenfeld test of proportionality."""
    from lifelines import CoxPHFitter
    from lifelines.statistics import proportional_hazard_test
    weather = load("weather").groupby("session_key").track_temperature.median()
    x = pd.DataFrame(dict(length=d.length, ended=d.ended.astype(int), race=d.session_key, soft=(d.compound == "SOFT").astype(float), hard=(d.compound == "HARD").astype(float),
                          age_at_start_5laps=d.age0 / 5, season_2026=(d.season == 2026).astype(float), track_10C=(d.session_key.map(weather) - 35) / 10,
                          first_stint=(d.lap_start == 1).astype(float))).dropna()
    fit = CoxPHFitter().fit(x, "length", "ended", cluster_col="race", robust=True)
    ph = proportional_hazard_test(fit, x, time_transform="rank").summary
    return fit, [dict(term=k, hazard_ratio=float(np.exp(r["coef"])), low=float(np.exp(r["coef lower 95%"])), high=float(np.exp(r["coef upper 95%"])), p=float(r["p"]),
                      ph_p=float(ph.loc[k, "p"])) for k, r in fit.summary.iterrows()], len(x)


def study(draws=400):
    d = stint_lives()
    grid = np.arange(0, 61)
    series, table = [], []
    for c in DRY:
        g = d[d.compound == c]
        k = kaplan_meier(g.length, g.ended)

        def both(f):
            curve = kaplan_meier(f.length, f.ended)
            m = median_life(curve)
            return [np.inf if np.isnan(m) else m, restricted_mean(curve, 40)]
        low, high = race_bootstrap(g, "session_key", both, draws)
        naive = float(g[g.ended].length.median())
        f = g[g.lap_start == 1]
        first = median_life(kaplan_meier(f.length, f.ended))
        f_low, f_high = race_bootstrap(f, "session_key", lambda x: median_life(kaplan_meier(x.length, x.ended)), draws)
        table.append(dict(compound=c, first_stint_sets=len(f), first_stint_stops=int(f.ended.sum()), first_stint_median=first, first_low=float(f_low), first_high=float(f_high), sets=len(g), stops=int(g.ended.sum()), censored_share=float(1 - g.ended.mean()), median_laps=median_life(k), median_low=low[0], median_high=high[0],
                          mean_to_40=restricted_mean(k, 40), mean_low=low[1], mean_high=high[1], naive_median_of_stops=naive))
        top = int(g.length.max())
        series.append(dict(compound=c, lap=[int(v) for v in grid if v <= top], survival=step(k, grid[grid <= top]), low=step(k, grid[grid <= top], "low"), high=step(k, grid[grid <= top], "high")))
    _, cox, n = cox_stints(d)
    return dict(table=table, cox=cox, cox_sets=n, ends=d.reason.value_counts().to_dict(), races=int(d.session_key.nunique()), series=series)
