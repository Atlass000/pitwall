"""Next-lap pit probability. A smoothed rate table by tyre age, race fraction and caution state.

The GRU pit head scored worse than this table on the 2024 folds and on 2025 and 2026, so the table is used.
"""
import json

import numpy as np

from .config import REPORTS
from .features import FEATURES
from .predict import paired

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
