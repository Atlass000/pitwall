"""Mixed-effects tyre wear: one model for all races against the separate robust fits in strategy.py."""
import warnings

import numpy as np
import pandas as pd

from ..strategy import DRY, FIRST, MAX_AGE, fit_wear, lap_table, with_tyres
from .data import race_bootstrap

TERMS = ("trend", "soft_offset", "hard_offset", "soft_wear", "medium_wear", "hard_wear")
MIN_LAPS = 60


def wear_laps():
    """Clean dry laps, lap time in percent of the race median, one row per lap."""
    t = with_tyres(lap_table())
    d = t[t.clean & t.compound.isin(DRY)].copy()
    d = d[d.groupby("session_key").lap_duration.transform("size") >= 150]
    d["y"] = 100 * (d.lap_duration / d.groupby("session_key").lap_duration.transform("median") - 1)
    d["lap"] = d.lap_number.astype(float)
    d["age"] = d.age.clip(0, MAX_AGE).astype(float)
    for c in DRY:
        d[c] = (d.compound == c).astype(float)
        d["wear_" + c] = d[c] * d.age
    return t, d


def profile_mixed(y, X, Z, race, car, maxiter=200):
    """Linear mixed model with race random effects and driver-in-race intercepts, by statsmodels MixedLM (REML).

    y = X b + Z u_race + v_car + e,  u ~ N(0, diag D),  v ~ N(0, s2),  e ~ N(0, sigma2).
    Random effects are independent, so their variances enter as variance components.
    """
    from statsmodels.regression.mixed_linear_model import MixedLM, VCSpec
    groups = np.unique(race)
    names, columns, matrices = [], [], []
    for j in range(Z.shape[1]):
        names.append(f"race_{j}")
        matrices.append([Z[race == g][:, [j]] for g in groups])
        columns.append([[f"race_{j}"] for _ in groups])
    names.append("car")
    cars = [np.unique(car[race == g]) for g in groups]
    matrices.append([(car[race == g][:, None] == c[None]).astype(float) for g, c in zip(groups, cars)])
    columns.append([[str(v) for v in c] for c in cars])
    order = np.concatenate([np.flatnonzero(race == g) for g in groups])
    model = MixedLM(y[order], X[order], race[order], exog_vc=VCSpec(names, columns, matrices))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fit = model.fit(reml=True, method=["lbfgs", "powell"], maxiter=maxiter)
    return fit, names


def blup(y, X, Z, race, car, beta, tau2, car2, s2):
    """Race effects and their prediction variance given the fixed effects and variances (conditional on both)."""
    out = {}
    for g in np.unique(race):
        k = race == g
        W = (car[k][:, None] == np.unique(car[k])[None]).astype(float)
        A = np.column_stack([Z[k], W])
        precision = A.T @ A / s2 + np.diag(np.r_[1 / np.maximum(tau2, 1e-12), np.full(W.shape[1], 1 / max(car2, 1e-12))])
        cov = np.linalg.inv(precision)
        u = cov @ A.T @ (y[k] - X[k] @ beta) / s2
        q = Z.shape[1]
        out[g] = (u[:q], cov[:q, :q])
    return out


def design(d):
    X = np.column_stack([np.ones(len(d)), d.lap - 30, d.SOFT, d.HARD, *[d["wear_" + c] for c in DRY]])
    Z = np.column_stack([np.ones(len(d)), (d.lap - 30) / 10, d.SOFT, d.HARD, *[d["wear_" + c] / 10 for c in DRY]])  # scaled so all variances are of similar size
    return X, Z


UNIT = np.array([1, 10, 1, 1, 10, 10, 10.])


def study(draws=1000):
    t, d = wear_laps()
    seasons = {}
    race_rows = []
    for season in (2025, 2026):
        s = d[d.season == season]
        X, Z = design(s)
        race, car = s.session_key.to_numpy(), s.driver_number.to_numpy()
        fit, names = profile_mixed(s.y.to_numpy(), X, Z, race, car)
        beta, cov = np.asarray(fit.fe_params), np.asarray(fit.cov_params())[:7, :7]
        tau2, s2 = np.asarray(fit.vcomp), float(fit.scale)
        se = np.sqrt(np.diag(cov))
        effects = blup(s.y.to_numpy(), X, Z, race, car, beta, tau2[:7], tau2[7], s2)
        e = s.y.to_numpy() - X @ beta
        separate = {k: fit_wear(g, strength=FIRST) for k, g in t[t.season == season].groupby("session_key")}
        separate = {k: v for k, v in separate.items() if v}
        rows = []
        for i, term in enumerate(TERMS):
            need = {"soft_offset": ("SOFT", "MEDIUM"), "hard_offset": ("HARD", "MEDIUM"), "soft_wear": ("SOFT",), "medium_wear": ("MEDIUM",), "hard_wear": ("HARD",)}.get(term, ())
            good = [k for k, v in separate.items() if all(v["laps"][c] >= MIN_LAPS for c in need)]
            values = np.array([separate[k]["beta"][i] for k in good])
            low, high = race_bootstrap(pd.DataFrame(dict(race=good, v=values)), "race", lambda f: f.v.median(), draws)
            rows.append(dict(term=term, unit="% of lap time" if "offset" in term else "% of lap time per lap", mixed=float(beta[i + 1]), low=float(beta[i + 1] - 1.96 * se[i + 1]), high=float(beta[i + 1] + 1.96 * se[i + 1]),
                             between_race_sd=float(np.sqrt(tau2[i + 1]) / UNIT[i + 1]), separate_median=float(np.median(values)), separate_low=float(low), separate_high=float(high), races=len(good)))
            if "wear" in term or term == "trend":
                for k in good:
                    u, c = effects[k]
                    m, v = beta[i + 1] + u[i + 1] / UNIT[i + 1], np.sqrt(c[i + 1, i + 1]) / UNIT[i + 1]
                    race_rows.append(dict(season=season, race=int(k), circuit=s.circuit[s.session_key == k].iloc[0], term=term, mixed=float(m), mixed_se=float(v), separate=float(separate[k]["beta"][i]), separate_se=float(separate[k]["se"][i]), laps=int(separate[k]["laps"].get(term.split("_")[0].upper(), 0))))
        resid = e.copy()
        for k, (u, _) in effects.items():
            resid[race == k] -= Z[race == k] @ u
        r = s.assign(r=resid - pd.Series(resid).groupby([race, car]).transform("mean").to_numpy()).sort_values(["session_key", "driver_number", "lap_number"])
        prior = r.groupby(["session_key", "driver_number"])[["r", "lap_number"]].shift()
        pair = r.lap_number - prior.lap_number == 1
        seasons[str(season)] = dict(laps=len(s), races=int(s.session_key.nunique()), converged=bool(fit.converged), terms=rows, residual_sd=float(np.sqrt(s2)), driver_in_race_sd=float(np.sqrt(tau2[7])),
                                    share_between_drivers=float(tau2[7] / (tau2[7] + s2)), lag1_residual_correlation=float(np.corrcoef(r.r[pair], prior.r[pair])[0, 1]))
    r = pd.DataFrame(race_rows)
    wear = r[r.term.str.contains("wear")]
    agree = {}
    for term, g in r.groupby("term"):
        agree[term] = dict(n=len(g), spread_separate=float(g.separate.std()), spread_mixed=float(g.mixed.std()), correlation=float(np.corrcoef(g.mixed, g.separate)[0, 1]),
                           mean_absolute_gap=float((g.mixed - g.separate).abs().mean()), negative_separate=int((g.separate < 0).sum()), negative_mixed=int((g.mixed < 0).sum()),
                           intervals_overlap=float(((g.mixed - g.separate).abs() <= 1.96 * (g.mixed_se + g.separate_se)).mean()))
    return dict(seasons=seasons, per_race=agree, holdout=holdout(d), series=wear.drop(columns=["race"]).to_dict("list"))


def holdout(d, draws=1000):
    """Which per-race wear is more useful? Fit on each race's stints from half of its cars, predict the other half.

    The score is the error of the within-stint change (lap time minus the stint's own mean), so driver pace cancels.
    """
    rows = []
    for season in (2025, 2026):
        s = d[d.season == season].copy()
        s["half"] = s.groupby("session_key").driver_number.transform(lambda v: pd.factorize(v, sort=True)[0] % 2)
        for half in (0, 1):
            a, b = s[s.half == half], s[s.half != half]
            X, Z = design(a)
            fit, _ = profile_mixed(a.y.to_numpy(), X, Z, a.session_key.to_numpy(), a.driver_number.to_numpy())
            beta, tau2 = np.asarray(fit.fe_params), np.asarray(fit.vcomp)
            effects = blup(a.y.to_numpy(), X, Z, a.session_key.to_numpy(), a.driver_number.to_numpy(), beta, tau2[:7], tau2[7], float(fit.scale))
            for key, g in b.groupby("session_key"):
                if key not in effects:
                    continue
                XB, ZB = design(g)
                own = fit_wear(a[a.session_key == key], strength=FIRST)
                if own is None:
                    continue
                own = np.r_[0, own["beta"]]
                stint = [g.driver_number, g.stint]
                inside = lambda v: v - pd.Series(np.asarray(v), index=g.index).groupby(stint).transform("mean").to_numpy()
                y = inside(g.y.to_numpy())
                for name, guess in (("flat", np.zeros(len(g))), ("pooled", XB @ beta), ("mixed", XB @ beta + ZB @ effects[key][0]), ("separate", XB @ own)):
                    rows.append((key, name, float(np.abs(y - inside(guess)).mean()), len(g)))
    r = pd.DataFrame(rows, columns=["race", "model", "mae", "laps"]).groupby(["race", "model"]).mae.mean().unstack()
    low, high = race_bootstrap(r.reset_index(), "race", lambda f: [(f.mixed - f.separate).mean(), (f.mixed - f.flat).mean()], draws)
    return dict(unit="% of lap time, mean absolute error inside stints", races=len(r), **{k: float(r[k].mean()) for k in ("flat", "pooled", "mixed", "separate")},
                mixed_minus_separate=dict(value=float((r.mixed - r.separate).mean()), low=float(low[0]), high=float(high[0])), mixed_minus_flat=dict(value=float((r.mixed - r.flat).mean()), low=float(low[1]), high=float(high[1])))
