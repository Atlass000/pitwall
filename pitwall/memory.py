"""Does the network keep its memory over a long race, and do its gradients stay healthy? python -m pitwall.memory writes reports/memory_v7.json

A GRU state is a mix of values between -1 and 1, so it cannot grow without limit. It can fill up, forget, or stop learning from early laps.
"""
import json
from datetime import datetime, timezone

import numpy as np
import torch

from .compare import folds, loss, rounded
from .config import REPORTS, load_model
from .features import dataset
from .predict import paired, softmax
from .sequence import SequenceNet, from_v6, labels, pad, race_loss

WINDOWS = (1, 2, 3, 5, 10, 20, 40)


def states(net, x):
    """The state after every lap, each [1, car, hidden]. One step at a time, so that each of them can be asked for its gradient."""
    out, h = [], None
    inputs = net.inp(x)
    for k in range(x.shape[1]):
        _, h = net.core(inputs[0, k][:, None], h)
        out.append(h)
    return out


def tensors(model, d):
    return torch.from_numpy(model.standard(d["X"]))[None], torch.from_numpy(d["alive"])[None]


def norms(model, d, every=10):
    """Length of the state per running car, and the share of units pressed against their limit."""
    x, _ = tensors(model, d)
    rows = []
    with torch.no_grad():
        h = np.stack([torch.cat(states(n, x)).numpy() for n in model.nets()])  # [seed, lap, car, hidden]
    size, full = np.linalg.norm(h, axis=-1).mean(0), (np.abs(h) > .95).mean((0, 3))
    for k in sorted({1, *range(every, len(d["X"]) + 1, every), len(d["X"])}):
        a = d["alive"][k - 1]
        rows.append(dict(lap=k, norm=float(size[k - 1][a].mean()), full=float(full[k - 1][a].mean())))
    return rows


def fading(model, d):
    """Length of the gradient of the last win forecast (log chance of the leader) with respect to the state after each earlier lap, relative to the last lap."""
    x, alive = tensors(model, d)
    lead, out = int(d["order"][-1].argmin()), []
    for net in model.nets():
        h = states(net, x)
        for s in h:
            s.retain_grad()
        last = h[-1]
        a = net.att(last, last, last, key_padding_mask=~alive[:, -1], need_weights=False)[0]
        o = net.head(net.norm(last + a)) + net.skip(x[:, -1])
        torch.log_softmax(o[0, :, 0].masked_fill(~alive[0, -1], -1e4), 0)[lead].backward()
        out.append([float(s.grad.norm()) for s in h])
    g = np.mean([np.array(v) / v[-1] for v in out], 0)[::-1]  # index = laps back
    return g


def half_life(g):
    below = np.flatnonzero(g < .5)
    return int(below[0]) if len(below) else None


def win(model, X, alive):
    o, a, _ = model.raw([(X, alive, None)])
    return softmax(np.where(a[0], o[0, ..., 0], -1e9))


def windows(model, races):
    """How far the win chances move when the network sees only the last laps, as half the sum of absolute differences. 0 is the same, 1 is a different winner."""
    out = {}
    for w in WINDOWS:
        move = []
        for d in races:
            whole, marks = win(model, d["X"], d["alive"]), range(w, len(d["X"]), 7)
            part = [win(model, d["X"][k + 1 - w:k + 1], d["alive"][k + 1 - w:k + 1])[-1] for k in marks]
            move.append(np.mean([np.abs(p - whole[k]).sum() / 2 for p, k in zip(part, marks)]))
        out[str(w)] = float(np.mean(move))
    return out


def early_laps(model, races, first=10):
    """The same measure when only the first ten laps are swapped between cars, by laps since then."""
    rng, out = np.random.default_rng(0), {}
    for d in races:
        X = d["X"].copy()
        X[:first] = X[:first][:, rng.permutation(X.shape[1])]
        move = np.abs(win(model, X, d["alive"]) - win(model, d["X"], d["alive"])).sum(1) / 2
        for back in (1, 5, 10, 20, 30, 40):
            if first + back <= len(move):
                out.setdefault(str(back), []).append(move[first + back - 1])
    return {k: float(np.mean(v)) for k, v in out.items()}


def clipping(data):
    """Gradient length at every step with and without the V6 limit of 1, on the 46 races, and what clipping does to the fold score."""
    dev, out = [d for d in data if d["season"] <= 2024], {}
    for name, clip in (("limit 1 (V6)", 1.), ("no limit", float("inf"))):
        seen = []
        model = SequenceNet(clip=clip).fit(dev, lambda seed, epoch, race, value, norm, seen=seen: seen.append((seed, epoch, race, value, norm)))
        s = np.array(seen)
        out[name] = dict(steps=len(s), median=float(np.median(s[:, 4])), p95=float(np.percentile(s[:, 4], 95)), largest=float(s[:, 4].max()), over_limit=float((s[:, 4] > 1).mean()), over_limit_last_pass=float((s[s[:, 1] == s[:, 1].max(), 4] > 1).mean()),
                         by_pass=[float(np.median(s[s[:, 1] == e, 4])) for e in range(int(s[:, 1].max()) + 1)], last_loss=float(np.mean([v for _, e, v in model.curve if e == max(e for _, e, _ in model.curve)])))
    found, held = folds(data, {"V6 GRU": [SequenceNet], "GRU without a gradient limit": [lambda: SequenceNet(clip=float("inf"))]})
    rows = {m: loss(r["preds"], held) for m, r in found.items()}
    out["folds"] = {m: float(np.mean(v)) for m, v in rows.items()} | dict(difference=paired(rows["GRU without a gradient limit"], rows["V6 GRU"]))
    return out


def by_length(model, d, lengths=(20, 40, 77, 149, 298, 447)):
    """Length of the weight gradient of the full training loss on ever longer races, made by repeating one. Growth would mean exploding gradients."""
    out = {}
    for n in lengths:
        rep = -(-n // len(d["X"]))
        part = dict(d, **{k: np.concatenate([d[k]] * rep)[:n] for k in ("X", "alive", "pit_next")})
        net = model.nets()[0]
        x, alive, laps = pad([(model.standard(part["X"]), part["alive"], None)])
        race_loss(net(x, alive)[0], alive, laps, labels([part])).mean().backward()
        g = torch.cat([p.grad.ravel() for p in net.parameters()])
        out[str(n)] = dict(length=float(g.norm()), finite=bool(torch.isfinite(g).all()))
    return out


def study(data, synthetic):
    model = from_v6(load_model("race_frozen.pkl")["models"]["GRU"])
    monaco = [d for d in data if d["circuit"] == "monaco"]
    fade = {f"{d['race']} {d['season']}": fading(model, d) for d in monaco} | {f"synthetic, {len(d['X']) + 1} laps": fading(model, d) for d in synthetic}
    show = lambda g: dict(half_life=half_life(g), at={str(k): float(g[k]) for k in (1, 2, 5, 10, 20, 40, 76, 148) if k < len(g)})
    every = [half_life(fading(model, d)) for d in data]
    return dict(created_utc=datetime.now(timezone.utc).isoformat(), limit_of_norm=float(np.sqrt(model.hp["hidden"])), norms={f"{d['race']} {d['season']}": norms(model, d) for d in monaco} | {f"synthetic, {len(d['X']) + 1} laps": norms(model, d) for d in synthetic},
                fading={k: show(g) for k, g in fade.items()}, half_life_all_races=dict(races=len(every), median=float(np.median([h if h is not None else 999 for h in every])), longest=max((h for h in every if h is not None), default=None), never_halved=sum(h is None for h in every)),
                windows=windows(model, monaco + data[::8]), first_ten_laps_swapped=early_laps(model, data), clipping=clipping(data), by_length=by_length(model, synthetic[-1]))


def main():
    from scripts.make_synthetic import CASES

    from .features import form_table, frames
    synthetic = []
    for i in (0, 1, 2):  # 90, 100 and 150 laps
        import pandas as pd

        from scripts.make_synthetic import race
        r = race(i + 1, *CASES[i])
        e = pd.DataFrame(r["results"])
        d = frames(e, pd.DataFrame(r["laps"]), "synthetic", form_table(e), total=CASES[i][0])
        final = e.sort_values("driver_number").position.to_numpy()
        synthetic.append(dict({k: v[:CASES[i][0] - 1] if k in ("X", "order", "alive", "cut", "pit_next") else v for k, v in d.items()}, final=final, win=int(final.argmin()), season=2026, race="synthetic"))
    out = rounded(study(dataset(), synthetic))
    (REPORTS / "memory_v7.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "norms"}, indent=1))
    for name, rows in out["norms"].items():
        print(name, " ".join(f"{r['lap']}:{r['norm']:.2f}" for r in rows), "| share at the limit", rows[-1]["full"])


if __name__ == "__main__":
    main()
