"""The race network in plain NumPy, for the server.

PyTorch takes about 540 MB of memory and two seconds to load, here for three networks with 32 hidden units. The arithmetic is short, so it is written out, and
tests/test_backend.py compares it with PyTorch number by number. Training still uses PyTorch.
"""
import numpy as np
from scipy.special import erf, expit

from .predict import GRUNet, softmax

HEADS = 4  # as in predict.make_net


def linear(x, s, name):
    return x @ s[name + ".weight"].T + s[name + ".bias"]


def gru(x, s):
    """[car, lap, hidden] in and out, with the reset, update and new gates of torch.nn.GRU."""
    given = x @ s["gru.weight_ih_l0"].T + s["gru.bias_ih_l0"]
    weight, bias = s["gru.weight_hh_l0"].T, s["gru.bias_hh_l0"]
    size = x.shape[-1]
    h, out = np.zeros((len(x), size), x.dtype), np.empty_like(x)
    for t in range(x.shape[1]):
        a, b = given[:, t], h @ weight + bias
        keep = expit(a[:, size:2 * size] + b[:, size:2 * size])
        new = np.tanh(a[:, 2 * size:] + expit(a[:, :size] + b[:, :size]) * b[:, 2 * size:])
        h = (1 - keep) * new + keep * h
        out[:, t] = h
    return out


def attention(h, alive, s):
    """Every car looks at the cars still running on the same lap."""
    laps, cars, size = h.shape
    parts = np.split(h @ s["att.in_proj_weight"].T + s["att.in_proj_bias"], 3, -1)
    query, key, value = (a.reshape(laps, cars, HEADS, size // HEADS).transpose(0, 2, 1, 3) for a in parts)
    score = query @ key.swapaxes(-1, -2) / np.sqrt(size // HEADS).astype(h.dtype)
    weight = softmax(np.where(alive[:, None, None], score, -1e9))
    return linear((weight @ value).transpose(0, 2, 1, 3).reshape(laps, cars, size), s, "att.out_proj")


def outputs(x, alive, s):
    h = linear(x, s, "inp.0")
    h = (h * .5 * (1 + erf(h / np.sqrt(2)))).astype(x.dtype)
    h = gru(h.transpose(1, 0, 2), s).transpose(1, 0, 2)
    h = h + attention(h, alive, s)
    h = (h - h.mean(-1, keepdims=True)) / np.sqrt(h.var(-1, keepdims=True) + 1e-5) * s["norm.weight"] + s["norm.bias"]
    return linear(h, s, "head.1") + linear(x, s, "skip")


def win(model, X, alive):
    """Win probabilities [lap, car] of a saved race model, before its temperature is applied."""
    if not isinstance(model, GRUNet):
        return model.predict(dict(X=X, alive=alive))["win"]
    x = ((model.scale(X) - model.mean) / model.std).clip(-5, 5).astype(np.float32)
    score = np.mean([outputs(x, alive, s)[..., 0] for s in model.states], 0)
    return softmax(np.where(alive, score, -1e9))
