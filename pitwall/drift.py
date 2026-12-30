"""Do later races still look like the ones the model learned from, and does the model still beat the simple rule?

python -m pitwall.drift        writes reports/drift_v7.json. Needs the private timing data

Inputs. Each feature is cut into ten bins, and every race gives its share of values in each bin. PSI, the population stability index, adds up how far the
average shares of a season are from those of the training races. The usual limits of 0.1 and 0.25 assume independent values. Here a race gives 1,500 values that
resemble each other, so the size of chance comes from the data: races swap seasons at random 2,000 times. A feature is flagged when its PSI is above 0.1 and at most
1% of these shuffles reach it.

Scores. The published log loss of every race, against the position-and-gap rule. The last six races are watched on their own, because a season average hides a turn.
"""
import json
import sys
from datetime import datetime, timezone
from typing import Any

import numpy as np
from numpy.typing import NDArray

from . import registry
from .config import REPORTS
from .features import FEATURES, dataset
from .predict import paired

BINS, SHUFFLES, LIMIT, CHANCE, WINDOW = 10, 2000, .1, .01, 6
Array = NDArray[Any]


def shares(races: list[dict[str, Any]], edges: list[Array]) -> Array:
    """[race, feature, bin]: the share of a race's values in each bin, over all running cars and laps."""
    out = np.zeros((len(races), len(edges), BINS + 1))
    for r, d in enumerate(races):
        x = d["X"][d["alive"]]
        for f, e in enumerate(edges):
            out[r, f] = np.bincount(np.searchsorted(e, x[:, f], "right"), minlength=BINS + 1) / len(x)
    return out


def psi(a: Array, b: Array) -> Array:
    """Over the last axis. Empty bins count as one value in a thousand, so that one new value does not give infinity."""
    a, b = np.maximum(a, 1e-3), np.maximum(b, 1e-3)
    a, b = a / a.sum(-1, keepdims=True), b / b.sum(-1, keepdims=True)
    return np.asarray(((a - b) * np.log(a / b)).sum(-1))


def compare(train: list[dict[str, Any]], season: list[dict[str, Any]], names: list[str], seed: int = 0) -> list[dict[str, Any]]:
    """One row per feature, the most changed first."""
    both = train + season
    pooled = np.concatenate([d["X"][d["alive"]] for d in both])
    edges = [np.unique(np.quantile(pooled[:, f], np.linspace(0, 1, BINS + 1)[1:-1])) for f in range(len(names))]
    s, n = shares(both, edges), len(train)
    real = psi(s[:n].mean(0), s[n:].mean(0))
    rng, reached = np.random.default_rng(seed), np.ones(len(names))
    for _ in range(SHUFFLES):
        k = rng.permutation(len(both))
        reached += psi(s[k[:n]].mean(0), s[k[n:]].mean(0)) >= real
    chance = reached / (SHUFFLES + 1)
    mean = lambda races, f: float(np.mean([d["X"][d["alive"]][:, f].mean() for d in races]))
    rows = [dict(feature=name, psi=round(float(real[f]), 4), chance=round(float(chance[f]), 4), changed=bool(real[f] > LIMIT and chance[f] <= CHANCE), training_mean=round(mean(train, f), 3), season_mean=round(mean(season, f), 3)) for f, name in enumerate(names)]
    return sorted(rows, key=lambda r: -float(r["psi"]))


def follow(model: list[dict[str, Any]], base: list[dict[str, Any]]) -> dict[str, Any]:
    """Log loss of the model minus that of the simple rule, race by race. Below zero is better."""
    diff = np.array([a["nll"] - b["nll"] for a, b in zip(model, base)])
    rolling = [round(float(diff[max(0, i - WINDOW + 1):i + 1].mean()), 4) for i in range(len(diff))]
    alarms = [model[i]["round"] for i in range(WINDOW - 1, len(diff)) if rolling[i] > 0]
    return dict(races=len(diff), model=round(float(np.mean([a["nll"] for a in model])), 4), rule=round(float(np.mean([b["nll"] for b in base])), 4), difference=paired(diff, 0 * diff),
                by_race=[dict(round=a["round"], race=a["race"], model=round(a["nll"], 4), rule=round(b["nll"], 4), last_six=rolling[i] if i >= WINDOW - 1 else None) for i, (a, b) in enumerate(zip(model, base))],
                rounds_worse_than_the_rule_over_six_races=alarms)


def study() -> dict[str, Any]:
    scores = json.loads((REPORTS / "race_model.json").read_text(encoding="utf8"))
    chosen, data = scores["chosen"], dataset()
    train = [d for d in data if d["season"] <= 2024]
    later = sorted({d["season"] for d in data if d["season"] > 2024})
    blocks = {"2024": scores["development"]} | {str(y): scores["tests"][str(y)] for y in later if str(y) in scores["tests"]}
    return dict(created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), kind="measured", data=registry.data_id(), model=chosen, training=dict(seasons="2023-2024", races=len(train)),
                rule=dict(bins=BINS, shuffles=SHUFFLES, psi_above=LIMIT, chance_at_most=CHANCE, window=WINDOW),
                inputs={str(y): compare(train, [d for d in data if d["season"] == y], FEATURES) for y in later},
                scores={name: follow(b[chosen]["by_race"], b["RankGap"]["by_race"]) | dict(calibration_error=round(b[chosen]["calibration"]["win"]["ece"], 4)) for name, b in blocks.items()},
                note="2024 shaped the model and 2025 and 2026 are used test seasons. This report watches, it does not choose a model.")


def text(r: dict[str, Any]) -> str:
    out = []
    for y, rows in r["inputs"].items():
        out.append(f"{y}: changed inputs: " + (", ".join(f"{x['feature']} (PSI {x['psi']:.2f})" for x in rows if x["changed"]) or "none"))
    for y, s in r["scores"].items():
        d = s["difference"]
        out.append(f"{y}: log loss {s['model']:.3f} against {s['rule']:.3f} for the simple rule, difference {d['mean']:+.3f} ({d['low']:+.3f} to {d['high']:+.3f}). "
                   + (f"Worse than the rule over six races after rounds {', '.join(map(str, s['rounds_worse_than_the_rule_over_six_races']))}" if s["rounds_worse_than_the_rule_over_six_races"] else "Never worse than the rule over six races"))
    return "\n".join(out)


def main() -> int:
    r = study()
    (REPORTS / "drift_v7.json").write_text(json.dumps(r, indent=1), encoding="utf8")
    print(text(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
