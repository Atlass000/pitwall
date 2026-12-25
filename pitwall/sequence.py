"""Networks that read a race lap by lap, for races of any length and any grid.

Shapes   x [race, lap, car, input]   alive [race, lap, car]   laps [race, lap]
alive    cars still running. Only they get a chance and only they are looked at by the others. A padded car never runs
laps     laps that exist. False for padding after a shorter race and for a lap the provider lost, where the memory waits
No part has a longest race: the recurrent cores keep a state, the convolutions see 256 laps and the Transformer has no table of positions.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from .config import THREADS
from .features import FEATURES
from .predict import HEADS, GRUNet, plackett, read, targets

AHEAD = 5  # laps the extra tasks look ahead
WIN, PODIUM, POINTS, RANK, PIT = range(5)


# ---------------------------------------------------------------- memory of one car over the laps, [car, lap, hidden]
class Convolutions(nn.Module):
    def __init__(self, hidden, reach=(1, 2, 4, 8, 16, 32, 64, 128)):
        super().__init__()
        self.reach = reach
        self.layers = nn.ModuleList(nn.Conv1d(hidden, hidden, 2, dilation=r) for r in reach)

    def forward(self, h):
        h = h.transpose(1, 2)
        for r, layer in zip(self.reach, self.layers):
            h = h + F.gelu(layer(F.pad(h, (r, 0))))  # padding on the left only, so nothing comes from later laps
        return h.transpose(1, 2)


class Attention(nn.Module):
    """Two causal layers. Older laps lose weight with their distance in laps, at a fixed rate per head, so there is no position table."""
    def __init__(self, hidden, heads=4, layers=2):
        super().__init__()
        self.heads = heads
        self.blocks = nn.ModuleList(nn.ModuleDict(dict(a=nn.LayerNorm(hidden), qkv=nn.Linear(hidden, 3 * hidden), out=nn.Linear(hidden, hidden), b=nn.LayerNorm(hidden),
                                                       ff=nn.Sequential(nn.Linear(hidden, 2 * hidden), nn.GELU(), nn.Linear(2 * hidden, hidden)))) for _ in range(layers))

    def forward(self, h):
        n, T, H = h.shape
        back = torch.arange(T, device=h.device)
        back = back[:, None] - back[None]
        slope = 2. ** -torch.arange(1, self.heads + 1, device=h.device)
        bias = torch.where(back < 0, -torch.inf, -back * slope[:, None, None].to(h.dtype))
        for b in self.blocks:
            q, k, v = b["qkv"](b["a"](h)).view(n, T, 3, self.heads, H // self.heads).permute(2, 0, 3, 1, 4)
            h = h + b["out"](F.scaled_dot_product_attention(q, k, v, attn_mask=bias[None].to(q.dtype)).transpose(1, 2).reshape(n, T, H))
            h = h + b["ff"](b["b"](h))
        return h


class Pairs(nn.Module):
    """Graph attention: every running car is linked to every other, and the weight of a link also depends on the difference in position and gap."""
    def __init__(self, hidden, heads=4):
        super().__init__()
        self.heads = heads
        self.qkv, self.out = nn.Linear(hidden, 3 * hidden), nn.Linear(hidden, hidden)
        self.link = nn.Sequential(nn.Linear(3, 16), nn.GELU(), nn.Linear(16, heads))

    def forward(self, h, keep, place):
        n, C, H = h.shape
        q, k, v = self.qkv(h).view(n, C, 3, self.heads, H // self.heads).permute(2, 0, 3, 1, 4)
        d = place[:, None] - place[:, :, None]  # [row, car, other, (position, log gap)]
        bias = self.link(torch.cat([d, d[..., 1:].abs()], -1)).permute(0, 3, 1, 2)
        bias = bias.masked_fill(~keep[:, None, None], -torch.inf)
        return self.out(F.scaled_dot_product_attention(q, k, v, attn_mask=bias, dropout_p=.1 if self.training else 0.).transpose(1, 2).reshape(n, C, H))


class Net(nn.Module):
    """One memory per car with shared weights, then attention across the field. core = gru, mix = attention is the V6 network."""
    def __init__(self, features=len(FEATURES), hidden=32, core="gru", mix="attention", outputs=5):
        super().__init__()
        self.inp = nn.Sequential(nn.Linear(features, hidden), nn.GELU(), nn.Dropout(.2))
        self.core = dict(gru=lambda: nn.GRU(hidden, hidden, batch_first=True), lstm=lambda: nn.LSTM(hidden, hidden, batch_first=True),
                         tcn=lambda: Convolutions(hidden), transformer=lambda: Attention(hidden))[core]()
        self.att = nn.MultiheadAttention(hidden, 4, dropout=.1, batch_first=True) if mix == "attention" else Pairs(hidden)
        self.norm = nn.LayerNorm(hidden)
        self.head = nn.Sequential(nn.Dropout(.2), nn.Linear(hidden, outputs))
        self.skip = nn.Linear(features, outputs)

    def remember(self, h, laps, state):
        """[race, lap, car, hidden] to the same shape, each car reading its own past. Laps that do not exist are closed up first."""
        B, T, C, H = h.shape
        whole = bool(laps.all())
        if not whole:
            order = torch.argsort((~laps).to(torch.uint8), dim=1, stable=True)[:, :, None, None].expand_as(h)
            h = h.gather(1, order)
        flat = h.transpose(1, 2).reshape(B * C, T, H)
        if not isinstance(self.core, nn.RNNBase):
            out = self.core(flat)
        elif whole:
            out, state = self.core(flat, state)
        else:
            count = laps.sum(1).repeat_interleave(C).cpu()  # a race without any lap in this batch would have no state
            packed, state = self.core(nn.utils.rnn.pack_padded_sequence(flat, count, batch_first=True, enforce_sorted=False), state)
            out = nn.utils.rnn.pad_packed_sequence(packed, batch_first=True, total_length=T)[0]
        out = out.reshape(B, C, T, H).transpose(1, 2)
        return (out if whole else torch.zeros_like(out).scatter(1, order, out)), state

    def forward(self, x, alive, laps=None, state=None):
        """Returns [race, lap, car, output] and the state after the last lap (recurrent cores only)."""
        B, T, C, _ = x.shape
        laps = torch.ones(B, T, dtype=torch.bool, device=x.device) if laps is None else laps
        h, state = self.remember(self.inp(x), laps, state)
        h = h.flatten(0, 1)
        keep = (alive & laps[..., None]).flatten(0, 1)
        keep = keep | (~keep.any(1, keepdim=True) & (torch.arange(C, device=x.device) == 0))  # attention over nobody is undefined, and such a row is masked anyway
        a = self.att(h, h, h, key_padding_mask=~keep, need_weights=False)[0] if isinstance(self.att, nn.MultiheadAttention) else self.att(h, keep, x[..., :2].flatten(0, 1))
        return self.head(self.norm(h + a)).view(B, T, C, -1) + self.skip(x), state


# ---------------------------------------------------------------- batches
def pad(items):
    """Races of different length and grid as one batch. Each item is (x [lap, car, input], alive [lap, car], laps [lap] or None)."""
    T, C = max(len(x) for x, *_ in items), max(x.shape[1] for x, *_ in items)
    X = np.zeros((len(items), T, C, items[0][0].shape[2]), np.float32)
    alive, laps = np.zeros((len(items), T, C), bool), np.zeros((len(items), T), bool)
    for i, (x, a, known) in enumerate(items):
        t, c = a.shape
        X[i, :t, :c], alive[i, :t, :c], laps[i, :t] = x, a, True if known is None else known
    return torch.from_numpy(X), torch.from_numpy(alive), torch.from_numpy(laps)


def ahead(d, laps=AHEAD):
    """Position and gap of each car some laps later, scaled like the inputs. Labels only: they look ahead by design. NaN where unknown."""
    y = np.full((*d["alive"].shape, 2), np.nan, np.float32)
    now, later = d["alive"][:-laps], d["alive"][laps:]
    value = np.stack([d["X"][laps:, :, 0] / 10, np.log1p(d["X"][laps:, :, 1]) / 2], -1)
    y[:-laps] = np.where((now & later)[..., None], value, np.nan)
    return y


def labels(items):
    """Targets of a batch, padded like the inputs."""
    T, C = max(len(d["X"]) for d in items), max(d["X"].shape[1] for d in items)
    out = dict(win=torch.tensor([d["win"] for d in items]), heads=torch.zeros(len(items), C, 3), order=torch.arange(C).repeat(len(items), 1), cars=torch.zeros(len(items), C, dtype=torch.bool),
               pit=torch.full((len(items), T, C), float("nan")), ahead=torch.full((len(items), T, C, 2), float("nan")))
    for i, d in enumerate(items):
        t, c = d["alive"].shape
        out["heads"][i, :c] = torch.from_numpy(np.stack([targets(d)[h] for h in HEADS], -1).astype(np.float32))
        out["order"][i, :c] = torch.from_numpy(np.argsort(d["final"]).copy())  # padded cars stay behind the real ones
        out["cars"][i, :c] = True
        out["pit"][i, :t, :c] = torch.from_numpy(d["pit_next"].astype(np.float32))
        out["ahead"][i, :t, :c] = torch.from_numpy(ahead(d))
    return out


def mean(value, mask):
    """Mean over the marked cells of each race, zero where a race has none."""
    axes = tuple(range(1, value.dim()))
    return torch.where(mask, value, 0).sum(axes) / mask.sum(axes).clamp(min=1)


def race_loss(o, alive, laps, y, extra=0., only_win=False):
    """The V6 loss, one value per race. Laps and cars that do not exist add nothing."""
    B, T, C, _ = o.shape
    rows, alive = torch.arange(B, device=o.device), alive & laps[..., None]
    valid = alive[rows, :, y["win"]]
    loss = mean(-F.log_softmax(o[..., WIN].masked_fill(~alive, -1e4), -1)[rows, :, y["win"]], valid)
    if only_win:
        return loss
    for h in (PODIUM, POINTS):
        loss = loss + .5 * mean(F.binary_cross_entropy_with_logits(o[..., h], y["heads"][:, None, :, h].expand(B, T, C), reduction="none"), alive)
    order = y["order"][:, None].expand(B, T, C)
    s = o[..., RANK].masked_fill(~alive, -30).masked_fill(~y["cars"][:, None], -1e4).gather(-1, order)  # Plackett-Luce ranking likelihood
    term = torch.logcumsumexp(s.flip(-1), -1).flip(-1) - s
    loss = loss + .05 * y["cars"].sum(1) * mean(term, (y["cars"][:, None] & laps[..., None]).expand(B, T, C).gather(-1, order))
    known = torch.isfinite(y["pit"]) & laps[..., None]
    loss = loss + .5 * mean(F.binary_cross_entropy_with_logits(o[..., PIT], torch.where(known, y["pit"], 0), reduction="none"), known)
    if extra:
        known = torch.isfinite(y["ahead"]) & laps[..., None, None]
        loss = loss + extra * mean(F.smooth_l1_loss(o[..., 5:], torch.where(known, y["ahead"], 0), reduction="none", beta=.2), known)
    return loss


# ---------------------------------------------------------------- the same recipe as V6 with other parts
class SequenceNet(GRUNet):
    def __init__(self, core="gru", mix="attention", hidden=32, epochs=8, lr=2e-3, seeds=(1, 2, 3), decay=.02, extra=0., only_win=False, clip=1., drop=()):
        self.hp = dict(core=core, mix=mix, hidden=hidden, epochs=epochs, lr=lr, seeds=seeds, decay=decay, extra=extra, only_win=only_win, clip=clip, drop=drop)

    def make(self):
        h = self.hp
        return Net(hidden=h["hidden"], core=h["core"], mix=h["mix"], outputs=7 if h["extra"] else 5)

    def standard(self, X):
        z = ((self.scale(X) - self.mean) / self.std).clip(-5, 5)
        z[..., list(self.hp["drop"])] = 0  # inputs left out in an ablation
        return z

    def fit(self, races, log=None):
        torch.set_num_threads(THREADS)
        flat = np.concatenate([self.scale(d["X"])[d["alive"]] for d in races])
        self.mean, self.std = flat.mean(0), flat.std(0) + 1e-3
        packs = [(*pad([(self.standard(d["X"]), d["alive"], None)]), labels([d])) for d in races]
        self.states, self.curve = [], []
        for seed in self.hp["seeds"]:
            torch.manual_seed(seed)
            rng = np.random.default_rng(seed)
            net = self.make()
            opt = torch.optim.AdamW(net.parameters(), lr=self.hp["lr"], weight_decay=self.hp["decay"])
            sched = torch.optim.lr_scheduler.OneCycleLR(opt, self.hp["lr"], total_steps=self.hp["epochs"] * len(packs))
            for epoch in range(self.hp["epochs"]):
                net.train()
                total = 0.
                for j in rng.permutation(len(packs)):
                    x, alive, laps, y = packs[j]
                    loss = race_loss(net(x, alive)[0], alive, laps, y, self.hp["extra"], self.hp["only_win"]).mean()
                    opt.zero_grad()
                    loss.backward()
                    norm = nn.utils.clip_grad_norm_(net.parameters(), self.hp["clip"])
                    opt.step()
                    sched.step()
                    total += float(loss.detach())
                    if log:
                        log(seed, epoch, int(j), float(loss.detach()), float(norm))
                self.curve.append((seed, epoch, total / len(packs)))
            self.states.append({k: v.detach().numpy() for k, v in net.state_dict().items()})
        return self

    def nets(self):
        out = []
        for state in self.states:
            net = self.make()
            net.load_state_dict({k: torch.from_numpy(np.array(v)) for k, v in state.items()})
            out.append(net.eval())
        return out

    def raw(self, items):
        """Mean output of the seeds for a batch of (X, alive, laps)."""
        torch.set_num_threads(THREADS)
        if not hasattr(self, "_nets"):
            self._nets = self.nets()
        x, alive, laps = pad([(self.standard(X), a, known) for X, a, known in items])
        with torch.no_grad():
            return np.mean([n(x, alive, laps)[0].numpy() for n in self._nets], 0), alive.numpy(), laps.numpy()

    def predict(self, d):
        o, alive, _ = self.raw([(d["X"], d["alive"], None)])
        return plackett(np.where(alive[0], o[0, ..., WIN], -1e9), 400) if self.hp.get("only_win") else read(o[0], alive[0])

    def predict_batch(self, races):
        """The same chances as one race at a time, from one pass over all of them. A lap marked as lost in `laps` has no chances (NaN)."""
        o, alive, laps = self.raw([(d["X"], d["alive"], d.get("laps")) for d in races])
        out = []
        for i, d in enumerate(races):
            t, c = d["alive"].shape
            p = read(o[i, :t, :c], alive[i, :t, :c])
            out.append({k: np.where(laps[i, :t, None], v, np.nan) for k, v in p.items()})
        return out


def from_v6(model):
    """The weights of a V6 `GRUNet` in the network above, so batches and streaming can be used with the frozen model."""
    new = SequenceNet(hidden=model.hp["hidden"])
    new.mean, new.std = model.mean, model.std
    new.states = [{k.replace("gru.", "core."): v for k, v in s.items()} for s in model.states]
    return new


# ---------------------------------------------------------------- one lap at a time
def fingerprint(model):
    h = hashlib.sha256(np.concatenate([model.mean, model.std]).tobytes())
    for state in model.states:
        for k in sorted(state):
            h.update(k.encode() + np.ascontiguousarray(state[k]).tobytes())
    return h.hexdigest()[:16]


class Stream:
    """A race as it happens. A new lap updates a small state per car, so lap 150 costs what lap 2 costs.

    The state belongs to one race. A step with another race key drops it. A step back in the same race is refused, because the
    memory cannot forget a lap: restore an earlier state or start again. Laps left out are listed in `lost`.
    """
    def __init__(self, model):
        self.model = model if isinstance(model, SequenceNet) else from_v6(model)
        if self.model.hp["core"] not in ("gru", "lstm"):
            raise ValueError("Only recurrent networks carry a state from lap to lap")
        self.nets, self.key = self.model.nets(), fingerprint(self.model)
        self.reset()

    def reset(self):
        self.race, self.cars, self.lap, self.lost, self.state = None, None, 0, [], [None] * len(self.nets)

    def step(self, race, cars, lap, X, alive):
        """X [car, input] and alive [car] of the snapshot after `lap`. Returns the chances of every car."""
        race, cars = str(race), [str(c) for c in cars]
        if race != self.race:
            self.reset()
            self.race, self.cars = race, cars
        if cars != self.cars:
            raise ValueError("The entrants or their order changed during the race")
        if lap <= self.lap:
            raise ValueError(f"Lap {lap} does not follow lap {self.lap}")
        torch.set_num_threads(THREADS)
        self.lost += range(self.lap + 1, lap)
        x, keep = torch.from_numpy(self.model.standard(np.asarray(X))[None, None]), torch.from_numpy(np.asarray(alive, bool)[None, None])
        with torch.no_grad():
            out = [n(x, keep, None, h) for n, h in zip(self.nets, self.state)]
        self.state, self.lap = [s for _, s in out], int(lap)
        return {k: v[0] for k, v in read(np.mean([o.numpy()[0] for o, _ in out], 0), np.asarray(alive, bool)[None]).items()}

    def save(self, path):
        """State of the race on disk, without pickle. Written beside the target first, so a crash leaves the old file."""
        parts = {f"h{i}_{j}": t.numpy() for i, s in enumerate(self.state) for j, t in enumerate(s if isinstance(s, tuple) else (s,))} if self.lap else {}
        path = Path(path)
        temp = path.with_suffix(".part.npz")
        np.savez(temp, about=json.dumps(dict(race=self.race, cars=self.cars, lap=self.lap, lost=self.lost, model=self.key)), **parts)
        temp.replace(path)

    @classmethod
    def load(cls, model, path):
        s = cls(model)
        with np.load(path, allow_pickle=False) as z:
            about = json.loads(str(z["about"]))
            if about["model"] != s.key:
                raise ValueError("This state was made by another model")
            s.race, s.cars, s.lap, s.lost = about["race"], about["cars"], about["lap"], about["lost"]
            if s.lap:
                parts = [[torch.from_numpy(z[f"h{i}_{j}"]) for j in range(2) if f"h{i}_{j}" in z] for i in range(len(s.nets))]
                s.state = [tuple(p) if len(p) == 2 else p[0] for p in parts]
        return s


def stream(model, d, race="race", upto=None):
    """Feed a whole race lap by lap. Same shape as `predict`."""
    s, rows = Stream(model), []
    for k in range(upto or len(d["X"])):
        rows.append(s.step(race, d.get("numbers", range(d["X"].shape[1])), k + 1, d["X"][k], d["alive"][k]))
    return {h: np.stack([r[h] for r in rows]) for h in rows[0]}
