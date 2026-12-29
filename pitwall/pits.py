"""Next-lap pit probability.

PitTable   a smoothed rate table by tyre age, race fraction and caution state. It beat the GRU's pit output in V5.
PitModel   small boosted trees that also see who around the car has just stopped. It beat the table on the 2024 folds, so V6 uses it.
"""
import json

import numpy as np

from .config import REPORTS, THREADS
from .features import FEATURES, NOMINAL
from .predict import FOLDS, paired
from .trees import plain

I = {n: i for i, n in enumerate(FEATURES)}


class PitTable:
    def cell(self, X):
        return (np.minimum(X[..., I["since_stop"]] // 5, 8).astype(int), np.minimum(X[..., I["progress"]] * 5, 4).astype(int),
                X[..., I["neutral"]].astype(int))

    def fit(self, races, weight=40):
        mean = np.mean([np.nanmean(d["pit_next"]) for d in races])
        n, hit = np.full((9, 5, 2), float(weight)), np.full((9, 5, 2), weight * mean)
        for d in races:
            m = np.isfinite(d["pit_next"]) & d["alive"]
            k = tuple(c[m] for c in self.cell(d["X"]))
            np.add.at(n, k, 1)
            np.add.at(hit, k, d["pit_next"][m])
        self.rate = hit / n
        return self

    def predict(self, d):
        return np.where(d["alive"], self.rate[self.cell(d["X"])], 0)


SITUATION = ("age", "left", "age_share", "gap_behind", "gap_ahead", "field", "progress", "pace3", "neutral", "onset", "ahead", "behind", "mate", "stops", "unstopped", "stops_vs_field", "pos")


def situation(d):
    """Inputs [cut, car, SITUATION]. 'Recent' means a stop that became visible within the last two cuts."""
    X = d["X"]
    T, m, _ = X.shape
    f = {n: X[..., I[n]].astype(float) for n in FEATURES}
    before = np.vstack([np.zeros((min(2, T), m)), f["stops"][:-2]])[:T]
    recent = ((f["stops"] > before) & d["alive"]).astype(float)
    order = np.argsort(np.where(d["alive"], f["pos"], 99), 1, kind="stable")
    line = np.take_along_axis(recent, order, 1)
    ahead, behind = np.zeros((T, m)), np.zeros((T, m))
    np.put_along_axis(ahead, order, np.hstack([np.zeros((T, 1)), line[:, :-1]]), 1)
    np.put_along_axis(behind, order, np.hstack([line[:, 1:], np.zeros((T, 1))]), 1)
    teams = np.asarray(d["teams"])
    mate = np.zeros((T, m))
    for i in range(m):
        other = np.flatnonzero((teams == teams[i]) & (np.arange(m) != i))
        if len(other):
            mate[:, i] = recent[:, other[0]]
    share = recent.sum(1, keepdims=True) / np.maximum(d["alive"].sum(1, keepdims=True), 1)
    neutral = f["neutral"]
    onset = np.vstack([neutral[:1], np.maximum(neutral[1:] - neutral[:-1], 0)])
    part = dict(age=f["since_stop"], left=f["laps_left"], age_share=f["since_stop"] / (d.get("total") or NOMINAL[d["circuit"]]), field=np.broadcast_to(share, (T, m)), onset=onset, ahead=ahead, behind=behind, mate=mate, unstopped=(f["stops"] == 0) * 1.)
    return np.stack([part.get(n, f.get(n)) for n in SITUATION], -1)


class PitModel:
    def fit(self, races):
        from lightgbm import LGBMClassifier
        x, y, w = [], [], []
        for d in races:
            m = np.isfinite(d["pit_next"]) & d["alive"]
            x.append(situation(d)[m])
            y.append(d["pit_next"][m])
            w.append(np.full(m.sum(), 1000 / m.sum()))
        self.model = plain(LGBMClassifier(num_leaves=7, n_estimators=250, learning_rate=.03, min_child_samples=200, subsample=.7, subsample_freq=1, colsample_bytree=.6, reg_lambda=20,
                                    verbose=-1, n_jobs=THREADS, random_state=0, deterministic=True, force_row_wise=True).fit(np.concatenate(x), np.concatenate(y), sample_weight=np.concatenate(w)))
        return self

    def predict(self, d):
        x = situation(d)
        return np.where(d["alive"], self.model.predict_proba(x.reshape(-1, x.shape[-1]))[:, 1].reshape(x.shape[:2]), 0)


def log_loss(d, p):
    """Mean over the car-laps of one race."""
    m = np.isfinite(d["pit_next"]) & d["alive"]
    y, q = d["pit_next"][m], np.clip(p[m], 1e-4, .999)
    return float(-(y * np.log(q) + (1 - y) * np.log(1 - q)).mean())


def study_v6(data):
    """Settings were chosen on the 2024 folds. 2025 and 2026 had already been used as tests in V5, so their scores are development scores."""
    dev = [d for d in data if d["season"] <= 2024]
    blocks = {"2024 folds, used for model choice": [(dev[:a], dev[a:b]) for a, b in FOLDS]}
    blocks |= {f"{y}, a season V5 had already scored": [(dev, [d for d in data if d["season"] == y])] for y in (2025, 2026)}
    out = {}
    for name, parts in blocks.items():
        a, b = [], []
        for past, held in parts:
            table, model = PitTable().fit(past), PitModel().fit(past)
            a += [log_loss(d, table.predict(d)) for d in held]
            b += [log_loss(d, model.predict(d)) for d in held]
        out[name] = dict(table=float(np.mean(a)), model=float(np.mean(b)), model_vs_table=paired(b, a))
    (REPORTS / "pit_model_v6.json").write_text(json.dumps(out, indent=1))
    return out


def pit_scores(d, table, gru):
    """Race mean log loss: (network, table)."""
    m = np.isfinite(d["pit_next"]) & d["alive"]
    y = d["pit_next"][m]
    return [float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()) for p in (np.clip(gru[m], 1e-4, .999), np.clip(table[m], 1e-4, .999))]


def study(data, table, gru):
    from sklearn.metrics import average_precision_score
    out = {}
    for season in (2025, 2026):
        loss, truth, pt, pg = [], [], [], []
        for d in (d for d in data if d["season"] == season):
            m = np.isfinite(d["pit_next"]) & d["alive"]
            y, a, b = d["pit_next"][m], table.predict(d)[m], np.clip(gru.predict(d)["pit"][m], 1e-4, .999)
            loss.append([-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean() for p in (b, a)])
            truth.append(y)
            pt.append(a)
            pg.append(b)
        loss, y = np.array(loss), np.concatenate(truth)
        out[str(season)] = dict(rate=float(y.mean()), gru_logloss=float(loss[:, 0].mean()), table_logloss=float(loss[:, 1].mean()), gru_vs_table=paired(loss[:, 0], loss[:, 1]),
                                gru_ap=float(average_precision_score(y, np.concatenate(pg))), table_ap=float(average_precision_score(y, np.concatenate(pt))))
    (REPORTS / "pit_model.json").write_text(json.dumps(out, indent=1))
    return out
