"""Can a driver be told from a race? Tests and rules: docs/DRIVER_FINGERPRINT.md

python -m pitwall.fingerprint_study     writes reports/fingerprint_v7.json, about ten minutes on two cores
"""
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .config import REPORTS, THREADS
from .fingerprint import CAR, EXTRA, FEATURES, MEANING, PACE, STYLE, race_table, views, wet_table

LEAST = 3  # races a driver needs among the known ones
GROUPS = dict(all=FEATURES, pace=PACE, style=STYLE, car=CAR)


# ------------------------------------------------------------ representations, all fitted on known races only
class Scale:
    """Fill gaps with the median, then centre and scale by the spread of the known races, limited to four."""

    def fit(self, X, *_):
        self.mid = np.nan_to_num(np.nanmedian(X, 0))
        Z = np.where(np.isfinite(X), X, self.mid)
        self.mean, self.std = Z.mean(0), Z.std(0) + 1e-9
        return self

    def __call__(self, X):
        return np.clip((np.where(np.isfinite(X), X, self.mid) - self.mean) / self.std, -4, 4)


class PCA(Scale):
    def __init__(self, k):
        self.k = k

    def fit(self, X, *_):
        super().fit(X)
        Z = super().__call__(X)
        self.centre = Z.mean(0)
        _, s, v = np.linalg.svd(Z - self.centre, full_matrices=False)
        self.axes, self.size = v[:self.k], s[:self.k] / np.sqrt(len(Z)) + 1e-9
        self.explained = (s ** 2 / (s ** 2).sum())[:self.k]
        return self

    def __call__(self, X):
        return (super().__call__(X) - self.centre) @ self.axes.T / self.size


class LDA(Scale):
    """Directions in which drivers differ most compared with their own scatter from race to race."""

    def fit(self, X, who, *_):
        from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
        super().fit(X)
        who = pd.Series(np.asarray(who))
        some = (who.groupby(who).transform("size") >= LEAST).to_numpy()  # nobody with fewer races can be asked for, and one race has no scatter
        self.model = LinearDiscriminantAnalysis(solver="eigen", shrinkage="auto").fit(super().__call__(X)[some], who[some])
        return self

    def __call__(self, X):
        return self.model.transform(super().__call__(X))


class Net(Scale):
    """A small network with 8 outputs. `siamese` pulls races of one driver together and pushes all others apart, `auto` rebuilds its input. Two seeds."""

    def __init__(self, kind, epochs=150):
        self.kind, self.epochs = kind, epochs

    def fit(self, X, who, *_):
        import torch
        from torch import nn
        torch.set_num_threads(max(1, THREADS))
        super().fit(X)
        Z = torch.tensor(super().__call__(X), dtype=torch.float32)
        label = torch.tensor(pd.factorize(np.asarray(who))[0])
        self.nets = []
        for seed in range(2):
            with torch.random.fork_rng():
                torch.manual_seed(seed)
                net = nn.Sequential(nn.Linear(Z.shape[1], 24), nn.GELU(), nn.Dropout(.2), nn.Linear(24, 8))
                back = nn.Sequential(nn.GELU(), nn.Linear(8, 24), nn.GELU(), nn.Linear(24, Z.shape[1]))
                opt = torch.optim.AdamW([*net.parameters(), *back.parameters()], lr=3e-3, weight_decay=1e-2)
                for _ in range(self.epochs):
                    for i in torch.randperm(len(Z)).split(256):
                        x = Z[i] + .1 * torch.randn_like(Z[i])
                        if self.kind == "auto":
                            loss = ((back(net(x)) - Z[i]) ** 2).mean()
                        else:
                            e = nn.functional.normalize(net(x), dim=1)
                            eye = torch.eye(len(i), dtype=torch.bool)
                            logit = (e @ e.T / .2).masked_fill(eye, -1e9)
                            same = (label[i][:, None] == label[i][None]) & ~eye
                            some = same.any(1)
                            loss = -(logit.log_softmax(1).masked_fill(~same, 0).sum(1)[some] / same.sum(1)[some]).mean()
                        opt.zero_grad()
                        loss.backward()
                        opt.step()
                self.nets.append(net.eval())
        return self

    def __call__(self, X):
        import torch
        Z = torch.tensor(super().__call__(X), dtype=torch.float32)
        with torch.no_grad():
            out = [n(Z) for n in self.nets]
            if self.kind != "auto":
                out = [torch.nn.functional.normalize(v, dim=1) for v in out]
        return torch.cat(out, 1).numpy().astype(float)


METHODS = {"Nearest mean": Scale, "PCA 3": lambda: PCA(3), "PCA 5": lambda: PCA(5), "PCA 8": lambda: PCA(8), "LDA": LDA, "Autoencoder": lambda: Net("auto"), "Siamese": lambda: Net("siamese")}


# ------------------------------------------------------------ asking
def means(Z, names):
    f = pd.DataFrame(Z).groupby(np.asarray(names))
    size = f.size()
    keep = size[size >= LEAST].index
    return f.mean().loc[keep]


def distances(Z, centres):
    return ((Z[:, None] - centres.to_numpy()[None]) ** 2).sum(2)


def ask(t, X, known, asked, make, car=None):
    """Compare the rows `asked` with the means of the rows `known`. Returns one row per car and one per pair of team-mates."""
    known, asked = np.flatnonzero(known), np.flatnonzero(asked)
    if car is None:
        model = make().fit(X[known], t.code.to_numpy()[known])
        centres = means(model(X[known]), t.code.to_numpy()[known])
        D, names = distances(model(X[asked]), centres), list(centres.index)
    else:  # the rule Team only: the car half of the row, against the mean of each driver's former team
        ok = np.isfinite(car).any(1)
        k = known[ok[known]]
        model = Scale().fit(car[k])
        teams = means(model(car[k]), t.team.to_numpy()[k])
        home = t.iloc[known].groupby("code").team.agg(lambda v: v.iloc[-1])
        count = t.iloc[known].groupby("code").size()
        names = [c for c in home.index if count[c] >= LEAST and home[c] in teams.index]
        D = distances(model(car[asked]), teams.loc[[home[c] for c in names]])
    column = {c: i for i, c in enumerate(names)}
    q = t.iloc[asked].reset_index(drop=True)
    cars, pairs = [], []
    for order, g in q.groupby("order"):
        there = [c for c in g.code if c in column]
        cols = [column[c] for c in there]
        for i, code in zip(g.index, g.code):
            if code in column:
                d, own = D[i, cols], D[i, column[code]]
                better, equal = int((d < own - 1e-9).sum()), int((np.abs(d - own) <= 1e-9).sum())  # a tie counts as a guess among the equal ones
                cars.append(dict(order=order, code=code, team=q.team[i], top1=float(better == 0) / equal, top3=float(np.clip((3 - better) / equal, 0, 1)), chance=1 / len(there)))
        for team, two in g.groupby("team"):
            if len(two) == 2 and all(c in column for c in two.code):
                (i, j), (a, b) = two.index, two.code
                gap = D[i, column[b]] + D[j, column[a]] - D[i, column[a]] - D[j, column[b]]
                pairs.append(dict(order=order, team=team, pair="-".join(sorted((a, b))) + "@" + team, right=1. if gap > 1e-9 else .5 if abs(gap) <= 1e-9 else 0.))
    return pd.DataFrame(cars, columns=["order", "code", "team", "top1", "top3", "chance"]), pd.DataFrame(pairs, columns=["order", "team", "pair", "right"])


def splits(t, name, parts=10):
    """(known, asked) masks of one test."""
    races = sorted(t.order.unique())
    if name == "Unseen races":
        for k in range(parts):
            m = t.order.isin(races[k::parts]).to_numpy()
            yield ~m, m
    elif name == "Unseen circuits":
        for c in sorted(t.circuit.unique()):
            m = (t.circuit == c).to_numpy()
            yield ~m, m
    else:
        for y in sorted(t.season.unique())[1:]:
            if y >= 2025:
                yield (t.season < y).to_numpy(), (t.season == y).to_numpy()


def run(t, X, name, make, car=None):
    got = [ask(t, X, k, a, make, car) for k, a in splits(t, name)]
    return pd.concat([g[0] for g in got], ignore_index=True), pd.concat([g[1] for g in got], ignore_index=True)


def moved(t, cars, pairs):
    """Only rows of drivers in a team they had not driven for in an earlier season."""
    first = t.groupby(["code", "team"]).season.min()
    debut = t.groupby("code").season.min()
    new = {(c, team) for (c, team), y in first.items() if y > debut[c] and y >= 2025}
    # From the second season on, the known races include the new team, so only the first one asks for anything.
    fresh = lambda c, team, order: (c, team) in new and order // 100 == first[c, team]
    cars = cars[[fresh(c, m, o) for c, m, o in zip(cars.code, cars.team, cars.order)]]
    pairs = pairs[[any(fresh(c, m, o) for c in p.split("@")[0].split("-")) for p, m, o in zip(pairs.pair, pairs.team, pairs.order)]]
    return cars, pairs


def boot(values, unit, draws=4000, seed=5):
    """95% interval of the mean when whole units (races, pairs or drivers) are resampled."""
    g = pd.DataFrame(dict(v=np.asarray(values, float), u=np.asarray(unit))).groupby("u").v.agg(["sum", "size"]).to_numpy(float)
    pick = np.random.default_rng(seed).integers(0, len(g), (draws, len(g)))
    s = g[pick].sum(1)
    return [float(v) for v in np.percentile(s[:, 0] / s[:, 1], [2.5, 97.5])]


def score(cars, pairs):
    out = {}
    if len(pairs):
        out.update(mate=float(pairs.right.mean()), mate_races=boot(pairs.right, pairs.order), mate_pairs=boot(pairs.right, pairs.pair), meetings=len(pairs), pairs=int(pairs.pair.nunique()))
    if len(cars):
        out.update(top1=float(cars.top1.mean()), top1_races=boot(cars.top1, cars.order), top1_drivers=boot(cars.top1, cars.code), top3=float(cars.top3.mean()), chance=float(cars.chance.mean()), rows=len(cars), drivers=int(cars.code.nunique()), races=int(cars.order.nunique()))
    return out


TESTS = ("Unseen races", "Unseen circuits", "Unseen season", "Team change")


def every_test(t, X, make, car=None):
    late = lambda f: f[f.order >= 202500]
    out = {}
    for name in TESTS[:2]:
        out[name] = [late(f) for f in run(t, X, name, make, car)]
    out[TESTS[2]] = run(t, X, TESTS[2], make, car)
    out[TESTS[3]] = moved(t, *out[TESTS[2]])
    return out


def choose(t, V):
    """Method and view by the team-mate test on 2023 and 2024 only."""
    dev = (t.season <= 2024).to_numpy()
    d, rows = t[dev].reset_index(drop=True), []
    for view in ("field", "mate"):
        X = V[view].to_numpy(float)[dev]
        for m, make in METHODS.items():
            s = [score(*run(d, X, n, make)) for n in TESTS[:2]]
            rows.append(dict(method=m, view=view, races=s[0]["mate"], circuits=s[1]["mate"], mean=(s[0]["mate"] + s[1]["mate"]) / 2, top1=s[0]["top1"]))
            print(rows[-1], flush=True)
    return sorted(rows, key=lambda r: -r["mean"])


# ------------------------------------------------------------ car or driver
def variance(t, columns, draws=400, seed=6):
    """Repeatable variation of every input: what team-mates share against what divides them. Means of a car pair over a season, race noise taken off."""
    rng = np.random.default_rng(seed)
    out = {}
    for c in columns:
        g = t.dropna(subset=[c]).sort_values("code")
        g = g[g.groupby(["order", "team"]).code.transform("size") == 2]
        p = g.groupby(["order", "team"]).agg(season=("season", "first"), a=("code", "first"), b=("code", "last"), x=(c, "first"), y=(c, "last"))
        p = p.reset_index()
        p["key"] = p.season.astype(str) + p.team + p.a + p.b
        p["mean"], p["diff"] = (p.x + p.y) / 2, p.x - p.y
        n = p.groupby("key").order.transform("size")
        p = p[n >= 5]

        def parts(q):
            s = q.groupby("key").agg(season=("season", "first"), m=("mean", "mean"), vm=("mean", "var"), d=("diff", "mean"), vd=("diff", "var"), n=("diff", "size"))
            s["m"] -= s.groupby("season").m.transform("mean")
            driver = max(float((s.d ** 2 - s.vd / s.n).mean()) / 2, 0.)  # Var(a - b) = 2 x driver variance
            free = len(s) / max(len(s) - s.season.nunique(), 1)  # one mean per season was taken off
            car = max(float((s.m ** 2).mean() * free - (s.vm / s.n).mean()) - driver / 2, 0.)
            return car, driver, float(s.vd.mean()) / 2
        car, driver, noise = parts(p)
        blocks = [b for _, b in p.groupby("key")]
        share = []
        for _ in range(draws):
            q = pd.concat([blocks[i].assign(key=str(j)) for j, i in enumerate(rng.integers(0, len(blocks), len(blocks)))])
            a, b, _ = parts(q)
            if a + b:
                share.append(a / (a + b))
        out[c] = dict(car=car, driver=driver, race_to_race=noise, repeats=(car + driver) / (car + driver + noise), car_share=car / (car + driver) if car + driver else None, low=float(np.percentile(share, 2.5)), high=float(np.percentile(share, 97.5)), pairs=len(blocks), meetings=len(p))
    return out


def carry_over(t, V, columns):
    """Season mean of a driver against the season before: same team, new team, and who took over the seat."""
    out = {}
    for view in ("field", "mate"):
        x = V[view].assign(code=t.code, season=t.season, team=t.team)
        m = x.groupby(["season", "team", "code"])[list(columns)].agg("mean")
        n = x.groupby(["season", "team", "code"]).size()
        m = m[n >= 8].reset_index()
        m[list(columns)] -= m.groupby("season")[list(columns)].transform("mean")
        a = m.merge(m.assign(season=m.season + 1), on=["season", "code"], suffixes=("", "_before"))
        seat = m.merge(m.assign(season=m.season + 1), on=["season", "team"], suffixes=("", "_before"))
        seat = seat[seat.code != seat.code_before]
        for name, f in (("same team", a[a.team == a.team_before]), ("new team", a[a.team != a.team_before]), ("other driver, same team", seat)):
            for c in columns:
                g = f.dropna(subset=[c, f"{c}_before"])
                r, rng = np.nan, np.random.default_rng(7)
                if len(g) >= 5:
                    v = g[[c, f"{c}_before"]].to_numpy(float)
                    r = float(np.corrcoef(v.T)[0, 1])
                    b = [np.corrcoef(v[rng.integers(0, len(v), len(v))].T)[0, 1] for _ in range(1000)]
                    out.setdefault(view, {}).setdefault(c, {})[name] = dict(r=r, low=float(np.nanpercentile(b, 2.5)), high=float(np.nanpercentile(b, 97.5)), n=len(v))
    return out


def recognise(t, V):
    """The same nearest mean on the same rows, asked for the team and then for the driver."""
    X, rows = V["field"].to_numpy(float), []
    for known, asked in splits(t, TESTS[0]):
        m = Scale().fit(X[known])
        Z, Q = m(X[known]), m(X[asked])
        q, k = t[asked], t[known]
        for (order), g in q.groupby("order"):
            at = np.flatnonzero((q.order == order).to_numpy())
            season = (k.season == order // 100).to_numpy()  # a team is its car of that year
            for kind, col in (("team", "team"), ("driver", "code")):
                c = means(Z[season], k[col].to_numpy()[season])
                c = c.loc[[v for v in c.index if v in set(g[col])]]
                guess = np.asarray(c.index)[distances(Q[at], c).argmin(1)]
                rows += [dict(order=order, kind=kind, right=float(a == b), chance=1 / len(c), code=who) for a, b, who in zip(guess, g[col], g.code) if b in c.index]
    f = pd.DataFrame(rows)
    f = f[f.order >= 202500]
    return {k: dict(top1=float(g.right.mean()), races=boot(g.right, g.order), chance=float(g.chance.mean()), rows=len(g)) for k, g in f.groupby("kind")}


# ------------------------------------------------------------ what the page shows
def profile(t, before=None, season=None, draws=1000, seed=8):
    """Mean of every input per driver, from races before `before` (season x 100 + round) only, with an interval that resamples races."""
    if before is not None:
        t = t[t.order < before]
    if season is not None:
        t = t[t.season == season]
    t = t.reset_index(drop=True)
    V, rows = views(t, (*FEATURES, *EXTRA)), []
    for code, i in t.groupby("code").indices.items():
        g = t.iloc[i]
        rng = np.random.default_rng(seed)
        pick = rng.integers(0, len(i), (draws, len(i)))
        cell = {}
        for view in ("field", "mate"):
            x = V[view].iloc[i].to_numpy(float)
            with np.errstate(all="ignore"):
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    b = np.nanpercentile(np.nanmean(x[pick], 1), [2.5, 97.5], axis=0)
                    mean = np.nanmean(x, 0)
            n = np.isfinite(x).sum(0)
            cell[view] = {c: dict(mean=float(mean[j]), low=float(b[0, j]), high=float(b[1, j]), races=int(n[j])) for j, c in enumerate(V[view]) if n[j] >= 5}
        rows.append(dict(code=code, driver=g.driver.iloc[-1], team=g.constructor.iloc[-1], teams=g.constructor.drop_duplicates().tolist(), races=len(i), laps=int(g.laps.sum()), chances=int(g.chances.sum()), passes=int(g.passes.sum()), attacks=int(g.attacks.sum()), lost=int(g.lost.sum()), **cell))
    return rows


def likeness(t, V, view="mate", clusters=range(2, 7), draws=200, seed=9):
    """Distance between season fingerprints, PCA picture, and groups with a test of how stable they are."""
    from sklearn.cluster import KMeans
    from sklearn.metrics import adjusted_rand_score, silhouette_score
    X = V[view].to_numpy(float)
    Z = PCA(2).fit(X)
    S = Scale.__call__(Z, X)
    n = t.groupby("code").size()
    codes = sorted(n[n >= 8].index)
    M = np.array([S[(t.code == c).to_numpy()].mean(0) for c in codes])
    raw = np.sqrt(((M[:, None] - M[None]) ** 2).mean(2))
    rng, best = np.random.default_rng(seed), None
    for k in clusters:
        if k >= len(codes):
            break
        label = KMeans(k, n_init=20, random_state=0).fit_predict(M)
        same = []
        for _ in range(draws // 4):  # do the groups survive another draw of races?
            B = np.array([S[rng.choice(np.flatnonzero((t.code == c).to_numpy()), n[c])].mean(0) for c in codes])
            same.append(adjusted_rand_score(label, KMeans(k, n_init=5, random_state=0).fit_predict(B)))
        row = dict(k=k, silhouette=float(silhouette_score(M, label)), stability=float(np.mean(same)), label=label.tolist())
        best = row if best is None or row["silhouette"] > best["silhouette"] else best
    P = (M - Z.centre) @ Z.axes.T / Z.size
    return dict(view=view, codes=codes, distance=np.round(raw, 3).tolist(), picture=np.round(P, 3).tolist(), explained=[float(v) for v in Z.explained], axes=[{c: round(float(w), 3) for c, w in zip(FEATURES, a)} for a in Z.axes], groups=best)


def development(t, V, columns=("pace", "quali", "spread", "start", "pass_rate", "hold_rate")):
    """Change per ten races against the team-mate, inside one season. Interval by resampling races."""
    out = []
    for (season, code, team), i in t.groupby(["season", "code", "team"]).indices.items():
        for c in columns:
            y, x = V["mate"][c].to_numpy(float)[i], t["round"].to_numpy(float)[i]
            ok = np.isfinite(y)
            y, x = y[ok], x[ok]
            if len(y) < 12:
                continue
            slope = lambda k: np.polyfit(x[k], y[k], 1)[0] * 10
            rng = np.random.default_rng(10)
            b = np.percentile([slope(rng.integers(0, len(y), len(y))) for _ in range(500)], [2.5, 97.5])
            out.append(dict(season=int(season), code=code, team=team, feature=c, per_ten=float(slope(slice(None))), low=float(b[0]), high=float(b[1]), races=len(y)))
    return out


def verdict(tests):
    low = lambda n: tests[n]["mate_pairs"][0]
    signal, driver = min(low(TESTS[0]), low(TESTS[1])) > .5, min(low(TESTS[2]), low(TESTS[3])) > .5
    return dict(signal_beside_the_car=bool(signal), belongs_to_the_driver=bool(signal and driver))


def tidy(v):
    if isinstance(v, dict):
        return {str(k): tidy(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [tidy(x) for x in v]
    if isinstance(v, (float, np.floating)):
        return round(float(v), 4) if np.isfinite(v) else None
    return v.item() if isinstance(v, np.generic) else v


def study():
    t = race_table()
    V = views(t)
    print("choosing on 2023 and 2024", flush=True)
    table = choose(t, V)
    best = table[0]
    print("chosen", best, flush=True)
    car, tests, against = V["car"].to_numpy(float), {}, {}
    detail = {}
    for view in ("field", "mate"):
        for m, make in METHODS.items():
            r = every_test(t, V[view].to_numpy(float), make)
            tests[f"{m}, {view}"] = {n: score(*v) for n, v in r.items()}
            if (m, view) == (best["method"], best["view"]):
                detail = r
            print(m, view, {n: (round(s.get("mate", np.nan), 3), round(s.get("top1", np.nan), 3)) for n, s in tests[f"{m}, {view}"].items()}, flush=True)
    team = every_test(t, V["field"].to_numpy(float), None, car)
    tests["Team only"] = {n: score(*v) for n, v in team.items()}
    for n in TESTS:
        both = detail[n][0].merge(team[n][0], on=["order", "code"], suffixes=("", "_team"))
        d = both.top1 - both.top1_team
        against[n] = dict(top1_minus_team_only=float(d.mean()), races=boot(d, both.order), drivers=boot(d, both.code), rows=len(both))
    groups = {}
    for name, cols in GROUPS.items():
        r = every_test(t, V[best["view"]][cols].to_numpy(float), METHODS[best["method"]] if name == "all" or best["method"] in ("Nearest mean", "LDA") else Scale)
        groups[name] = {n: score(*v) for n, v in r.items()}
    pairs = detail[TESTS[0]][1].groupby("pair").right.agg(["mean", "size"]).reset_index()
    main = tests[f"{best['method']}, {best['view']}"]
    wet = wet_table()
    wet_mate = views(wet, ("wet_pace",))["mate"].wet_pace
    out = dict(
        created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), protocol="docs/DRIVER_FINGERPRINT.md", kind="estimated", status="development work: 2025 and 2026 are used seasons",
        data=dict(rows=len(t), races=int(t.order.nunique()), drivers=int(t.code.nunique()), laps=t.attrs["laps"], used_laps=int(t.laps.sum()), wet_rows=len(wet), wet_races=int(wet.order.nunique()), tyre_rows=int(t.tyre_slope.notna().sum())),
        meaning=MEANING, features=dict(pace=PACE, style=STYLE, car=CAR), choice=dict(on="2023 and 2024", table=table, chosen=dict(method=best["method"], view=best["view"])),
        tests=tests, against_team_only=against, groups=groups, verdict=verdict(main), pairs=pairs.rename(columns=dict(mean="right", size="meetings")).to_dict("records"), recognise=recognise(t, V),
        variance=variance(t, [*FEATURES, *EXTRA]), carry_over=carry_over(t, V, FEATURES),
        seasons={str(s): dict(drivers=profile(t, season=s), likeness=likeness(t[t.season == s].reset_index(drop=True), views(t[t.season == s].reset_index(drop=True)))) for s in sorted(t.season.unique())},
        development=development(t, V), wet=[dict(season=r.season, round=r["round"], circuit=r.circuit, code=r.code, laps=r.laps, field=r.wet_pace, mate=m) for (_, r), m in zip(wet.iterrows(), wet_mate)])
    (REPORTS / "fingerprint_v7.json").write_text(json.dumps(tidy(out)))
    return out


if __name__ == "__main__":
    s = study()
    print(json.dumps(tidy(dict(verdict=s["verdict"], against=s["against_team_only"], groups={k: {n: v.get("mate") for n, v in g.items()} for k, g in s["groups"].items()}, recognise=s["recognise"])), indent=1))
    for c, v in s["variance"].items():
        print(f"{c:14} car {v['car_share'] if v['car_share'] is None else round(v['car_share'], 2)} [{v['low']:.2f}, {v['high']:.2f}] pairs {v['pairs']}")
