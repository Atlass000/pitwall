"""Scores the one candidate of docs/LATE_RACE.md. Run once, writes reports/late_race.json."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pitwall.config import REPORTS, load_model
from pitwall.features import FEATURES, dataset
from pitwall.predict import FACTORY, FOLDS, fit_temperature, lift, nll, paired, temper

LEFT = FEATURES.index("laps_left")


def left(d):
    return d["X"][..., LEFT].max(1)


def loss(p, d, last=None):
    v = nll(p, d)
    return float(v.mean() if last is None else v[left(d) <= last].mean())


def main():
    data = dataset()
    dev, before, preds = [d for d in data if d["season"] <= 2024], [], []
    for train, stop in FOLDS:
        model = FACTORY["GRU"]().fit(dev[:train])
        T = fit_temperature(before) if before else 1.
        raw = [model.predict(d)["win"] for d in dev[train:stop]]
        preds += [(temper(p, d["alive"], T), d) for p, d in zip(raw, dev[train:stop])]
        before += list(zip(raw, dev[train:stop]))

    def score(pairs):
        out = dict(races=len(pairs))
        for name, last in (("all laps", None), ("last five laps", 5), ("last forecast", 1)):
            use = [(p, d) for p, d in pairs if last is None or (left(d) <= last).any()]
            new, old = ([loss(f(p, d), d, last) for p, d in use] for f in (lift, lambda p, d: p))
            out[name] = dict(races=len(use), corrected=float(np.mean(new)), network=float(np.mean(old)), difference=paired(new, old))
        return out
    report = {"2024 folds": score(preds)}
    f = report["2024 folds"]
    report["passed"] = bool(f["all laps"]["difference"]["high"] < 0 and f["last five laps"]["difference"]["high"] < 0)
    bundle = load_model("race_frozen.pkl")
    for y in (2025, 2026):
        report[f"{y}, used season"] = score([(temper(bundle["models"]["GRU"].predict(d)["win"], d["alive"], bundle["temperature"]["GRU"]), d) for d in data if d["season"] == y])
    (REPORTS / "late_race.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
