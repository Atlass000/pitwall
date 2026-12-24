"""Write out-of-sample race forecasts for the API. 2023 gets none: it only ever served as training data."""
import json
import sys

import numpy as np
import pandas as pd

from .config import FORECASTS, REPORTS, STORE, forecasts_current, load_model
from .features import dataset
from .pits import PitModel, PitTable, pit_scores, study_v6
from .pits import study as pit_study
from .predict import FACTORY, FOLDS, apply_temperature, fit_temperature, paired, race_scores, temper


def coherent(p, win):
    """A win is a podium and a podium is a top ten. The network's heads are separate, so enforce it for display."""
    podium = np.maximum(p["podium"], win)
    return podium, np.maximum(p["points"], podium)


def rows(d, p, T, b, base_T, stop, source):
    win, ref = temper(p["win"], d["alive"], T), temper(b["win"], d["alive"], base_T)
    podium, points = coherent(p, win)
    t, m = d["alive"].shape
    return pd.DataFrame(dict(season=d["season"], round=d["round"], lap=np.repeat(np.arange(1, t + 1), m), code=np.tile(d["codes"], t),
                             order=d["order"].ravel(), alive=d["alive"].ravel(), gap=d["X"][..., 1].ravel().round(3), win=win.ravel().round(5),
                             podium=podium.ravel().round(5), points=points.ravel().round(5), position=p["position"].ravel().round(2),
                             baseline_win=ref.ravel().round(5), pit=stop.ravel().round(5), cut_s=np.repeat(d["cut"], m).round(1), model=source))


def main():
    data = dataset()
    bundle = load_model("race_frozen.pkl")
    name, T = bundle["chosen"], bundle["temperature"]
    dev = [d for d in data if d["season"] <= 2024]
    out, seen = [], {m: [] for m in FACTORY}
    nested, pit_dev = {m: [] for m in FACTORY}, []
    for train, stop in FOLDS:  # temperature for each fold comes from earlier folds only
        past, held = dev[:train], dev[train:stop]
        fit = {m: FACTORY[m]().fit(past) for m in FACTORY}
        preds = {m: [f.predict(d) for d in held] for m, f in fit.items()}
        temps = {m: fit_temperature(seen[m]) if seen[m] else 1. for m in FACTORY}
        pit, stopping = PitTable().fit(past), PitModel().fit(past)
        for m in FACTORY:
            nested[m] += [race_scores(p, d)["nll"] for p, d in zip(apply_temperature(preds[m], held, temps[m]), held)]
            seen[m] += [(p["win"], d) for p, d in zip(preds[m], held)]
        pit_dev += [pit_scores(d, pit.predict(d), preds["GRU"][i]["pit"]) for i, d in enumerate(held)]
        out += [rows(d, preds[name][i], temps[name], preds["RankGap"][i], temps["RankGap"], stopping.predict(d), f"{name}, trained on the {train} races before this block")
                for i, d in enumerate(held)]
    report = {m: dict(nll=float(np.mean(v)), vs_baseline=paired(v, nested["RankGap"])) for m, v in nested.items()}
    a = np.array(pit_dev)
    report["pit"] = dict(gru=float(a[:, 0].mean()), table=float(a[:, 1].mean()), gru_vs_table=paired(a[:, 0], a[:, 1]))
    (REPORTS / "nested_2024.json").write_text(json.dumps(report, indent=1))
    pit, stopping = PitTable().fit(dev), PitModel().fit(dev)
    model, base = bundle["models"][name], bundle["models"]["RankGap"]
    out += [rows(d, model.predict(d), T[name], base.predict(d), T["RankGap"], stopping.predict(d), f"{name}, trained on 2023-2024") for d in data if d["season"] >= 2025]
    frame = pd.concat(out, ignore_index=True)
    (STORE / "published").mkdir(parents=True, exist_ok=True)
    frame.to_parquet(STORE / "published" / "forecasts.parquet", compression="zstd", index=False)
    (STORE / "published" / "version.txt").write_text(FORECASTS)
    print(len(frame), "forecast rows")
    print(json.dumps(report, indent=1))
    pit_study(data, pit, bundle["models"]["GRU"])
    study_v6(data)


if __name__ == "__main__":
    if "--if-old" in sys.argv and forecasts_current():
        print("The published forecasts are up to date")
    else:
        main()
