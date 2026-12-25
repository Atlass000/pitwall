"""Closed track centrelines with curvature: from OpenF1 positions, or synthetic. SI units.

Rebuild the stored Albert Park geometry with
    python -m pitwall.engineering.track <folder with OpenF1 session 9693>
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..config import InputError

TRACKS = Path(__file__).parent / "tracks"
MAX_POINTS = 600


@dataclass(frozen=True)
class Track:
    """Closed line sampled at n equal steps; the last point does not repeat the first."""
    name: str
    s: np.ndarray          # distance, m
    x: np.ndarray
    y: np.ndarray
    z: np.ndarray
    kappa: np.ndarray      # signed curvature, 1/m (left turn positive)
    length: float          # m
    provenance: dict = field(default_factory=dict)

    @property
    def ds(self) -> float:
        return self.length / len(self.s)


def _periodic_smooth(values, step, sigma_m, derivative=0):
    """Gaussian smoothing (and exact derivative) of a periodic, evenly sampled signal, by FFT."""
    n = len(values)
    w = 2 * np.pi * np.fft.rfftfreq(n, step)
    f = np.fft.rfft(values) * np.exp(-0.5 * (w * sigma_m) ** 2) * (1j * w) ** derivative
    return np.fft.irfft(f, n)


def from_line(name, x, y, z=None, n=MAX_POINTS, sigma_m=0.0, provenance=None) -> Track:
    """Fit a periodic cubic spline through ordered points and return n evenly spaced samples.

    sigma_m is the Gaussian smoothing length applied before curvature is taken.
    """
    from scipy.interpolate import CubicSpline
    x, y = np.asarray(x, float), np.asarray(y, float)
    z = np.zeros_like(x) if z is None else np.asarray(z, float)
    pts = np.column_stack([x, y, z])
    for _ in range(3):  # re-parameterise by arc length until even
        closed = np.vstack([pts, pts[:1]])
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(closed[:, :2], axis=0).T))])
        dense = max(4 * n, 4000)
        grid = np.arange(dense) * s[-1] / dense
        pts = CubicSpline(s, closed, bc_type="periodic")(grid)
    step = s[-1] / dense
    # Closed smooth curve: derivatives are spectral, so curvature is not differenced noise.
    sm = [_periodic_smooth(c, step, sigma_m) for c in pts.T]
    d1 = [_periodic_smooth(c, step, sigma_m, 1) for c in pts.T[:2]]
    d2 = [_periodic_smooth(c, step, sigma_m, 2) for c in pts.T[:2]]
    speed = np.hypot(*d1)
    k = (d1[0] * d2[1] - d1[1] * d2[0]) / speed ** 3
    arc = np.concatenate([[0], np.cumsum(speed * step)])
    length = float(arc[-1])
    out = np.arange(n) * length / n
    pick = lambda a: np.interp(out, arc, np.append(a, a[0]))
    return Track(name, out, pick(sm[0]), pick(sm[1]), pick(sm[2]), pick(k), length, provenance or {})


def _least_in_box(a, b, low, high):
    """x that minimises |a x + b|^2 with low < x < high, a sparse. Newton steps with a logarithmic barrier."""
    from scipy.sparse import diags
    from scipy.sparse.linalg import spsolve
    h, g = (a.T @ a).tocsc(), a.T @ b
    x, scale = np.clip(0.0, low + 0.01 * (high - low), high - 0.01 * (high - low)), float(abs(g).max()) or 1.0
    for t in 10.0 ** np.arange(-1, 7):                     # each round leans less on the barrier
        for _ in range(12):
            up, down = 1 / (high - x), 1 / (x - low)
            move = -spsolve((h * (t / scale) + diags(up ** 2 + down ** 2)).tocsc(), (h @ x + g) * (t / scale) + up - down)
            room = np.where(move > 0, high - x, low - x)
            reach = np.min(np.where(move != 0, room / np.where(move != 0, move, 1), np.inf))
            x = x + min(1.0, 0.95 * reach) * move
            if abs(move).max() < 1e-6:
                break
    return x


def racing_line(line: Track, half_width: float, rounds=4) -> Track:
    """Line of least squared curvature inside +-half_width metres of `line`. An estimate: real drivers brake and vary.

    Moving a point n metres to the left changes curvature by about n'' + k^2 n, so each round is a bounded
    linear least-squares problem on the line found before.
    """
    from scipy.sparse import diags
    if half_width <= 0:
        return line
    n = len(line.s)
    moved, now = np.zeros(n), line
    for _ in range(rounds):
        h = now.ds
        d2 = diags([1 / h ** 2, 1 / h ** 2, -2 / h ** 2, 1 / h ** 2, 1 / h ** 2], [-(n - 1), -1, 0, 1, n - 1], (n, n))
        a = (d2 + diags(now.kappa ** 2)).tocsr()
        step = _least_in_box(a, now.kappa, -half_width - moved - 1e-3, half_width - moved + 1e-3)
        moved = moved + step
        tx, ty = (np.roll(c, -1) - np.roll(c, 1) for c in (now.x, now.y))
        size = np.hypot(tx, ty)
        now = from_line(line.name, now.x - step * ty / size, now.y + step * tx / size, now.z, n, 0.0)
    return Track(line.name, now.s, now.x, now.y, now.z, now.kappa, now.length,
                 dict(line.provenance, line=f"least squared curvature within {half_width:g} m of the outline (estimated)",
                      furthest_m=round(float(np.abs(moved).max()), 2), min_radius_m=round(float(1 / np.abs(now.kappa).max()), 1)))


def outlines() -> dict:
    from ..circuit import outlines as stored
    return stored()["circuits"]


@lru_cache(maxsize=32)
def outline(name: str, n=MAX_POINTS, sigma_m=8.0, half_width=3.0) -> Track:
    """A public circuit outline as a flat line, with an estimated racing line. No measured line or height is used."""
    shapes = outlines()
    if name not in shapes:
        raise InputError(f"unknown circuit {name!r}")
    o = shapes[name]
    # The line is found once on a fixed grid, so that a finer simulation step sees the same road.
    base = from_line(name, o["x"], o["y"], n=MAX_POINTS, sigma_m=sigma_m, provenance=dict(
        source="f1-circuits outline (MIT), see pitwall/circuits.json", kind="estimated", smoothing_sigma_m=sigma_m,
        official_length_m=o["official_m"][-1][1], outline_length_m=o["length_m"]))
    best = racing_line(base, half_width)
    return best if n == MAX_POINTS else from_line(name, best.x, best.y, n=n, provenance=best.provenance)


def circle(radius=100.0, n=360) -> Track:
    a = np.arange(n) * 2 * np.pi / n
    return Track("circle", a * radius, radius * np.cos(a), radius * np.sin(a), 0 * a,
                 np.full(n, 1 / radius), 2 * np.pi * radius, {"source": "synthetic"})


def oval(straight=1000.0, radius=60.0, n=500) -> Track:
    """Two straights joined by two half circles; curvature is exact (a step function)."""
    length = 2 * straight + 2 * np.pi * radius
    s = np.arange(n) * length / n
    half = length / 2
    u, flip = s % half, np.where(s < half, 1.0, -1.0)
    on = u < straight
    a = np.where(on, 0, (u - straight) / radius)
    x = np.where(on, u - straight / 2, straight / 2 + radius * np.sin(a))
    y = np.where(on, -radius, -radius * np.cos(a))
    return Track("oval", s, flip * x, flip * y, 0 * s, np.where(on, 0, 1 / radius), length,
                 {"source": "synthetic"})


def synthetic(seed=0, length=5000.0, n=500) -> Track:
    """Random smooth closed circuit (Fourier radius), scaled to `length`. For tests only."""
    rng = np.random.default_rng(seed)
    a = np.arange(4000) * 2 * np.pi / 4000
    r = 1 + sum(rng.uniform(-.28, .28) / np.sqrt(k) * np.cos(k * a + rng.uniform(0, 2 * np.pi))
                for k in range(2, 8))
    x, y = r * np.cos(a), r * np.sin(a)
    scale = length / np.hypot(np.diff(x, append=x[0]), np.diff(y, append=y[0])).sum()
    return from_line(f"synthetic-{seed}", x * scale, y * scale, n=n, provenance={"source": "synthetic"})


# --------------------------------------------------------------------------- real data

def _time(text):
    return datetime.fromisoformat(text).timestamp()


def from_openf1(folder, name="albert_park", official_length_m=5278.0, step_m=4.0, sigma_m=8.0,
                n=MAX_POINTS) -> Track:
    """Merge every complete lap in the folder's location_* files into one closed line.

    OpenF1 x, y, z are in 1/10 m. Laps are aligned by distance to the first lap, put in bins of
    step_m along it, and each bin takes the median offset; laps more than 5 m away are dropped.
    """
    from scipy.spatial import cKDTree
    folder = Path(folder)
    laps = json.loads((folder / "laps.json").read_text())
    runs, speed_len = [], []
    for file in sorted(folder.glob("location_*.json")):
        driver = int(file.name.split("_")[1])
        rows = json.loads(file.read_text())
        t = np.array([_time(r["date"]) for r in rows])
        p = np.array([[r["x"], r["y"], r["z"]] for r in rows]) / 10
        car = file.with_name(file.name.replace("location_", "car_data_"))
        if car.exists():
            c = json.loads(car.read_text())
            tc, vc = np.array([_time(r["date"]) for r in c]), np.array([r["speed"] for r in c]) / 3.6
        for lap in laps:
            if lap["driver_number"] != driver or not lap["lap_duration"] or not lap["date_start"]:
                continue
            a = _time(lap["date_start"])
            b = a + lap["lap_duration"]
            if a < t[0] or b > t[-1]:
                continue
            runs.append((driver, lap["lap_number"], lap["lap_duration"], p[(t >= a) & (t <= b)]))
            if car.exists() and a >= tc[0] and b <= tc[-1]:
                g = np.linspace(a, b, 4000)
                speed_len.append(np.trapezoid(np.interp(g, tc, vc), g))
    if not runs:
        raise ValueError(f"no complete lap in {folder}")
    # Seed: the lap whose raw length is the median one, densified.
    raw = [np.hypot(*np.diff(np.vstack([r[3], r[3][:1]])[:, :2], axis=0).T).sum() for r in runs]
    seed = from_line("seed", *runs[int(np.argsort(raw)[len(raw) // 2])][3].T, n=4000, sigma_m=5)
    tree = cKDTree(np.column_stack([seed.x, seed.y]))
    tangent = np.gradient(np.column_stack([seed.x, seed.y]), axis=0)
    normal = tangent[:, ::-1] * [-1, 1] / np.hypot(*tangent.T)[:, None]
    line = np.column_stack([seed.x, seed.y, seed.z])
    kept, scatter = [], []
    for run in runs:
        d, i = tree.query(run[3][:, :2])
        if d.max() < 5:
            kept.append((run, i))
    q = np.vstack([r[3] for r, _ in kept])
    i = np.concatenate([i for _, i in kept])
    bins = int(round(seed.length / step_m))
    which = (i * bins) // len(line)
    centre = []
    for b in range(bins):
        m = which == b
        if m.any():
            offset = q[m] - line[i[m]]
            j = i[m].mean()
            base = np.array([np.interp(j, np.arange(len(line)), c) for c in line.T])
            centre.append(base + np.median(offset, axis=0))
            side = (offset[:, :2] * normal[i[m]]).sum(1)
            scatter.append(np.median(np.abs(side - np.median(side))))
    c = np.array(centre)
    track = from_line(name, *c.T, n=n, sigma_m=sigma_m)
    provenance = {
        "source": f"OpenF1 location + laps, session {laps[0]['session_key']} (2025 Australian GP race), "
                  "5 min from 2025-03-16T04:40:00Z",
        "conditions": "Green flag (track clear 04:35Z, DRS enabled 04:42Z) but drying track on intermediate "
                      "tyres after rain; laps 91.3-96 s, so speeds are not dry pace. Geometry only.",
        "laps_merged": len(kept), "laps_found": len(runs),
        "drivers": sorted({r[0] for r, _ in kept}), "points_merged": int(len(q)),
        "median_lateral_scatter_m": round(float(np.median(scatter)), 3),
        "line_note": "The cars' laps overlap almost exactly (see scatter), so the feed looks snapped to a reference "
                     "line. It is not a set of individual racing lines and holds no track width.",
        "smoothing_sigma_m": sigma_m,
        "official_length_m": official_length_m,
        "length_m": round(track.length, 2),
        "length_error_pct": round(100 * (track.length / official_length_m - 1), 3),
        "speed_integral_length_m": round(float(np.mean(speed_len)), 1) if speed_len else None,
        "rescaled_to_official": False,
        "min_radius_m": round(float(1 / np.abs(track.kappa).max()), 1),
    }
    return Track(name, track.s, track.x, track.y, track.z, track.kappa, track.length, provenance)


def save(track: Track, path=None) -> Path:
    path = Path(path or TRACKS / f"{track.name}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    body = dict(name=track.name, length_m=track.length, provenance=track.provenance,
                x=track.x.round(2).tolist(), y=track.y.round(2).tolist(), z=track.z.round(2).tolist(),
                kappa=track.kappa.round(6).tolist())
    path.write_text(json.dumps(body, separators=(",", ":")))
    return path


def available() -> list[str]:
    return sorted(p.stem for p in TRACKS.glob("*.json"))


@lru_cache(maxsize=32)
def load(name: str) -> Track:
    if name not in available():
        raise InputError(f"unknown track {name!r}; available: {available()}")
    j = json.loads((TRACKS / f"{name}.json").read_text())
    n = len(j["x"])
    return Track(j["name"], np.arange(n) * j["length_m"] / n, *(np.array(j[k]) for k in "xyz"),
                 np.array(j["kappa"]), j["length_m"], j["provenance"])


if __name__ == "__main__":
    built = from_openf1(sys.argv[1])
    print(save(built), json.dumps(built.provenance, indent=1))
