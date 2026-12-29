"""Race outcome models on real races. Every model maps a race prefix to probabilities over the field.

RankGap  conditional logit on position, gap and laps left (the baseline to beat)
CLogit   conditional logit on all features with progress interactions
GBM      LightGBM win / podium / top-ten / finishing position heads
GRU      PyTorch causal GRU per car with field attention, multi-task heads
"""
import json
from datetime import datetime, timezone

import numpy as np
from scipy.optimize import minimize
from scipy.stats import rankdata

from .config import REPORTS, THREADS, save_model
from .features import FEATURES, dataset
from .trees import plain

EPS = 1e-6
I = {name: i for i, name in enumerate(FEATURES)}
FOLDS = ((22, 30), (30, 38), (38, 46))
HEADS = ("win", "podium", "points")
MASS = dict(win=1, podium=3, points=10)


def softmax(z, axis=-1):
    z = z - z.max(axis=axis, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=axis, keepdims=True)


def fill_to(p, alive, mass):
    """Scale probabilities to a fixed expected count per lap, capped at one. Dead cars get zero."""
    p = np.where(alive, np.clip(p, EPS, 1), 0)
    for _ in range(12):
        fixed = p >= 1
        free = np.where(fixed, 0, p)
        need = mass - fixed.sum(-1, keepdims=True)
        p = np.where(fixed, 1, np.minimum(1, free * need / np.maximum(free.sum(-1, keepdims=True), EPS)))
    return p


def targets(d):
    return dict(win=(d["final"] == 1) * 1.0, podium=(d["final"] <= 3) * 1.0, points=(d["final"] <= 10) * 1.0)


# ---------------------------------------------------------------- conditional logits
def basis_rankgap(X):
    pos, gap, left = X[..., I["pos"]], X[..., I["gap"]], X[..., I["laps_left"]]
    late = X[..., I["progress"]]
    lap_gap = gap / np.sqrt(left + 1)
    return np.stack([pos / 5, pos / 5 * late, np.log1p(gap), lap_gap / 5, np.log1p(gap) * late, pos == 0, (pos == 0) * late], -1)


def basis_full(X):
    late = X[..., I["progress"]]
    form = [X[..., I[k]] for k in ("form_driver", "form_team", "form_grid")]
    pace = [X[..., I[k]] for k in ("pace3", "pace10")]
    tyre = [X[..., I["stops_vs_field"]], X[..., I["since_stop"]] / 20, X[..., I["age_vs_leader"]] / 20]
    grid = X[..., I["grid"]] / 5
    extra = [*form, *[f * (1 - late) for f in form], *pace, *[p * (1 - late) for p in pace], *tyre,
             tyre[0] * (1 - late), grid * (1 - late), np.log1p(X[..., I["gap_ahead"]]), X[..., I["neutral"]] * np.log1p(X[..., I["gap"]])]
    return np.concatenate([basis_rankgap(X), np.stack(extra, -1)], -1)


class CLogit:
    def __init__(self, basis, l2=1.0):
        self.basis, self.l2 = basis, l2

    def fit(self, races):
        raw = np.concatenate([self.basis(d["X"])[d["alive"]] for d in races])
        self.mean, self.std = raw.mean(0), raw.std(0) + 1e-6
        B, W, A = [], [], []
        width = max(d["X"].shape[1] for d in races)
        for d in races:
            b = (self.basis(d["X"]) - self.mean) / self.std
            pad = width - b.shape[1]
            B.append(np.pad(b, ((0, 0), (0, pad), (0, 0))))
            A.append(np.pad(d["alive"], ((0, 0), (0, pad))))
            W.append(np.full(len(b), 1 / len(b)))
        y = np.concatenate([np.full(len(d["X"]), d["win"]) for d in races])
        B, A, W = np.concatenate(B), np.concatenate(A), np.concatenate(W)
        keep = A[np.arange(len(y)), y]
        B, A, W, y = B[keep], A[keep], W[keep], y[keep]

        def loss(w):
            z = np.where(A, B @ w, -1e9)
            p = softmax(z)
            rows = np.arange(len(y))
            value = -(W * np.log(np.maximum(p[rows, y], 1e-12))).sum() + self.l2 * (w @ w) / 2
            grad = np.einsum("r,rcf->f", W, p[..., None] * B) - (W[:, None] * B[rows, y]).sum(0) + self.l2 * w
            return value, grad
        self.w = minimize(loss, np.zeros(B.shape[-1]), jac=True, method="L-BFGS-B").x
        return self

    def score(self, d):
        return np.where(d["alive"], (self.basis(d["X"]) - self.mean) / self.std @ self.w, -1e9)

    def predict(self, d):
        """Podium and points come from Plackett-Luce sampling of the same scores."""
        return plackett(self.score(d))


def plackett(score, draws=2000, seed=7):
    rng = np.random.default_rng(seed)
    t, m = score.shape
    noise = rng.gumbel(size=(draws, m))
    out = dict(win=softmax(score))
    podium, points, position = np.zeros((t, m)), np.zeros((t, m)), np.zeros((t, m))
    for k in range(t):
        z = np.where(score[k] < -1e8, -1e6 - np.arange(m), score[k])
        rank = np.argsort(np.argsort(-(z + noise), axis=1), axis=1)
        podium[k], points[k], position[k] = (rank < 3).mean(0), (rank < 10).mean(0), rank.mean(0) + 1
    out.update(podium=podium, points=points, position=position)
    return out


# ---------------------------------------------------------------- gradient boosting
class GBM:
    def __init__(self, leaves=3, rounds=200, lr=.03, seed=3):
        self.params = dict(num_leaves=leaves, learning_rate=lr, min_data_in_leaf=250, feature_fraction=.7, bagging_fraction=.6,
                           bagging_freq=1, lambda_l2=20, verbose=-1, seed=seed, num_threads=THREADS, deterministic=True, force_row_wise=True)
        self.rounds = rounds

    def fit(self, races):
        import lightgbm as lgb
        X = np.concatenate([d["X"][d["alive"]] for d in races])
        w = np.concatenate([np.full(d["alive"].sum(), 1000 / d["alive"].sum()) for d in races])
        self.models = {}
        for head in (*HEADS, "position"):
            y = np.concatenate([np.broadcast_to(d["final"] if head == "position" else targets(d)[head], d["alive"].shape)[d["alive"]]
                                for d in races]).astype(float)
            objective = "l2" if head == "position" else "binary"
            self.models[head] = plain(lgb.train(dict(self.params, objective=objective), lgb.Dataset(X, y, weight=w, feature_name=FEATURES), self.rounds))
        return self

    def predict(self, d):
        t, m, f = d["X"].shape
        flat = d["X"].reshape(-1, f)
        out = {h: fill_to(self.models[h].predict(flat).reshape(t, m), d["alive"], MASS[h]) for h in HEADS}
        out["position"] = self.models["position"].predict(flat).reshape(t, m)
        return out


# ---------------------------------------------------------------- recurrent network
def make_net(hidden, features):
    from torch import nn

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.inp = nn.Sequential(nn.Linear(features, hidden), nn.GELU(), nn.Dropout(.2))
            self.gru = nn.GRU(hidden, hidden, batch_first=True)
            self.att = nn.MultiheadAttention(hidden, 4, dropout=.1, batch_first=True)
            self.norm = nn.LayerNorm(hidden)
            self.head = nn.Sequential(nn.Dropout(.2), nn.Linear(hidden, 5))
            self.skip = nn.Linear(features, 5)

        def forward(self, x, alive):  # [lap, car, feature] for one race
            h = self.inp(x).transpose(0, 1)
            h = self.gru(h)[0].transpose(0, 1)
            a = self.att(h, h, h, key_padding_mask=~alive, need_weights=False)[0]
            return self.head(self.norm(h + a)) + self.skip(x)
    return Net()


def read(o, alive):
    """Chances from the network outputs [lap, car, output]. Every lap is read on its own."""
    sig = 1 / (1 + np.exp(-o))
    out = dict(win=softmax(np.where(alive, o[..., 0], -1e9)))
    out["podium"], out["points"] = (fill_to(sig[..., h], alive, MASS[HEADS[h]]) for h in (1, 2))
    out["position"] = plackett(np.where(alive, o[..., 3], -1e9), 400)["position"]
    out["pit"] = np.where(alive, sig[..., 4], 0)
    return out


class GRUNet:
    """Three seeds averaged. Uses CUDA with mixed precision when present, CPU otherwise."""
    def __init__(self, hidden=32, epochs=8, lr=2e-3, seeds=(1, 2, 3), decay=.02, device=None):
        self.hp = dict(hidden=hidden, epochs=epochs, lr=lr, seeds=seeds, decay=decay)
        self.device = device

    @staticmethod
    def scale(X):
        z = X.astype(np.float32).copy()
        for k in ("gap", "gap_ahead", "gap_behind", "gap_per_lap", "stale"):
            z[..., I[k]] = np.log1p(z[..., I[k]])
        return z

    def fit(self, races, log=None):
        import torch
        import torch.nn.functional as F
        torch.set_num_threads(THREADS)
        device = self.device or ("cuda" if torch.cuda.is_available() else "cpu")
        amp = device == "cuda"
        flat = np.concatenate([self.scale(d["X"])[d["alive"]] for d in races])
        self.mean, self.std = flat.mean(0), flat.std(0) + 1e-3
        packs = []
        for d in races:
            y = np.stack([targets(d)[h] for h in HEADS], -1)
            packs.append([torch.tensor(v, device=device) for v in (
                ((self.scale(d["X"]) - self.mean) / self.std).clip(-5, 5), d["alive"], y.astype(np.float32),
                np.argsort(d["final"]).copy(), np.nan_to_num(d["pit_next"], nan=-1).astype(np.float32))])
        self.states, self.curve = [], []
        for seed in self.hp["seeds"]:
            torch.manual_seed(seed)
            rng = np.random.default_rng(seed)
            net = make_net(self.hp["hidden"], len(FEATURES)).to(device)
            opt = torch.optim.AdamW(net.parameters(), lr=self.hp["lr"], weight_decay=self.hp["decay"])
            steps = self.hp["epochs"] * len(packs)
            sched = torch.optim.lr_scheduler.OneCycleLR(opt, self.hp["lr"], total_steps=steps)
            scaler = torch.amp.GradScaler("cuda", enabled=amp)
            for epoch in range(self.hp["epochs"]):
                net.train()
                total = 0.
                for j in rng.permutation(len(packs)):
                    x, alive, y, order, pit = packs[j]
                    with torch.autocast(device, enabled=amp):
                        o = net(x, alive).float()
                    valid = alive[:, d_win(y)]
                    logp = F.log_softmax(o[..., 0].masked_fill(~alive, -1e4), -1)
                    loss = -logp[valid, d_win(y)].mean()
                    for h in (1, 2):
                        loss = loss + .5 * F.binary_cross_entropy_with_logits(o[..., h][alive], y[:, h].expand_as(alive)[alive])
                    s = o[..., 3].masked_fill(~alive, -30)[:, order]  # Plackett-Luce ranking likelihood
                    loss = loss + .05 * (torch.logcumsumexp(s.flip(-1), -1).flip(-1) - s).mean(0).sum()
                    known = pit >= 0
                    loss = loss + .5 * F.binary_cross_entropy_with_logits(o[..., 4][known], pit[known])
                    opt.zero_grad()
                    scaler.scale(loss).backward()
                    scaler.unscale_(opt)
                    torch.nn.utils.clip_grad_norm_(net.parameters(), 1.)
                    scaler.step(opt)
                    scaler.update()
                    sched.step()
                    total += float(loss.detach())
                self.curve.append((seed, epoch, total / len(packs)))
            self.states.append({k: v.detach().cpu().numpy() for k, v in net.state_dict().items()})
        self.device_used = device
        return self

    def nets(self):
        import torch
        out = []
        for state in self.states:
            net = make_net(self.hp["hidden"], len(FEATURES))
            net.load_state_dict({k: torch.tensor(v) for k, v in state.items()})
            out.append(net.eval())
        return out

    def predict(self, d):
        import torch
        torch.set_num_threads(THREADS)
        if not hasattr(self, "_nets"):
            self._nets = self.nets()
        x = torch.tensor(((self.scale(d["X"]) - self.mean) / self.std).clip(-5, 5))
        with torch.no_grad():
            return read(np.mean([n(x, torch.tensor(d["alive"])).numpy() for n in self._nets], 0), d["alive"])

    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k != "_nets"}


def d_win(y):
    return int(y[:, 0].argmax())


# ---------------------------------------------------------------- baselines without fitting
SLOTS = 30  # cars from place 30 on share the last cell of the tables below


def slot(place):
    return np.minimum(np.asarray(place).astype(int), SLOTS - 1)


class Leader:
    """Fixed table: how often the car in each running position has gone on to win."""
    def fit(self, races):
        count, wins = np.ones(SLOTS), np.full(SLOTS, .02)
        for d in races:
            pos = slot(d["X"][..., 0])
            np.add.at(count, pos.ravel(), 1 / len(pos))
            np.add.at(wins, pos[:, d["win"]], 1 / len(pos))
        self.table = wins / count
        return self

    def predict(self, d):
        return plackett(np.where(d["alive"], np.log(self.table[slot(d["X"][..., 0])]), -1e9), 400)


class Grid(Leader):
    def fit(self, races):
        count, wins = np.ones(SLOTS), np.full(SLOTS, .05)
        for d in races:
            np.add.at(count, slot(d["grid"]), 1)
            wins[slot(d["grid"][d["win"]])] += 1
        self.table = wins / count
        return self

    def predict(self, d):
        score = np.broadcast_to(np.log(self.table[slot(d["grid"])]), d["alive"].shape)
        return plackett(np.where(d["alive"], score, -1e9), 400)


FACTORY = {
    "Grid": Grid, "Leader": Leader,
    "RankGap": lambda: CLogit(basis_rankgap, .03),
    "CLogit": lambda: CLogit(basis_full, 3.),
    "GBM": GBM,
    "GRU": GRUNet,
}


# ---------------------------------------------------------------- calibration and metrics
def temper(p, alive, T):
    q = np.where(alive, np.clip(p, 1e-9, 1) ** (1 / T), 0)
    return q / q.sum(-1, keepdims=True)


def fit_temperature(pairs):
    grid = np.exp(np.linspace(np.log(.5), np.log(3), 60))
    return float(min(grid, key=lambda T: np.mean([nll(temper(p, d["alive"], T), d).mean() for p, d in pairs])))


def lift(p, d):
    """Move win chance to the car in the lead over the last five planned laps, where the network is too careful. The rule and its one trial: docs/LATE_RACE.md."""
    left = d["X"][..., FEATURES.index("laps_left")].max(1)
    w = np.where(left <= 5, .85 / (1 + left) ** 2, 0.)[:, None]
    lead = np.arange(p.shape[1])[None] == np.where(d["alive"], d["order"], 10_000).argmin(1)[:, None]
    return (1 - w) * p + w * lead


def nll(p, d):
    # A winner that looked retired is charged the floor. It is never dropped from scoring.
    return -np.log(np.maximum(p[:, d["win"]], 1e-4))


def race_scores(p, d):
    y, loss = targets(d), nll(p["win"], d)
    third = [float(v.mean()) for v in np.array_split(loss, 3)]
    alive = d["alive"]
    mae = np.abs(p["position"] - d["final"])[alive].mean()
    return dict(nll=float(loss.mean()), early=third[0], middle=third[1], late=third[2],
                brier=float(((p["win"] - y["win"]) ** 2).sum(-1).mean()), top1=float((p["win"].argmax(-1) == d["win"]).mean()),
                podium_brier=float(((p["podium"] - y["podium"]) ** 2).mean()), points_brier=float(((p["points"] - y["points"]) ** 2).mean()),
                position_mae=float(mae), order_mae=float(np.abs(d["order"] - d["final"])[alive].mean()))


def lap_scores(p, d):
    """The scores of every snapshot of one race, each [lap]. Places are judged for the cars still running."""
    y, alive, win = targets(d), d["alive"], p["win"]
    out = dict(nll=nll(win, d), brier=((win - y["win"]) ** 2).sum(-1), top1=(win.argmax(-1) == d["win"]) * 1., top3=((win > win[:, [d["win"]]]).sum(-1) < 3) * 1.)
    if "position" in p:
        out["place_error"] = np.where(alive, np.abs(p["position"] - d["final"]), 0).sum(-1) / alive.sum(-1)
        out["rank"] = np.array([rank_correlation(a[m], d["final"][m]) for a, m in zip(p["position"], alive)])
    return out


def rank_correlation(a, b):
    """Spearman. 1 is the right order, 0 is no better than chance."""
    a, b = rankdata(a), rankdata(b)
    return float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 0.


def calibration(preds, races, head="win", bins=10):
    p = np.concatenate([q[head][d["alive"]] for q, d in zip(preds, races)])
    y = np.concatenate([np.broadcast_to(targets(d)[head], d["alive"].shape)[d["alive"]] for d in races])
    w = np.concatenate([np.full(d["alive"].sum(), 1 / len(d["X"])) for d in races])
    index = np.minimum((p * bins).astype(int), bins - 1)
    rows = [dict(predicted=float(np.average(p[index == b], weights=w[index == b])), observed=float(np.average(y[index == b], weights=w[index == b])),
                 weight=float(w[index == b].sum() / w.sum())) for b in range(bins) if (index == b).any()]
    return dict(ece=sum(r["weight"] * abs(r["predicted"] - r["observed"]) for r in rows), bins=rows)


def paired(a, b, draws=10000, seed=11):
    diff = np.asarray(a) - np.asarray(b)
    boot = np.random.default_rng(seed).choice(diff, (draws, len(diff))).mean(1)
    return dict(mean=float(diff.mean()), low=float(np.percentile(boot, 2.5)), high=float(np.percentile(boot, 97.5)),
                races_better=int((diff < 0).sum()), races=len(diff))


def widened(diffs, draws=10000, seed=11):
    """95% intervals that hold for all rows at once: race bootstrap of the largest t-value. `diffs` is [candidate, race]."""
    D = np.asarray(diffs, float)
    root = np.sqrt(D.shape[1])
    middle, error = D.mean(1), D.std(1, ddof=1) / root
    pick = np.random.default_rng(seed).integers(0, D.shape[1], (draws, D.shape[1]))
    largest = np.zeros(draws)
    for row, m in zip(D, middle):
        b = row[pick]
        largest = np.maximum(largest, np.abs(b.mean(1) - m) / np.maximum(b.std(1, ddof=1) / root, 1e-12))
    c = float(np.percentile(largest, 95))
    return middle - c * error, middle + c * error, c


def blend(preds):
    return {k: np.mean([p[k] for p in preds], 0) for k in (*HEADS, "position")}


def summarise(preds, races, base):
    by_race = {m: [race_scores(p, d) for p, d in zip(ps, races)] for m, ps in preds.items()}
    out = {}
    for m, rows in by_race.items():
        out[m] = {k: float(np.mean([r[k] for r in rows])) for k in rows[0]}
        out[m]["vs_baseline"] = paired([r["nll"] for r in rows], [r["nll"] for r in by_race[base]])
        out[m]["calibration"] = {h: calibration(preds[m], races, h) for h in HEADS}
        out[m]["by_race"] = [dict(season=d["season"], round=d["round"], race=d["race"], nll=r["nll"], top1=r["top1"]) for r, d in zip(rows, races)]
    return out


def develop(data, names=tuple(FACTORY), verbose=print):
    """Expanding-window folds inside 2023-2024. Returns out-of-fold predictions."""
    dev = [d for d in data if d["season"] <= 2024]
    oof, held = {m: [] for m in names}, []
    for train, stop in FOLDS:
        held += dev[train:stop]
        for m in names:
            model = FACTORY[m]().fit(dev[:train])
            oof[m] += [model.predict(d) for d in dev[train:stop]]
    return oof, held


def apply_temperature(preds, races, T):
    return [dict(p, win=temper(p["win"], d["alive"], T)) for p, d in zip(preds, races)]


def study():
    """The pre-registered run. See docs/VALIDATION_PROTOCOL.md."""
    data = dataset()
    dev = [d for d in data if d["season"] <= 2024]
    oof, held = develop(data)
    T = {m: fit_temperature([(p["win"], d) for p, d in zip(ps, held)]) for m, ps in oof.items()}
    oof = {m: apply_temperature(ps, held, T[m]) for m, ps in oof.items()}
    oof["Blend"] = [blend(ps) for ps in zip(oof["CLogit"], oof["GBM"], oof["GRU"])]
    fold = summarise(oof, held, "RankGap")
    chosen = min((m for m in fold if m not in ("Grid", "Leader")), key=lambda m: fold[m]["nll"])
    fitted = {m: FACTORY[m]().fit(dev) for m in FACTORY}
    report = dict(created_utc=datetime.now(timezone.utc).isoformat(), protocol="docs/VALIDATION_PROTOCOL.md", temperature=T, chosen=chosen,
                  races=dict(development=len(dev)), development=fold, tests={}, features=FEATURES)

    def score(models, races):
        preds = {m: apply_temperature([model.predict(d) for d in races], races, T[m]) for m, model in models.items()}
        preds["Blend"] = [blend(ps) for ps in zip(preds["CLogit"], preds["GBM"], preds["GRU"])]
        return preds
    for season in (2025, 2026):
        races = [d for d in data if d["season"] == season]
        report["races"][str(season)] = len(races)
        report["tests"][str(season)] = summarise(score(fitted, races), races, "RankGap")
    refit = {m: FACTORY[m]().fit([d for d in data if d["season"] <= 2025]) for m in FACTORY}
    last = [d for d in data if d["season"] == 2026]
    report["tests"]["2026_refit"] = summarise(score(refit, last), last, "RankGap")
    save_model("race_frozen.pkl", dict(models=fitted, temperature=T, chosen=chosen, trained_on="2023-2024"))
    save_model("race_refit.pkl", dict(models=refit, temperature=T, chosen=chosen, trained_on="2023-2025"))
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "race_model.json").write_text(json.dumps(report, indent=1))
    return report


def table(block):
    cols = ("nll", "early", "middle", "late", "brier", "top1", "podium_brier", "points_brier", "position_mae")
    print(f"{'':9}" + "".join(f"{c[:9]:>10}" for c in cols) + "   vs RankGap [95% CI]")
    for m, r in block.items():
        v = r["vs_baseline"]
        print(f"{m:9}" + "".join(f"{r[c]:10.3f}" for c in cols) + f"   {v['mean']:+.3f} [{v['low']:+.3f}, {v['high']:+.3f}] {v['races_better']}/{v['races']}")


def main():
    result = study()
    print("chosen on development folds:", result["chosen"])
    print("DEVELOPMENT")
    table(result["development"])
    for name, block in result["tests"].items():
        print("TEST", name)
        table(block)


if __name__ == "__main__":
    from pitwall import predict  # classes must pickle as pitwall.predict, not __main__
    predict.main()
