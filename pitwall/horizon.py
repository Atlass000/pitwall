"""What a team WILL do: the chance of a stop within the next laps, and the compound it takes next. Advice lives in planner.py.

A stop counts when the car begins a lap in the pit lane, as in pits.py. Near the end the horizon shrinks: after lap k of n the laps on
which a car can still stop are k+1 to n-1, so with one lap to go the chance is zero whatever the model says.
"""
import numpy as np
import pandas as pd

from .config import THREADS, InputError
from .features import FEATURES, NOMINAL, race_arrays
from .pits import SITUATION, PitModel, PitTable, situation
from .stats.survival import stint_lives
from .strategy import DRY
from .trees import plain

HORIZONS = (1, 2, 3, 5, 10)
REACH = max(HORIZONS)
I = {n: i for i, n in enumerate(FEATURES)}
S = {n: i for i, n in enumerate(SITUATION)}


def answers(d, laps, drop_processions=False):
    """[cut, car, REACH]: 1 where the car stops at the end of its j-th next lap, 0 where it does not, NaN where a retirement hides the answer.

    `drop_processions` hides laps on which nearly the whole field left the pit lane together: restarts, or the safety car leading it through."""
    end, _, out = race_arrays(laps, d["numbers"])
    m, last = len(end), end.shape[1] - 1
    seen = np.isfinite(end)
    final = np.where(seen.any(1), last - np.argmax(seen[:, ::-1], 1), 0)
    if drop_processions:
        out = np.where(out.sum(0) >= .95 * np.maximum(seen.sum(0), 1), np.nan, out.astype(float))
    y = np.full((len(d["X"]), m, REACH), np.nan)
    for t, cut in enumerate(d["cut"]):
        known = seen & (end <= cut)
        done = np.where(known.any(1), last - np.argmax(known[:, ::-1], 1), 0)
        for j in range(1, REACH + 1):
            lap = done + j
            stopped = np.where(lap + 1 <= last, out[np.arange(m), np.minimum(lap + 1, last)].astype(float), 0.)
            # After the flag nobody stops, so a finisher's empty laps are a no. A retired car's empty laps are unknown.
            y[t, :, j - 1] = np.where((lap < final) | (stopped > 0), stopped, np.where(d["dnf"], np.nan, 0.))
    return y


def within(y, horizons=HORIZONS, retired_as_no=False):
    """Turn answers per lap into 'stopped within H laps'. A stop before the retirement still counts as a yes."""
    out = []
    for h in horizons:
        part = y[..., :h]
        yes = np.nansum(part, -1) > 0
        out.append(np.where(yes, 1., np.where(np.isnan(part).any(-1) & (not retired_as_no), np.nan, 0.)))
    return np.stack(out, -1)


def room(d):
    """Laps on which a stop is still possible, per cut."""
    return np.maximum(d["X"][:, 0, I["laps_left"]].astype(int) - 1, 0)


def chain(d, chance):
    """1 - (chance of no stop on any of the next laps). `chance` has one column per lap ahead."""
    open_ = np.arange(1, REACH + 1) <= room(d)[:, None, None]
    stay = np.cumprod(1 - np.where(open_ & d["alive"][..., None], chance, 0), -1)
    return 1 - stay[..., [h - 1 for h in HORIZONS]]


def ahead(x, j, total):
    """The V6 inputs moved j laps on. Tyres age and laps run out. Whether others have just stopped is unknown then, so it is set to no."""
    x = x.copy()
    x[..., S["age"]] += j
    x[..., S["left"]] = np.maximum(x[..., S["left"]] - j, 0)
    x[..., S["age_share"]] += j / total
    x[..., S["progress"]] = np.minimum(x[..., S["progress"]] + j / total, 1)
    if j:
        x[..., [S[n] for n in ("field", "onset", "ahead", "behind", "mate")]] = 0
    return x


def length(d):
    return d.get("total") or NOMINAL[d["circuit"]]


class TableChained:
    def fit(self, races, _=None):
        self.table = PitTable().fit(races)
        return self

    def predict(self, d):
        X, total, parts = d["X"], length(d), []
        for j in range(REACH):
            x = X.copy()
            x[..., I["since_stop"]] += j
            x[..., I["progress"]] = np.minimum(x[..., I["progress"]] + j / total, 1)
            parts.append(self.table.rate[self.table.cell(x)])
        return chain(d, np.stack(parts, -1))


class TableDirect:
    """One smoothed table per horizon. Laps left replaces race share close to the flag."""

    def cell(self, d):
        X = d["X"]
        left = X[..., I["laps_left"]]
        stage = np.where(left <= 12, 5 + np.minimum(left // 4, 2), np.minimum(X[..., I["progress"]] * 5, 4)).astype(int)
        return np.minimum(X[..., I["since_stop"]] // 5, 8).astype(int), stage, X[..., I["neutral"]].astype(int)

    def fit(self, races, y, weight=40):
        n, hit = np.zeros((8 + 1, 8, 2, len(HORIZONS))), np.zeros((8 + 1, 8, 2, len(HORIZONS)))
        for d, a in zip(races, y):
            w, c = within(a), self.cell(d)
            for h in range(len(HORIZONS)):
                m = np.isfinite(w[..., h]) & d["alive"] & (room(d) > 0)[:, None]
                np.add.at(n[..., h], tuple(k[m] for k in c), 1)
                np.add.at(hit[..., h], tuple(k[m] for k in c), w[..., h][m])
        mean = hit.sum((0, 1, 2)) / n.sum((0, 1, 2))
        self.rate = (hit + weight * mean) / (n + weight)
        return self

    def predict(self, d):
        p = np.maximum.accumulate(self.rate[self.cell(d)], -1)
        return np.where(d["alive"][..., None] & (room(d) > 0)[:, None, None], p, 0)


class TreesChained:
    """The V6 one-lap model, asked again for every later lap."""

    def fit(self, races, _=None):
        self.model = PitModel().fit(races)
        return self

    def predict(self, d):
        x, total = situation(d), length(d)
        ask = lambda z: self.model.model.predict_proba(z.reshape(-1, z.shape[-1]))[:, 1].reshape(z.shape[:2])
        return chain(d, np.stack([ask(ahead(x, j, total)) for j in range(REACH)], -1))


def trees(x, y, w):
    from lightgbm import LGBMClassifier
    return plain(LGBMClassifier(num_leaves=7, n_estimators=250, learning_rate=.03, min_child_samples=200, subsample=.7, subsample_freq=1, colsample_bytree=.6, reg_lambda=20,
                          verbose=-1, n_jobs=THREADS, random_state=0, deterministic=True, force_row_wise=True).fit(x, y, sample_weight=w))


class Hazard:
    """One model for every lap ahead: the chance of a stop on lap j given none before. The horizons then agree with each other,
    and a car that retires simply leaves the count from that lap on."""

    def rows(self, x, j, total):
        # The situation stays as seen at the cut. Only what is certain to change is moved: tyre age and laps left.
        return np.concatenate([x, np.full((*x.shape[:-1], 1), j), x[..., [S["age"]]] + j, np.maximum(x[..., [S["left"]]] - j, 0)], -1)

    def fit(self, races, y):
        X, Y, W = [], [], []
        for d, a in zip(races, y):
            x, total, risk = situation(d), length(d), d["alive"].copy()
            part = []
            for j in range(REACH):
                m = risk & np.isfinite(a[..., j]) & (j + 1 <= room(d))[:, None]
                part.append((self.rows(x, j, total)[m], a[..., j][m]))
                risk &= a[..., j] == 0
            n = sum(len(b) for _, b in part)
            X += [p[0].astype("f4") for p in part]
            Y += [p[1] for p in part]
            W.append(np.full(n, 1000 / max(n, 1)))
        self.model = trees(np.concatenate(X), np.concatenate(Y), np.concatenate(W))
        return self

    def predict(self, d):
        x, total = situation(d), length(d)
        ask = lambda z: self.model.predict_proba(z.reshape(-1, z.shape[-1]))[:, 1].reshape(z.shape[:2])
        return chain(d, np.stack([ask(self.rows(x, j, total)) for j in range(REACH)], -1))


class Direct:
    """One model per horizon. Forced upwards afterwards, because within 5 laps cannot be less likely than within 3."""

    def fit(self, races, y):
        self.models = []
        for h in range(len(HORIZONS)):
            X, Y, W = [], [], []
            for d, a in zip(races, y):
                w = within(a)[..., h]
                m = np.isfinite(w) & d["alive"] & (room(d) > 0)[:, None]
                X.append(situation(d)[m])
                Y.append(w[m])
                W.append(np.full(m.sum(), 1000 / max(m.sum(), 1)))
            self.models.append(trees(np.concatenate(X), np.concatenate(Y), np.concatenate(W)))
        return self

    def predict(self, d):
        x = situation(d)
        p = np.stack([m.predict_proba(x.reshape(-1, x.shape[-1]))[:, 1].reshape(x.shape[:2]) for m in self.models], -1)
        return np.where(d["alive"][..., None] & (room(d) > 0)[:, None, None], np.maximum.accumulate(p, -1), 0)


CANDIDATES = dict(table_chained=TableChained, table_per_horizon=TableDirect, v6_trees_chained=TreesChained, hazard_trees=Hazard, trees_per_horizon=Direct)  # simple to complex


def at_distance(d, lap, total):
    """The race up to one lap, with the length known at that lap."""
    X = d["X"][:lap].copy()
    k = np.arange(1, lap + 1)[:, None]
    X[..., I["laps_left"]], X[..., I["progress"]] = np.maximum(total - k, 0), np.minimum(k / total, 1)
    return dict(d, X=X, alive=d["alive"][:lap], total=total)


# ---------------------------------------------------------------- the next compound
def changes():
    """One row per change from one dry set to another in 2025 and 2026, with what was known at the stop."""
    from .etl import load
    from .features import scheduled
    d = stint_lives()
    races = load("races").dropna(subset=["session_key"]).astype({"session_key": "int64"})
    total = {r.session_key: scheduled(r.circuit, getattr(r, "planned", None)) for r in races.itertuples()}
    raw = load("stints")
    used = {k: g.sort_values("stint_number")[["lap_start", "compound"]] for k, g in raw.groupby(["session_key", "driver_number"])}
    d = d[d.ended & d.next.isin(DRY)].copy()
    d["left"] = d.session_key.map(total) - d.lap_end
    d["share_left"] = d.left / d.session_key.map(total)
    names = [set(used[(k, n)].compound[used[(k, n)].lap_start <= lap]) for k, n, lap in zip(d.session_key, d.driver_number, d.lap_end)]
    d["must"] = [len(s & set(DRY)) < 2 and s <= set(DRY) for s in names]  # the two-compound rule still asks for a change
    return d.sort_values(["season", "round", "driver_number", "lap_end"], ignore_index=True)


def share_bin(share):
    return np.digitize(share, [.25, .45, .65])


class MostCommon:
    def fit(self, c):
        self.p = np.array([(c.next == k).sum() + 1. for k in DRY])
        self.p /= self.p.sum()
        return self

    def predict(self, c):
        return np.tile(self.p, (len(c), 1))


class OtherCommon(MostCommon):
    """A different dry compound than before. The chance of repeating is the share of repeats so far."""

    def fit(self, c):
        super().fit(c)
        self.repeat = ((c.next == c.compound).sum() + 1) / (len(c) + 3)
        return self

    def predict(self, c):
        now = np.array([DRY.index(k) for k in c.compound])
        p = np.tile(self.p, (len(c), 1))
        p[np.arange(len(c)), now] = 0
        p *= (1 - self.repeat) / p.sum(1, keepdims=True)
        p[np.arange(len(c)), now] = self.repeat
        return p


class Counts:
    """Counts by present compound, whether the rule still asks for a change, and share of the race left. Thin cells lean on the compound alone."""

    def fit(self, c, weight=12):
        self.base = OtherCommon().fit(c)
        self.n = np.zeros((3, 2, 4, 3))
        for a, must, s, b in zip(c.compound, c.must, share_bin(c.share_left), c.next):
            self.n[DRY.index(a), int(must), s, DRY.index(b)] += 1
        self.weight = weight
        return self

    def predict(self, c):
        base = self.base.predict(c)
        n = self.n[[DRY.index(a) for a in c.compound], c.must.astype(int).to_numpy(), share_bin(c.share_left)]
        return (n + self.weight * base) / (n.sum(1, keepdims=True) + self.weight)


class Logistic:
    def inputs(self, c):
        k = np.column_stack([c.compound == n for n in DRY]).astype(float)
        s = c.share_left.to_numpy(float)[:, None]
        return np.hstack([k, k * s, s, s ** 2, c.must.to_numpy(float)[:, None], (c.reason == "stop under caution").to_numpy(float)[:, None]])

    def fit(self, c):
        from sklearn.linear_model import LogisticRegression
        self.model = LogisticRegression(C=1., max_iter=2000).fit(self.inputs(c), c.next)
        return self

    def predict(self, c):
        p = np.full((len(c), 3), 1e-3)
        p[:, [DRY.index(k) for k in self.model.classes_]] = self.model.predict_proba(self.inputs(c))
        return p / p.sum(1, keepdims=True)


COMPOUNDS = dict(most_common=MostCommon, other_common=OtherCommon, counts=Counts, logistic=Logistic)


def next_compound(c, season, round_, tyre, share_left, must, caution, model="counts"):
    """Chances for the next dry set, learned from stops of earlier races only."""
    past = c[(c.season < season) | ((c.season == season) & (c["round"] < round_))]
    if len(past) < 100:
        raise InputError("Too few earlier stops with a tyre record to say which compound comes next.")
    row = pd.DataFrame([dict(compound=tyre, share_left=share_left, must=must, reason="stop under caution" if caution else "green stop")])
    return dict(zip(DRY, map(float, COMPOUNDS[model]().fit(past).predict(row)[0]))), len(past)
