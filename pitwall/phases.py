"""How good is the live forecast at each stage of a race? Plan: docs/PROTOCOL_V7_MODELS.md

python -m pitwall.phases folds    choices, on the 2024 folds only: late-race calibration and the rule for running cars
python -m pitwall.phases report   the same, then 2025 and 2026 once (used test seasons, so development) and reports/phases_v7.json
"""
import json
import sys
from datetime import datetime, timezone

import numpy as np
from scipy.optimize import minimize

from . import compare
from .config import REPORTS, load_model
from .features import DELAY, FEATURES, dataset
from .predict import HEADS, SLOTS, blend, fit_temperature, lap_scores, nll, paired, race_scores, rank_correlation, temper

I = {name: i for i, name in enumerate(FEATURES)}
LAPS, TO_GO = (1, 5, 10, 20, 30, 40, 50, 60, 70), (10, 5, 1)
STAGES = [("before", "Before the start")] + [(f"lap{k}", f"Lap {k}") for k in LAPS] + [(f"left{k}", f"{k} laps to go" if k > 1 else "Last forecast, 1 lap to go") for k in TO_GO]
SCORES = ("nll", "brier", "top1", "top3", "place_error", "rank")
BINS = 10


def row_of(stage, rows):
    """Index of the snapshot for a checkpoint, or None if this race has none. `rows` counts forecasts only, so the flag cannot be reached."""
    if stage.startswith("lap"):
        k = int(stage[3:]) - 1
    else:
        k = rows - int(stage[4:])  # the last forecast has one lap to go
    return k if 0 <= k < rows else None


# ---------------------------------------------------------------- one checkpoint
def steps(p, y):
    """Weight, sum of chances and sum of wins in each of ten steps, for the calibration error."""
    k = np.minimum((p * BINS).astype(int), BINS - 1)
    return np.stack([np.bincount(k, w, BINS) for w in (np.ones(len(p)), p, y)])


def error(s):
    """Expected calibration error from `steps`, over the last two axes."""
    return np.abs(s[..., 1, :] - s[..., 2, :]).sum(-1) / np.maximum(s[..., 0, :].sum(-1), 1)


def resampled(races, draws=10000, seed=11):
    return np.random.default_rng(seed).integers(0, races, (draws, races))


def summary(rows):
    """Means over races with intervals that resample races. `rows` = one dict of scores per race."""
    out, pick = dict(races=len(rows)), resampled(len(rows))
    for k in SCORES:
        if k in rows[0]:
            v = np.array([r[k] for r in rows])
            low, high = np.percentile(v[pick].mean(1), [2.5, 97.5])
            out[k] = dict(value=float(v.mean()), low=float(low), high=float(high))
    s = np.array([r["steps"] for r in rows])
    low, high = np.percentile(error(s[pick].sum(1)), [2.5, 97.5])
    out["ece"] = dict(value=float(error(s.sum(0))), low=float(low), high=float(high))
    total = s.sum(0)
    out["bins"] = [dict(predicted=float(b / n), observed=float(c / n), cars=int(n)) for n, b, c in total.T if n]
    return out


def at_stage(p, d, k):
    """Scores of one race at snapshot k."""
    cut = {h: p[h][k:k + 1] for h in (*HEADS, "position")}
    part = dict(d, X=d["X"][k:k + 1], alive=d["alive"][k:k + 1])
    out = {name: float(v[0]) for name, v in lap_scores(cut, part).items()}
    run = part["alive"][0]
    return dict(out, steps=steps(cut["win"][0][run], (d["final"][run] == 1) * 1.), key=(d["season"], d["round"]))


def before_start(season):
    """The V6 forecasts made on the grid, scored like the others. No expected place exists, so the order of win chances stands in for the ranking."""
    import pandas as pd

    from .history import table
    races, results = table("races"), table("results")
    results = results[results.started].drop_duplicates(["race_id", "driver_id"]).sort_values(["race_id", "position_display_order"])
    stored = pd.read_parquet(REPORTS / "prerace_v6.parquet")
    out = {"Pre-race blend": [], "Pre-race grid table": []}
    for r in races[races.year == season].sort_values("round").itertuples():
        f, order = stored[stored.race_id == r.id].set_index("driver_id"), results[results.race_id == r.id].driver_id.astype(str)
        if f.empty or order.empty:
            continue
        f = f.loc[order]  # rows in finishing order, the winner first
        place = np.arange(1, len(f) + 1)
        for name, column in (("Pre-race blend", "win"), ("Pre-race grid table", "grid_only")):
            p = f[column].to_numpy(float)
            y = (place == 1) * 1.
            out[name].append(dict(nll=float(-np.log(max(p[0], 1e-4))), brier=float(((p - y) ** 2).sum()), top1=float(p.argmax() == 0), top3=float((p > p[0]).sum() < 3), rank=rank_correlation(-p, place),
                                  steps=steps(p, y), key=(season, int(r.round))))
    return out


def benchmark(preds, races, first=None, base="V6 RankGap"):
    """`preds` = {model: [prediction per race]}. Every model is scored on the same races at each checkpoint."""
    out = {}
    for key, name in STAGES:
        rows = first or {} if key == "before" else {m: [at_stage(p, d, k) for p, d in zip(ps, races) if (k := row_of(key, len(d["X"]))) is not None] for m, ps in preds.items()}
        if not rows or not next(iter(rows.values())):
            continue
        out[key] = dict(name=name, races=len(next(iter(rows.values()))), models={m: summary(r) for m, r in rows.items()})
        ref = rows.get(base) or rows.get("Pre-race grid table")
        for m, r in rows.items():
            out[key]["models"][m]["vs_baseline"] = paired([x["nll"] for x in r], [x["nll"] for x in ref])
    return out


# ---------------------------------------------------------------- late-race calibration
def share_left(d):
    return d["X"][:, :1, I["laps_left"]] / d["total"]


def power(form, w, s):
    """Exponents of the network's and the baseline's chances. `s` is the share of the race left."""
    if form in ("C0", "C1"):
        return np.exp(-(w[0] + (w[1] * s if form == "C1" else 0))), 0.
    return (w[0], w[1]) if form == "C2" else (w[0] + w[1] * s, w[2] + w[3] * s)


START = dict(C0=[0.], C1=[0., 0.], C2=[.6, .1], C3=[.6, 0., .1, 0.])


def recalibrate(form, w, d, net, base):
    """New win chances. Cars that are out stay at zero."""
    u, v = power(form, w, share_left(d))
    z = u * np.log(np.clip(net, 1e-9, 1)) + v * np.log(np.clip(base, 1e-9, 1))
    z = np.where(d["alive"], z, -np.inf)
    e = np.exp(z - z.max(1, keepdims=True))
    return e / e.sum(1, keepdims=True)


def fit_form(form, cases):
    """`cases` = (race, network win, baseline win). C0 uses the grid search of V6, so it is the V6 temperature exactly."""
    if form == "C0":
        return [float(np.log(fit_temperature([(n, d) for d, n, _ in cases])))]
    value = lambda w: np.mean([nll(recalibrate(form, w, d, n, b), d).mean() for d, n, b in cases])
    return minimize(value, START[form], method="Nelder-Mead", options=dict(xatol=1e-4, fatol=1e-7, maxiter=2000)).x.tolist()


def favourite(preds, races, last=10):
    """Over the last forecasts of each race: the chance given to the favourite against how often the favourite won. Races count alike."""
    said = np.array([p[-last:].max(1).mean() for p in preds])
    right = np.array([(p[-last:].argmax(1) == d["win"]).mean() for p, d in zip(preds, races)])
    return dict(said=float(said.mean()), won=float(right.mean()), won_minus_said=paired(right, said) | dict(races_better=None))


def late(preds, races, last=10):
    return [float(nll(p, d)[-last:].mean()) for p, d in zip(preds, races)]


def calibration_study(cases, blocks=(8, 8, 8)):
    """Leave one race out over the 24 races of 2024, then a check that uses earlier blocks only."""
    races = [d for d, _, _ in cases]
    out, kept = {}, {}
    edge = np.cumsum(blocks)
    for form in START:
        kept[form] = [recalibrate(form, fit_form(form, cases[:i] + cases[i + 1:]), *cases[i]) for i in range(len(cases))]
        ahead = [recalibrate(form, w, *c) for a, b in zip(edge, edge[1:]) for w in [fit_form(form, cases[:a])] for c in cases[a:b]]
        out[form] = dict(free=len(START[form]), nll=float(np.mean([nll(p, d).mean() for p, d in zip(kept[form], races)])), by_race=[float(nll(p, d).mean()) for p, d in zip(kept[form], races)], last_ten=float(np.mean(late(kept[form], races))),
                         forward=float(np.mean([nll(p, d).mean() for p, d in zip(ahead, races[edge[0]:])])), favourite=favourite(kept[form], races), numbers=fit_form(form, cases))
    for form in out:
        out[form]["vs_C0"] = paired(out[form]["by_race"], out["C0"]["by_race"])
        out[form]["last_ten_vs_C0"] = paired(late(kept[form], races), late(kept["C0"], races))
    best = "C0"
    for form in list(START)[1:]:  # more free numbers must earn 0.005
        if out[form]["nll"] < out[best]["nll"] - .005:
            best = form
    raw = [n for _, n, _ in cases]
    out["raw"] = dict(nll=float(np.mean([nll(p, d).mean() for p, d in zip(raw, races)])), last_ten=float(np.mean(late(raw, races))), favourite=favourite(raw, races))
    out["baseline_raw"] = dict(last_ten=float(np.mean(late([b for *_, b in cases], races))), favourite=favourite([b for *_, b in cases], races))
    return dict(forms=out, chosen=best, offered=best != "C0" and out[best]["vs_C0"]["high"] < 0)


# ---------------------------------------------------------------- cars still running
def missed(p, d, laps=slice(None)):
    """Outcomes that happened although the forecast said zero, and the loss of the top-ten and podium chances over all starters."""
    out = {}
    for head, top in (("win", 1), ("podium", 3), ("points", 10)):
        y = np.broadcast_to(d["final"] <= top, p[head].shape)[laps]
        out[f"{head}_at_zero"] = int((y & (p[head][laps] <= 0)).sum())
        if head != "win":
            q = np.clip(p[head][laps], .001, .999)
            out[f"{head}_loss"] = float(-np.where(y, np.log(q), np.log(1 - q)).mean())
    return out


def running_study(sets):
    """`sets` = {variant: (predictions, races)}. Laps 1 to 3 are where the two rules differ most."""
    out = {}
    for name, (preds, races) in sets.items():
        early, whole = ([missed(p, d, s) for p, d in zip(preds, races)] for s in (slice(0, 3), slice(None)))
        add = lambda rows: {k: (int(sum(r[k] for r in rows)) if k.endswith("zero") else float(np.mean([r[k] for r in rows]))) for k in rows[0]}
        out[name] = dict(laps_1_to_3=add(early), all_laps=add(whole), nll=[float(nll(p["win"], d).mean()) for p, d in zip(preds, races)], nll_laps_1_to_3=[float(nll(p["win"], d)[:3].mean()) for p, d in zip(preds, races)],
                         early_points=[r["points_loss"] for r in early], early_podium=[r["podium_loss"] for r in early], running_on_lap_1=int(sum(d["alive"][0].sum() for d in races)), cars=int(sum(d["alive"].shape[1] for d in races)))
    first = next(iter(out))
    for name in out:
        for key in ("nll", "nll_laps_1_to_3", "early_points", "early_podium"):
            out[name][f"{key}_vs_v6"] = paired(out[name][key], out[first][key])
    for r in out.values():
        for key in ("nll", "nll_laps_1_to_3", "early_points", "early_podium"):
            r[key] = float(np.mean(r[key]))
    return out


# ---------------------------------------------------------------- the runs
def v6_folds(data):
    """V6 models on the 2024 folds. `raw` keeps the chances before any temperature."""
    parts = compare.blocks(data)
    raw = {m: [compare.run(f"{m} 0", make[0], past, held)[0] for past, held in parts] for m, make in compare.V6.items()}
    helds = [h for _, h in parts]
    out = {m: [p for b in compare.tempered(blocks, helds)[0] for p in b] for m, blocks in raw.items()}
    out["V6 Blend"] = [blend(ps) for ps in zip(*(out[m] for m in compare.BLEND))]
    return out, raw, [d for h in helds for d in h]


def frozen(races):
    b = load_model("race_frozen.pkl")
    raw = {m: [model.predict(d) for d in races] for m, model in b["models"].items()}
    out = {f"V6 {m}": [dict(p, win=temper(p["win"], d["alive"], b["temperature"][m])) for p, d in zip(ps, races)] for m, ps in raw.items()}
    out["V6 Blend"] = [blend(ps) for ps in zip(*(out[m] for m in compare.BLEND))]
    return out, raw


def running_folds(data, other):
    """The V6 network under both rules on the 2024 folds: old weights with new inputs, and weights trained on the new inputs."""
    old, new = compare.blocks(data), compare.blocks(other)
    make, name = compare.V6["V6 GRU"][0], "V6 GRU"
    runs = {"V6 rule": [(past, held) for past, held in old], "new rule, V6 weights": [(p, h) for (p, _), (_, h) in zip(old, new)], "new rule, new weights": new}
    out = {}
    for label, parts in runs.items():
        blocks, helds = [compare.run(f"{name} 0", make, past, held)[0] for past, held in parts], [h for _, h in parts]
        out[label] = [p for b in compare.tempered(blocks, helds)[0] for p in b], [d for h in helds for d in h]
    return running_study(out)


def study(score=True):
    data, other = dataset(), dataset(rule="v7")
    preds, raw, held = v6_folds(data)
    cases = [(d, n["win"], b["win"]) for d, n, b in zip(held, (p for b in raw["V6 GRU"] for p in b), (p for b in raw["V6 RankGap"] for p in b))]
    late_race = calibration_study(cases)
    running = dict(folds=running_folds(data, other))
    out = dict(created_utc=datetime.now(timezone.utc).isoformat(), protocol="docs/PROTOCOL_V7_MODELS.md", delay_s=DELAY, slots=SLOTS, stages=[dict(key=k, name=n) for k, n in STAGES], calibration=late_race, running=running)
    if not score:
        return compare.rounded(out)
    chosen = late_race["chosen"]
    seasons = {"2024": dict(status="out-of-fold predictions, used for model choice", scores=benchmark(preds, held, before_start(2024)))}
    late_race["seasons"] = {}
    for season in (2025, 2026):
        races = [d for d in data if d["season"] == season]
        p, r = frozen(races)
        late_race["seasons"][str(season)] = rows = {}
        for form in dict.fromkeys(("C0", chosen)):
            w = [recalibrate(form, late_race["forms"][form]["numbers"], d, n["win"], b["win"]) for d, n, b in zip(races, r["GRU"], r["RankGap"])]
            rows[form] = dict(nll=float(np.mean([nll(q, d).mean() for q, d in zip(w, races)])), last_ten=float(np.mean(late(w, races))), favourite=favourite(w, races), by_race=[float(nll(q, d).mean()) for q, d in zip(w, races)], ten=late(w, races))
        rows["baseline"] = dict(last_ten=float(np.mean(late([q["win"] for q in p["V6 RankGap"]], races))), favourite=favourite([q["win"] for q in p["V6 RankGap"]], races))
        if chosen != "C0":
            rows["difference"], rows["last_ten_difference"] = paired(rows[chosen]["by_race"], rows["C0"]["by_race"]), paired(rows[chosen]["ten"], rows["C0"]["ten"])
            if late_race["offered"]:  # only a form that passed the rule on the folds may join the benchmark
                p["V7 GRU, late-race calibration"] = [dict(q, win=v) for q, v in zip(p["V6 GRU"], w)]
        seasons[str(season)] = dict(status="development: V5 and V6 had already scored this season", scores=benchmark(p, races, before_start(season)))
        now = [d for d in other if d["season"] == season]
        running[str(season)] = running_study({"V6 rule": (p["V6 GRU"], races), "new rule, V6 weights": (frozen(now)[0]["V6 GRU"], now)})
    out["seasons"] = seasons
    out["laps_to_go"] = laps_to_go(data)
    return compare.rounded(out)


def laps_to_go(data):
    """Races that lost laps before the start: the V6 inputs count from the planned distance, the option from the one known at lights out."""
    out = []
    for a, b in zip(data, dataset(at_start=True)):
        if a["total"] != b["total"]:
            (p,), (q,) = frozen([a])[0]["V6 GRU"], frozen([b])[0]["V6 GRU"]
            out.append(dict(season=a["season"], round=a["round"], race=a["race"], planned=a["total"], at_start=b["total"], nll=race_scores(p, a)["nll"], nll_option=race_scores(q, b)["nll"],
                            winner_last_lap=float(p["win"][-1, a["win"]]), winner_last_lap_option=float(q["win"][-1, b["win"]])))
    return out


def show(out):
    c = out["calibration"]
    print("late-race calibration on the 2024 folds, leave one race out. Chosen:", c["chosen"], "offered:", c["offered"])
    for form, r in c["forms"].items():
        f = r["favourite"]
        extra = f" vs C0 {r['vs_C0']['mean']:+.4f} [{r['vs_C0']['low']:+.4f}, {r['vs_C0']['high']:+.4f}] last ten {r['last_ten_vs_C0']['mean']:+.4f} [{r['last_ten_vs_C0']['low']:+.4f}, {r['last_ten_vs_C0']['high']:+.4f}] forward {r['forward']:.4f} numbers {r['numbers']}" if "forward" in r else ""
        print(f"  {form:13} loss {r.get('nll', float('nan')):.4f} last ten {r['last_ten']:.4f} favourite said {f['said']:.3f} won {f['won']:.3f}" + extra)
    for where, sets in out["running"].items():
        print("which cars are running,", where)
        for name, r in sets.items():
            print(f"  {name:24} {r['running_on_lap_1']}/{r['cars']} on lap 1 | laps 1-3 {r['laps_1_to_3']} | loss all laps {r['nll']:.4f} ({r['nll_vs_v6']['mean']:+.4f}) laps 1-3 {r['nll_laps_1_to_3']:.4f} ({r['nll_laps_1_to_3_vs_v6']['mean']:+.4f})"
                  f" | top ten {r['early_points_vs_v6']['mean']:+.4f} [{r['early_points_vs_v6']['low']:+.4f}, {r['early_points_vs_v6']['high']:+.4f}] podium {r['early_podium_vs_v6']['mean']:+.4f}")
    for season, s in out.get("seasons", {}).items():
        print(season, s["status"])
        for r in s["scores"].values():
            for m, x in r["models"].items():
                if m in ("Pre-race blend", "V6 RankGap", "V6 GRU", "V6 CLogit", "V7 GRU, late-race calibration"):
                    print(f"  {r['name']:28}{x['races']:3} {m:32}" + " ".join(f"{k} {x[k]['value']:.3f}" for k in (*SCORES, "ece") if k in x) + f"  vs {x['vs_baseline']['mean']:+.3f} [{x['vs_baseline']['low']:+.3f}, {x['vs_baseline']['high']:+.3f}]")


def main(part):
    out = study(part == "report")
    show(out)
    if part == "report":
        (REPORTS / "phases_v7.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "folds")
