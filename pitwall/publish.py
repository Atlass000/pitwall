"""Write out-of-sample race forecasts for the API. 2023 gets none: it only ever served as training data."""
import json
import pickle

import numpy as np
import pandas as pd

from .config import MODELS, STORE
from .features import dataset
from .pits import PitTable
from .pits import study as pit_study
from .predict import FACTORY, FOLDS, temper


def rows(d, model, T, base, base_T, pit, source):
    p, b = model.predict(d), base.predict(d)
    win, ref, stop = temper(p["win"], d["alive"], T), temper(b["win"], d["alive"], base_T), pit.predict(d)
    t, m = d["alive"].shape
    return pd.DataFrame(dict(season=d["season"], round=d["round"], lap=np.repeat(np.arange(1, t + 1), m), code=np.tile(d["codes"], t),
                             order=d["order"].ravel(), alive=d["alive"].ravel(), gap=d["X"][..., 1].ravel().round(3), win=win.ravel().round(5),
                             podium=p["podium"].ravel().round(5), points=p["points"].ravel().round(5), position=p["position"].ravel().round(2),
                             baseline_win=ref.ravel().round(5), pit=stop.ravel().round(5), cut_s=np.repeat(d["cut"], m).round(1), model=source))


def main():
    data = dataset()
    bundle = pickle.loads((MODELS / "race_frozen.pkl").read_bytes())
    name, T = bundle["chosen"], bundle["temperature"]
    dev = [d for d in data if d["season"] <= 2024]
    out = []
    for train, stop in FOLDS:
        past = dev[:train]
        model, base, pit = FACTORY[name]().fit(past), FACTORY["RankGap"]().fit(past), PitTable().fit(past)
        out += [rows(d, model, T[name], base, T["RankGap"], pit, f"{name}, trained on the {train} races before this fold") for d in dev[train:stop]]
    pit = PitTable().fit(dev)
    model, base = bundle["models"][name], bundle["models"]["RankGap"]
    out += [rows(d, model, T[name], base, T["RankGap"], pit, f"{name}, trained on 2023-2024") for d in data if d["season"] >= 2025]
    frame = pd.concat(out, ignore_index=True)
    (STORE / "published").mkdir(parents=True, exist_ok=True)
    frame.to_parquet(STORE / "published" / "forecasts.parquet", compression="zstd", index=False)
    print(len(frame), "forecast rows")
    print(json.dumps(pit_study(data, pit, bundle["models"]["GRU"]), indent=1))


if __name__ == "__main__":
    main()
