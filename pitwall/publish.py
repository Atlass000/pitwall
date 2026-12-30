"""Write out-of-sample race forecasts for the API. 2023 gets none: it only ever served as training data."""
import json
import sys

import numpy as np
import pandas as pd

from .config import FORECASTS, REPORTS, RULE, STORE, forecasts_current, load_model
from .features import dataset
from .pits import PitModel, PitTable, pit_scores, study_v6
from .pits import study as pit_study
from .predict import FACTORY, FOLDS, apply_temperature, fit_temperature, lift, paired, race_scores, temper


def nest(p, floor, alive, mass):
    """Raise `p` to at least `floor`, then share out the total so that it stays `mass`, or the number of cars left if that is lower."""
    p = np.where(alive, np.clip(np.maximum(p, floor), 0, 1), 0)
    low = np.where(alive, np.minimum(floor, 1), 0)
    want = np.minimum(mass, alive.sum(-1, keepdims=True))
    total, base = p.sum(-1, keepdims=True), low.sum(-1, keepdims=True)
    shrink = low + (p - low) * np.clip((want - base) / np.maximum(total - base, 1e-12), 0, 1)
    room = np.where(alive, 1 - p, 0)
    grow = p + room * np.clip((want - total) / np.maximum(room.sum(-1, keepdims=True), 1e-12), 0, 1)
    return np.where(total > want, shrink, grow)


def coherent(p, win, alive):
    """A win is a podium and a podium is a top ten. The network's heads are separate, so enforce it for display and keep the totals."""
    podium = nest(p["podium"], win, alive, 3)
    return podium, nest(p["points"], podium, alive, 10)


def rows(d, p, T, b, base_T, stop, source):
    win, ref = lift(temper(p["win"], d["alive"], T), d), temper(b["win"], d["alive"], base_T)
    podium, points = coherent(p, win, d["alive"])
    t, m = d["alive"].shape
    return pd.DataFrame(dict(season=d["season"], round=d["round"], lap=np.repeat(np.arange(1, t + 1), m), code=np.tile(d["codes"], t),
                             order=d["order"].ravel(), alive=d["alive"].ravel(), gap=d["X"][..., 1].ravel().round(3), win=win.ravel().round(5),
                             podium=podium.ravel().round(5), points=points.ravel().round(5), position=p["position"].ravel().round(2),
                             baseline_win=ref.ravel().round(5), pit=stop.ravel().round(5), cut_s=np.repeat(d["cut"], m).round(1), model=source))


def live_rows(races, bundle=None, stopping=None):
    """Forecasts of the frozen models for any races, of any length and grid. Without a pit model the pit column stays empty."""
    bundle = bundle or load_model("race_frozen.pkl")
    name, T = bundle["chosen"], bundle["temperature"]
    model, base = bundle["models"][name], bundle["models"]["RankGap"]
    return pd.concat([rows(d, model.predict(d), T[name], base.predict(d), T["RankGap"], stopping.predict(d) if stopping else np.zeros(d["alive"].shape), f"{name}, trained on 2023-2024") for d in races], ignore_index=True)


def main():
    data = dataset()  # the inputs the models were fitted with. Scores and fits stay on them
    shown = {(d["season"], d["round"]): d for d in dataset(rule=RULE)}  # the snapshots that the pages use
    bundle = load_model("race_frozen.pkl")
    name = bundle["chosen"]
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
        for d in (shown[h["season"], h["round"]] for h in held):
            out.append(rows(d, fit[name].predict(d), temps[name], fit["RankGap"].predict(d), temps["RankGap"], stopping.predict(d), f"{name}, trained on the {train} races before this block"))
    report = {m: dict(nll=float(np.mean(v)), vs_baseline=paired(v, nested["RankGap"])) for m, v in nested.items()}
    a = np.array(pit_dev)
    report["pit"] = dict(gru=float(a[:, 0].mean()), table=float(a[:, 1].mean()), gru_vs_table=paired(a[:, 0], a[:, 1]))
    (REPORTS / "nested_2024.json").write_text(json.dumps(report, indent=1))
    pit, stopping = PitTable().fit(dev), PitModel().fit(dev)
    out.append(live_rows([d for d in shown.values() if d["season"] >= 2025], bundle, stopping))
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
