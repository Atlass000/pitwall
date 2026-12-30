"""Model comparison on identical race prefixes. The plan and the rule for a new option were committed first: docs/PROTOCOL_V7_MODELS.md

python -m pitwall.compare folds      every family with its three settings on the 2024 folds
python -m pitwall.compare ablation   the V6 network without one group of inputs at a time, same folds
python -m pitwall.compare score      each family once on 2025 and 2026. Both were already used as tests, so this is development
python -m pitwall.compare report     reports/model_comparison_v7.json from the runs above

Every fit is kept in local/compare, so an interrupted study goes on where it stopped.
"""
import hashlib
import json
import platform
import sys
import time
from datetime import datetime, timezone

import numpy as np

from .config import LOCAL, REPORTS, THREADS, load_model
from .features import FEATURES, dataset
from .predict import FACTORY, FOLDS, GBM, HEADS, MASS, GRUNet, blend, calibration, fill_to, fit_temperature, lap_scores, paired, race_scores, targets, temper, widened

RUNS = LOCAL / "compare"
KEYS = (*HEADS, "position")


class Rows:
    """One model per question on single snapshots, for the libraries that do not know what a race is."""
    def __init__(self, kind, value):
        self.kind, self.value = kind, value

    def make(self, place):
        v = self.value
        if self.kind == "logit":
            from sklearn.linear_model import LogisticRegression, Ridge
            return Ridge(alpha=1 / v) if place else LogisticRegression(C=v, max_iter=2000)
        if self.kind in ("forest", "extra"):
            from sklearn import ensemble
            name = dict(forest="RandomForest", extra="ExtraTrees")[self.kind] + ("Regressor" if place else "Classifier")
            return getattr(ensemble, name)(300, min_samples_leaf=v, max_features=.4, n_jobs=THREADS, random_state=0)
        if self.kind == "xgb":
            from xgboost import XGBClassifier, XGBRegressor
            return (XGBRegressor if place else XGBClassifier)(max_depth=v, n_estimators=200, learning_rate=.03, min_child_weight=5, subsample=.6, colsample_bytree=.7, reg_lambda=20, n_jobs=THREADS, random_state=0)
        from catboost import CatBoostClassifier, CatBoostRegressor
        return (CatBoostRegressor if place else CatBoostClassifier)(depth=v, iterations=200, learning_rate=.03, l2_leaf_reg=20, bootstrap_type="Bernoulli", subsample=.6, rsm=.7, verbose=0,
                                                                    thread_count=THREADS, random_seed=0, allow_writing_files=False)

    def inputs(self, X):
        return (GRUNet.scale(X) - self.mean) / self.std if self.kind == "logit" else X

    def fit(self, races):
        raw = np.concatenate([d["X"][d["alive"]] for d in races])
        scaled = GRUNet.scale(raw)
        self.mean, self.std = scaled.mean(0), scaled.std(0) + 1e-3
        # Races count alike. The logit's penalty is measured against one unit per lap, as in CLogit. The trees expect about one unit per row.
        w = np.concatenate([np.full(d["alive"].sum(), 1 / len(d["X"]) if self.kind == "logit" else 1000 / d["alive"].sum()) for d in races])
        x, self.models = self.inputs(raw), {}
        for head in KEYS:
            y = np.concatenate([np.broadcast_to(d["final"] if head == "position" else targets(d)[head], d["alive"].shape)[d["alive"]] for d in races]).astype(float)
            self.models[head] = self.make(head == "position").fit(x, y, sample_weight=w)
        return self

    def predict(self, d):
        t, m, f = d["X"].shape
        x = self.inputs(d["X"].reshape(-1, f))
        out = {h: fill_to(self.models[h].predict_proba(x)[:, 1].reshape(t, m), d["alive"], MASS[h]) for h in HEADS}
        return dict(out, position=self.models["position"].predict(x).reshape(t, m))


def net(**kw):
    def make():
        from .sequence import SequenceNet  # torch is loaded only when a network is asked for
        return SequenceNet(**kw)
    return make


def widths(**kw):
    return [net(hidden=w, **kw) for w in (32, 16, 64)]


FAMILIES = {
    "Logistic regression": [lambda v=v: Rows("logit", v) for v in (.1, .01, 1.)],
    "Random forest": [lambda v=v: Rows("forest", v) for v in (200, 50, 800)],
    "Extra trees": [lambda v=v: Rows("extra", v) for v in (200, 50, 800)],
    "XGBoost": [lambda v=v: Rows("xgb", v) for v in (2, 3, 1)],
    "LightGBM": [lambda v=v: GBM(leaves=v) for v in (3, 5, 8)],
    "CatBoost": [lambda v=v: Rows("cat", v) for v in (2, 3, 4)],
    "GRU": widths(),
    "LSTM": widths(core="lstm"),
    "TCN": widths(core="tcn"),
    "Transformer": widths(core="transformer"),
    "Graph attention": widths(mix="graph"),
    "Deep ensemble": widths(seeds=tuple(range(1, 11))),
    "More tasks": [net(extra=v) for v in (.3, .1, 1.)],
    "One task": widths(only_win=True),
}
V6 = {f"V6 {name}": [make] for name, make in FACTORY.items()}
GROUPS = {"track position and gaps": ["pos", "gap", "gap_ahead", "gap_behind", "gained"], "grid": ["grid"], "recent form": ["form_driver", "form_team", "form_grid", "form_missing"],
          "pace": ["pace3", "pace10", "last_lap"], "stops and tyre age": ["stops", "stops_vs_field", "since_stop", "age_vs_leader"], "race stage": ["progress", "laps_left", "gap_per_lap", "neutral", "stale"]}
ABLATION = {f"without {name}": [net(drop=tuple(FEATURES.index(c) for c in columns))] for name, columns in GROUPS.items()}
INCUMBENT, BASE, BLEND = "V6 GRU", "V6 RankGap", ("V6 CLogit", "V6 GBM", "V6 GRU")


# ---------------------------------------------------------------- fits, kept on disk
def digest(races):
    h = hashlib.sha256()
    for d in races:
        for name in ("X", "alive", "final"):
            h.update(np.ascontiguousarray(d[name]).tobytes())
    return h.hexdigest()[:12]


def size(model):
    """Numbers a model has learned: weights, or two per split and one per leaf for trees."""
    if hasattr(model, "states"):
        return int(sum(v.size for s in model.states for v in s.values()))
    if hasattr(model, "w"):
        return len(model.w)
    if hasattr(model, "table"):
        return len(model.table)
    total = 0
    for m in model.models.values():
        if hasattr(m, "coef_"):
            total += m.coef_.size + 1
        elif hasattr(m, "estimators_"):
            total += sum(3 * e.tree_.node_count // 2 for e in m.estimators_)
        elif hasattr(m, "num_trees"):
            total += sum(3 * t["num_leaves"] - 2 for t in m.dump_model()["tree_info"])
        elif hasattr(m, "get_booster"):
            total += 3 * len(m.get_booster().trees_to_dataframe()) // 2
        else:
            total += int(sum(2 * np.log2(n) + n for n in m.get_tree_leaf_counts()))  # one test per level
    return int(total)


def latency(model, d, repeat=30):
    """Milliseconds for one new lap of one race: a state update where a model has one, otherwise what the model needs to read again."""
    k = len(d["X"]) - 1
    part = dict(d, X=d["X"][k:], alive=d["alive"][k:])
    step = lambda: model.predict(part)
    if hasattr(model, "states"):
        from .sequence import SequenceNet, Stream, from_v6
        m = model if isinstance(model, SequenceNet) else from_v6(model)
        if m.hp["core"] in ("gru", "lstm"):
            s = Stream(m)
            for j in range(k):
                s.step("latency", d["codes"], j + 1, d["X"][j], d["alive"][j])
            state = s.state

            def step():
                s.state, s.lap = state, k
                s.step("latency", d["codes"], k + 1, d["X"][k], d["alive"][k])
        else:
            step = lambda: m.predict(d)
    times = []
    for _ in range(repeat):
        begin = time.perf_counter()
        step()
        times.append(1000 * (time.perf_counter() - begin))
    return float(np.median(times)), float(np.percentile(times, 95))


def run(label, make, past, held, long=None):
    """Predictions for `held` by a model trained on `past`, from disk if this very fit was done before."""
    RUNS.mkdir(parents=True, exist_ok=True)
    file = RUNS / f"{label.replace(' ', '_')}_{digest(past)}_{digest(held)}.npz"
    if not file.exists():
        begin = time.perf_counter()
        model = make().fit(past)
        about = dict(seconds=time.perf_counter() - begin, size=size(model), latency=latency(model, long) if long else None)
        preds = [model.predict(d) for d in held]
        temp = file.with_suffix(".part.npz")
        np.savez(temp, about=json.dumps(about), **{f"{i}_{k}": p[k].astype(np.float32) for i, p in enumerate(preds) for k in KEYS})
        temp.replace(file)
        print(f"{label:28} {len(past)} races, {about['seconds']:.0f} s", flush=True)
    with np.load(file, allow_pickle=False) as z:
        return [{k: z[f"{i}_{k}"].astype(float) for k in KEYS} for i in range(len(held))], json.loads(str(z["about"]))


# ---------------------------------------------------------------- choices from earlier blocks only
def tempered(blocks, helds):
    """Each block with a temperature from the blocks before it. The first block has none, as in reports/nested_2024.json."""
    out, seen = [], []
    for preds, held in zip(blocks, helds):
        T = fit_temperature(seen) if seen else 1.
        out.append([dict(p, win=temper(p["win"], d["alive"], T)) for p, d in zip(preds, held)])
        seen += [(p["win"], d) for p, d in zip(preds, held)]
    return out, fit_temperature(seen)


def loss(preds, held):
    return [race_scores(p, d)["nll"] for p, d in zip(preds, held)]


def nested(settings, helds):
    """`settings` = [setting][block] predictions. The setting of a block is the best one on earlier blocks, the first listed one for the first block."""
    done = [tempered(blocks, helds) for blocks in settings]
    scores = np.array([[np.sum(loss(p, h)) for p, h in zip(blocks, helds)] for blocks, _ in done])  # [setting, block]
    size = np.array([len(h) for h in helds])
    picks = [0] + [int(np.argmin(scores[:, :b].sum(1))) for b in range(1, len(helds))]
    best = int(np.argmin(scores.sum(1)))
    return dict(preds=[p for b, k in enumerate(picks) for p in done[k][0][b]], picks=picks, best=best, best_score=float(scores[best].sum() / size.sum()), temperature=done[best][1],
                settings=(scores.sum(1) / size.sum()).tolist())


# ---------------------------------------------------------------- tables
def describe(preds, races):
    """Means over races, each race once."""
    full, laps = [race_scores(p, d) for p, d in zip(preds, races)], [lap_scores(p, d) for p, d in zip(preds, races)]
    out = {k: float(np.mean([r[k] for r in full])) for k in full[0] if k != "order_mae"}
    out |= {k: float(np.mean([r[k].mean() for r in laps])) for k in ("top3", "rank")}
    out["ece"] = {h: calibration(preds, races, h)["ece"] for h in HEADS}
    out["by_race"] = [round(r["nll"], 5) for r in full]
    return out


def table(preds, races, candidates=()):
    out = {m: describe(p, races) for m, p in preds.items()}
    for m in out:
        out[m]["vs_baseline"], out[m]["vs_v6"] = (paired(out[m]["by_race"], out[b]["by_race"]) for b in (BASE, INCUMBENT))
    if candidates:  # the interval that counts for the rule: it holds for all candidates together
        low, high, c = widened([np.subtract(out[m]["by_race"], out[INCUMBENT]["by_race"]) for m in candidates])
        for m, a, b in zip(candidates, low, high):
            out[m]["vs_v6_widened"] = dict(low=float(a), high=float(b), t=c)
    return out


def verdict(row, base, ms):
    """The four conditions of the plan. The third is a set of tests, not a number, so it is only named here."""
    checks = dict(better_beyond_doubt=row["vs_v6"]["mean"] < 0 and row["vs_v6_widened"]["high"] < 0,
                  other_scores_hold=all(row[k] - base[k] <= limit for k, limit in (("podium_brier", .003), ("points_brier", .003), ("position_mae", .1))), fast_enough=ms is not None and ms < 50)
    return dict(checks, tests="tests/test_sequence.py, tests/test_leakage.py", passes=all(checks.values()))


def blocks(data):
    dev = [d for d in data if d["season"] <= 2024]
    return [(dev[:a], dev[a:b]) for a, b in FOLDS]


def folds(data, families, long=None):
    parts = blocks(data)
    out = {}
    for name, settings in families.items():
        runs = [[run(f"{name} {k}", make, past, held, long) for past, held in parts] for k, make in enumerate(settings)]
        out[name] = nested([[p for p, _ in blocks_] for blocks_ in runs], [h for _, h in parts])
        out[name]["seconds"] = [round(blocks_[-1][1]["seconds"], 1) for blocks_ in runs]
    return out, [d for _, held in parts for d in held]


def wet_races():
    """Races in which at least five cars used wet-weather tyres. Tyre records start in 2025."""
    from .etl import load
    s = load("stints")
    n = s[s.compound.isin(["INTERMEDIATE", "WET"])].groupby("session_key").driver_number.nunique()
    return set(n[n >= 5].index), set(s.session_key)


def street_races():
    from .history import table as history
    r = history("races")
    return {(int(y), int(n)) for y, n, k in zip(r.year, r["round"], r.circuit_type) if k == "STREET"}


def split(out, races, groups):
    """Log loss by kind of race, with the V6 network against the baseline."""
    rows = {}
    for name, keep in groups.items():
        pick = [i for i, d in enumerate(races) if keep(d)]
        if pick:
            cut = lambda m, pick=pick: np.array(out[m]["by_race"])[pick]
            rows[name] = dict(races=len(pick), nll={m: float(cut(m).mean()) for m in out}, v6_vs_baseline=paired(cut(INCUMBENT), cut(BASE)))
    return rows


def rounded(x, digits=5):
    if isinstance(x, dict):
        return {k: rounded(v, digits) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [rounded(v, digits) for v in x]
    return round(float(x), digits) if isinstance(x, (float, np.floating)) else x


def study(data, parts=("folds", "ablation", "score")):
    long = max((d for d in data if d["season"] == 2026), key=lambda d: len(d["X"]))  # 78 laps and 22 cars, for the timing only
    found, held = folds(data, FAMILIES | V6, long)
    preds = {m: r["preds"] for m, r in found.items()}
    preds["V6 Blend"] = [blend(ps) for ps in zip(*(preds[m] for m in BLEND))]
    out = dict(created_utc=datetime.now(timezone.utc).isoformat(), protocol="docs/PROTOCOL_V7_MODELS.md", machine=dict(processor=platform.processor() or platform.machine(), python=platform.python_version(), threads=THREADS),
               folds=table(preds, held, tuple(FAMILIES)))
    for m, r in found.items():
        out["folds"][m] |= {k: r[k] for k in ("picks", "best", "best_score", "temperature", "settings", "seconds")}
    if "ablation" in parts:
        lost, _ = folds(data, ABLATION)
        rows = {"V6 GRU": out["folds"][INCUMBENT]["by_race"], **{m: loss(r["preds"], held) for m, r in lost.items()}}
        out["ablation"] = {m: dict(nll=float(np.mean(v)), vs_all_inputs=paired(v, rows["V6 GRU"])) for m, v in rows.items()}
    if "score" in parts:
        dev, models = [d for d in data if d["season"] <= 2024], {}
        later = [d for d in data if d["season"] >= 2025]
        for name, settings in FAMILIES.items():
            r = found[name]
            p, about = run(f"{name} {r['best']} final", settings[r["best"]], dev, later, long)
            models[name] = [dict(q, win=temper(q["win"], d["alive"], r["temperature"])) for q, d in zip(p, later)]
            out["folds"][name]["final"] = about
        frozen = load_model("race_frozen.pkl")
        for name, model in frozen["models"].items():
            models[f"V6 {name}"] = [dict(q, win=temper(q["win"], d["alive"], frozen["temperature"][name])) for d in later for q in [model.predict(d)]]
            out["folds"][f"V6 {name}"]["final"] = dict(size=size(model), latency=latency(model, long))
        models["V6 Blend"] = [blend(ps) for ps in zip(*(models[m] for m in BLEND))]
        (wet, known), street = wet_races(), street_races()
        out["seasons"] = {}
        for season in (2025, 2026):
            pick = [i for i, d in enumerate(later) if d["season"] == season]
            out["seasons"][str(season)] = table({m: [p[i] for i in pick] for m, p in models.items()}, [later[i] for i in pick])
        whole = table(models, later)
        out["kinds"] = split(whole, later, {"dry": lambda d: d["session_key"] in known - wet, "wet tyres used": lambda d: d["session_key"] in wet, "permanent circuit": lambda d: (d["season"], d["round"]) not in street,
                                            "street circuit": lambda d: (d["season"], d["round"]) in street, "2025, old rules": lambda d: d["season"] == 2025, "2026, new rules": lambda d: d["season"] == 2026})
        out["races"] = [dict(season=d["season"], round=d["round"], race=d["race"]) for d in later]
        out["verdict"] = {m: verdict(out["folds"][m], out["folds"][INCUMBENT], out["folds"][m]["final"]["latency"][0]) for m in FAMILIES}
        out["promoted"] = [m for m, v in out["verdict"].items() if v["passes"]]
    return rounded(out)


def show(rows, key="vs_v6"):
    print(f"{'':22}{'loss':>8}{'brier':>8}{'top1':>7}{'top3':>7}{'ece':>7}{'pod':>7}{'pts':>7}{'place':>7}{'rank':>7}   against {key[3:]}")
    for m, r in sorted(rows.items(), key=lambda kv: kv[1]["nll"]):
        v, w = r[key], r.get("vs_v6_widened")
        print(f"{m:22}{r['nll']:8.4f}{r['brier']:8.3f}{r['top1']:7.3f}{r['top3']:7.3f}{r['ece']['win']:7.3f}{r['podium_brier']:7.3f}{r['points_brier']:7.3f}{r['position_mae']:7.2f}{r['rank']:7.3f}"
              f"   {v['mean']:+.3f} [{v['low']:+.3f}, {v['high']:+.3f}] {v['races_better']}/{v['races']}" + (f"  widened [{w['low']:+.3f}, {w['high']:+.3f}]" if w else ""))


def main(part):
    data = dataset()
    if part in ("folds", "ablation"):
        out = study(data, (part,))
        show(out["folds"])
        for m, r in out.get("ablation", {}).items():
            v = r["vs_all_inputs"]
            print(f"{m:36}{r['nll']:8.4f}   {v['mean']:+.3f} [{v['low']:+.3f}, {v['high']:+.3f}] {v['races_better']}/{v['races']}")
        return
    out = study(data)
    for season, rows in out["seasons"].items():
        print("development,", season)
        show(rows)
    print("promoted:", out["promoted"] or "none")
    if part == "report":
        (REPORTS / "model_comparison_v7.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "folds")
