"""How much of the finishing order is settled on the grid? Rank correlation by era and circuit."""
import numpy as np
import pandas as pd
from scipy.stats import rankdata

from .competing import ERAS
from .data import benjamini_hochberg, history


def spearman(a, b):
    a, b = rankdata(a), rankdata(b)
    a, b = a - a.mean(), b - b.mean()
    return float(a @ b / np.sqrt((a @ a) * (b @ b)))


def kendall(a, b):
    """Tau-b by pair counting."""
    a, b = np.sign(np.subtract.outer(a, a)), np.sign(np.subtract.outer(b, b))
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum()))


def per_race(first=1980):
    """Rank correlation of grid and finish among classified cars. Pit-lane starters are ranked last on the grid."""
    d = history()
    d = d[(d.season >= first) & d.position.str.isdigit()].copy()
    d["finish"] = d.position.astype(int)
    d["start"] = pd.to_numeric(d.grid.where(d.grid != "PL", 99), errors="coerce")
    rows = []
    for race, g in d.dropna(subset=["start"]).groupby("race", sort=False):
        if len(g) >= 6:
            grid, finish = rankdata(g.start), g.finish.rank().to_numpy()
            rows.append(dict(race=race, season=int(g.season.iloc[0]), circuit=g.circuit.iloc[0], cars=len(g), rho=spearman(grid, finish), tau=kendall(grid, finish), moved=float(np.abs(grid - finish).mean()),
                             pole_won=bool((g.finish[g.start == 1] == 1).any())))
    return pd.DataFrame(rows)


def mean_interval(v, draws=4000, seed=2):
    """Mean with a percentile interval that resamples races."""
    v = np.asarray(v, float)
    boot = v[np.random.default_rng(seed).integers(0, len(v), (draws, len(v)))].mean(1)
    return float(v.mean()), *map(float, np.percentile(boot, [2.5, 97.5]))


def circuit_tests(r, minimum=8, draws=20000, seed=3):
    """Circuit mean minus the average of the same seasons. Two-sided permutation test: circuit labels are shuffled within seasons.

    Season centring stops a circuit used only in processional years from looking difficult.
    """
    r = r.assign(centred=r.rho - r.groupby("season").rho.transform("mean")).sort_values("season", ignore_index=True)
    rng = np.random.default_rng(seed)
    size = r.groupby("season").size().to_numpy()
    keep = [c for c, n in r.circuit.value_counts().items() if n >= minimum]
    member = np.array([(r.circuit == c).to_numpy(float) for c in keep])
    member /= member.sum(1, keepdims=True)
    actual = member @ r.centred.to_numpy()
    extreme = np.zeros(len(keep))
    values = r.centred.to_numpy()
    season = np.repeat(np.arange(len(size)), size)
    for _ in range(draws // 1000):
        order = np.argsort(season + rng.random((1000, len(r))), axis=1)  # a shuffle inside each season
        extreme += (np.abs(values[order] @ member.T) >= np.abs(actual) - 1e-12).sum(0)
    p = (extreme + 1) / (draws // 1000 * 1000 + 1)
    out = []
    for c, a, pv, q in zip(keep, actual, p, benjamini_hochberg(p)):
        g = r[r.circuit == c]
        mean, low, high = mean_interval(g.rho)
        out.append(dict(circuit=c, races=len(g), rho=mean, low=low, high=high, against_season=float(a), places_moved=float(g.moved.mean()), pole_wins=float(g.pole_won.mean()), p=float(pv), q=float(q)))
    return sorted(out, key=lambda v: -v["against_season"])


def study():
    r = per_race()
    era = pd.cut(r.season, [v[0] - 1 for v in ERAS.values()] + [2026], labels=list(ERAS))
    eras = []
    for e in ERAS:
        g = r[era == e]
        rho, tau, moved = mean_interval(g.rho), mean_interval(g.tau), mean_interval(g.moved)
        eras.append(dict(era=e, races=len(g), cars_classified=float(g.cars.mean()), rho=rho[0], low=rho[1], high=rho[2], tau=tau[0], tau_low=tau[1], tau_high=tau[2], places_moved=moved[0], moved_low=moved[1], moved_high=moved[2], pole_wins=float(g.pole_won.mean())))
    recent = r[r.season >= 2006]
    circuits = circuit_tests(recent)
    seasonal = r.groupby("season").rho.mean()
    # Is the circuit ranking repeatable? Correlate circuit means from odd and even seasons.
    c = recent.assign(centred=recent.rho - recent.groupby("season").rho.transform("mean"), odd=recent.season % 2).pivot_table(index="circuit", columns="odd", values="centred", aggfunc=["mean", "size"])
    c = c[(c["size"] >= 4).all(axis=1)]["mean"].dropna()
    return dict(eras=eras, circuits=circuits, circuit_period="2006-2026", tested=len(circuits), significant_after_correction=[v["circuit"] for v in circuits if v["q"] < .05], significant_before=sum(v["p"] < .05 for v in circuits),
                split_half=dict(circuits=len(c), spearman=spearman(c[0], c[1])), races=len(r), series=dict(season=seasonal.index.tolist(), rho=seasonal.to_numpy()))
