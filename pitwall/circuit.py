"""Circuit outlines, and where each car was around the lap.

Outlines: github.com/bacinger/f1-circuits (MIT), projected to metres by scripts/make_circuits.py.
Car positions are estimated. The archive has no car locations, except five minutes of one race, which are used here to check the estimate and to read the height of that track.
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

FILE = Path(__file__).with_name("circuits.json")
GPS = ("albert_park", 9693)  # the one circuit and session with recorded locations
UNITS = 10.                  # the feed counts tenths of a metre: the outline fits at a scale of 0.997
MAX_RMS = 10.                # metres. A worse fit than this and the height is not used


@lru_cache(maxsize=1)
def outlines():
    return json.loads(FILE.read_text(encoding="utf8"))


def length(x, y):
    """Metres around the closed outline."""
    return float(np.hypot(np.diff(np.r_[x, x[0]]), np.diff(np.r_[y, y[0]])).sum())


def positions(end, distance):
    """At each lap end of the first car: how many laps behind it every car is, and the gap in seconds for cars on the same lap.

    end[car, k] is when the car finished lap k, in seconds. A car that reaches the line g seconds after the first car is placed g / (first car's lap time) of a lap behind.
    One lap time for all keeps the cars in their true order. NaN once a car stops being timed. A missing time is bridged by the next one.
    Every car is taken to start lap 1 from the line. The grid is up to about 200 m long, which this ignores.
    """
    first = np.array([np.nanmin(c) if np.isfinite(c).any() else np.nan for c in end[:, 1:distance + 1].T])
    stop = np.isnan(first).argmax() if np.isnan(first).any() else len(first)
    first = first[:stop]
    usual = float(np.median(np.diff(first)))
    end = end.copy()
    end[:, 0] = min(0, first[0] - usual) if first[0] < usual / 2 else 0  # some archives have no time for the start itself
    lap = np.diff(np.r_[end[0, 0], first])
    behind, gap, parked = (np.full((len(first), len(end)), np.nan) for _ in range(3))
    for k, t in enumerate(first, 1):
        for i, row in enumerate(end):
            if row[k] == t:
                behind[k - 1, i] = gap[k - 1, i] = parked[k - 1, i] = 0
                continue
            seen = np.nonzero(np.isfinite(row))[0]
            past, later = seen[row[seen] <= t], seen[row[seen] > t]
            if len(past) and len(later):
                done = later[0] - (row[later[0]] - t) / lap[k - 1]
                parked[k - 1, i] = done < past[-1]  # slower than a full lap: it cannot be before a line it has crossed
                behind[k - 1, i] = k - max(done, past[-1])
                if later[0] == k:
                    gap[k - 1, i] = row[k] - t
        if k > 1:
            behind[k - 1] = np.minimum(behind[k - 1], behind[k - 2] + 1)  # nobody drives backwards
    return first, behind, gap, parked == 1


def progress(first, behind, t):
    """Laps completed by each car at time t, moving evenly between the lap ends. What the page draws while it plays."""
    k = int(np.clip(np.searchsorted(first, t, "right") - 1, 0, len(first) - 2))
    f = (t - first[k]) / (first[k + 1] - first[k])
    return k + 1 + f - (behind[k] * (1 - f) + behind[k + 1] * f)


def align(q, x, y, rounds=40):
    """Rigid fit of recorded positions to an outline, starting from north up. Returns the fitted points, the nearest outline index and the distance to it."""
    from scipy.spatial import cKDTree
    n = len(x)
    fine = np.arange(0, n, .2)
    shape = np.c_[np.interp(fine, np.arange(n + 1), np.r_[x, x[0]]), np.interp(fine, np.arange(n + 1), np.r_[y, y[0]])]
    tree, some = cKDTree(shape), q[::5]
    r, t = np.eye(2), (shape.min(0) + shape.max(0)) / 2 - (q.min(0) + q.max(0)) / 2
    for _ in range(rounds):
        near = shape[tree.query(some @ r.T + t)[1]]
        a, b = some - some.mean(0), near - near.mean(0)
        u, _, v = np.linalg.svd(b.T @ a)
        r = u @ np.diag([1, np.sign(np.linalg.det(u @ v))]) @ v
        t = near.mean(0) - r @ some.mean(0)
    away, i = tree.query(q @ r.T + t)
    return fine[i], away


def profile(where, z, n):
    """Median height at each outline point, relative to the lowest one. Gaps are bridged."""
    at = np.round(where).astype(int) % n
    out = np.array([np.median(z[at == i]) if (at == i).any() else np.nan for i in range(n)])
    k, ok = np.arange(n), np.isfinite(out)
    out = np.interp(k, k[ok], out[ok], period=n)
    out = sum(np.roll(out, s) for s in (-2, -1, 0, 1, 2)) / 5  # about 50 m, the feed is rounded to 0.1 m
    return out - out.min()
