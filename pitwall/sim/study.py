"""Fit the simulator, score it on real races, train the pit agent and save what the app needs. python -m pitwall.sim.study [score|agent|save]"""
import json
import sys
from functools import lru_cache

import numpy as np

from .. import strategy, tyres
from ..config import REPORTS, load_model, save_model
from ..features import dataset
from ..predict import FACTORY, FOLDS, summarise
from . import agent
from .race import chances, fit, simulate

DRAWS, EVERY = 400, 4


def losses(season):
    return strategy.pit_table(strategy.knowledge()["stops"], season)


@lru_cache(maxsize=4)
def wear(season):
    """Pace lost per lap of tyre age in seasons before the given one. A curve was tried and scored worse, see docs/SIMULATOR.md."""
    d = tyres.percent(tyres.aged(strategy.knowledge()["laps"]))
    return tyres.straight(d[d.season < min(season, 2025)])


def forecast(p, d, rows, draws=DRAWS):
    """Simulated chances at the chosen cuts. A small floor keeps a car that never won a draw above zero."""
    q = [chances(simulate(p, d["X"][k], d["alive"][k], d["circuit"], draws=draws, seed=int(k))) for k in rows]
    alive = d["alive"][rows]
    win = (np.array([x["win"] for x in q]) * draws + .3 * alive) / (draws + .3 * alive.sum(1, keepdims=True))
    return dict(win=win, **{h: np.array([x[h] for x in q]) for h in ("podium", "points", "position")})


def score(data):
    """2024 folds chose the design. 2025 and 2026 were already used as tests in V5, so all of these are development scores."""
    dev = [d for d in data if d["season"] <= 2024]
    blocks = {"2024 folds": [(dev[:a], dev[a:b], 2024) for a, b in FOLDS]} | {str(y): [(dev, [d for d in data if d["season"] == y], y)] for y in (2025, 2026)}
    out = {}
    for name, parts in blocks.items():
        preds, races = {"Simulator": [], "RankGap": []}, []
        for past, held, season in parts:
            p, base = fit(past, wear(season), losses(season)), FACTORY["RankGap"]().fit(past)
            for d in held:
                rows = np.arange(1, len(d["X"]), EVERY)
                part = dict(d, X=d["X"][rows], alive=d["alive"][rows], order=d["order"][rows])
                preds["Simulator"].append(forecast(p, d, rows))
                preds["RankGap"].append(base.predict(part))
                races.append(part)
        s = summarise(preds, races, "RankGap")
        out[name] = {m: {k: v for k, v in x.items() if isinstance(v, float) or k == "vs_baseline"} | dict(ece=x["calibration"]["win"]["ece"]) for m, x in s.items()}
        print(name, {m: (round(x["nll"], 3), x["vs_baseline"]) for m, x in out[name].items()}, flush=True)
    return out


def save(data):
    p = fit([d for d in data if d["season"] <= 2024], wear(2025), losses(2025))
    save_model("simulator.pkl", p)
    return p


def main(parts):
    data = dataset()
    p = save(data)
    file = REPORTS / "simulator.json"
    out = json.loads(file.read_text()) if file.exists() else {}
    out["parameters"] = dict(kind="estimated", source="2023 and 2024 races", pace_sd_pct=p.pace_sd, lap_sd_pct=p.lap_sd, wear_pct_per_lap=p.wear, pass_chance_equal_pace=float(1 / (1 + np.exp(-p.passing[0]))),
                             pass_chance_half_percent_faster=float(1 / (1 + np.exp(-(p.passing[0] + p.passing[1] / 2)))), cautions_per_lap=p.caution_rate, caution_laps=p.caution_laps, retirement_per_lap=p.retire,
                             pit_loss_s=p.pit_loss_mean, pit_loss_caution_s=p.pit_loss_caution, counts=p.counts)
    if "score" in parts:
        out["scores"] = score(data)
    file.write_text(json.dumps(out, indent=1))
    if "agent" in parts:
        dev = [d for d in data if d["season"] <= 2024]
        agent.study(p, dev[:32], dev[32:], n_train=120, n_test=42)
    if "agent-score" in parts:
        dev = [d for d in data if d["season"] <= 2024]
        agent.study(p, dev[:32], dev[32:], n_test=42, agent=load_model("pit_agent.pkl"))


if __name__ == "__main__":
    main(sys.argv[1:] or ("score", "agent"))
