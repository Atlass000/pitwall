"""Two-dimensional RANS meshes and quality checks.

NACA 0012: an algebraic structured C-grid. Every coarse grid keeps every second line of
the next finer one, which is what a Richardson estimate needs.
Wing over ground: a Gmsh hybrid mesh, quadrilateral layers on the wing and the ground,
triangles elsewhere.
"""
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .profiles import arc_stations, inverted, loop, naca4

LINE, TRI, QUAD = 3, 5, 9  # VTK types used by the SU2 format


@dataclass
class Mesh:
    points: np.ndarray
    tris: np.ndarray
    quads: np.ndarray
    markers: dict[str, np.ndarray]
    info: dict = field(default_factory=dict)
    grid: np.ndarray | None = None  # node number at each (i, j) of a structured grid

    @property
    def cells(self) -> int:
        return len(self.tris) + len(self.quads)


def write_su2(mesh: Mesh, path: Path) -> None:
    with Path(path).open("w") as f:
        f.write(f"NDIME= 2\nNELEM= {mesh.cells}\n")
        k = 0
        for kind, cells in ((TRI, mesh.tris), (QUAD, mesh.quads)):
            for c in cells:
                f.write(f"{kind} {' '.join(map(str, c))} {k}\n")
                k += 1
        f.write(f"NPOIN= {len(mesh.points)}\n")
        for i, (x, y) in enumerate(mesh.points):
            f.write(f"{x:.16e} {y:.16e} {i}\n")
        f.write(f"NMARK= {len(mesh.markers)}\n")
        for name, edges in mesh.markers.items():
            f.write(f"MARKER_TAG= {name}\nMARKER_ELEMS= {len(edges)}\n")
            for a, b in edges:
                f.write(f"{LINE} {a} {b}\n")


def read_su2(path: Path) -> Mesh:
    points, tris, quads, markers = [], [], [], {}
    lines = iter(line.split("%")[0].strip() for line in Path(path).read_text().splitlines())
    for line in lines:
        if line.startswith("NELEM="):
            for _ in range(int(line.split("=")[1])):
                v = [int(k) for k in next(lines).split()]
                if v[0] == TRI:
                    tris.append(v[1:4])
                elif v[0] == QUAD:
                    quads.append(v[1:5])
                else:
                    raise ValueError(f"unsupported element type {v[0]}")
        elif line.startswith("NPOIN="):
            points = [[float(k) for k in next(lines).split()[:2]] for _ in range(int(line.split("=")[1].split()[0]))]
        elif line.startswith("MARKER_TAG="):
            name = line.split("=")[1].strip()
            count = int(next(lines).split("=")[1])
            markers[name] = np.array([[int(k) for k in next(lines).split()[1:3]] for _ in range(count)])
    return Mesh(np.array(points), np.array(tris, int).reshape(-1, 3), np.array(quads, int).reshape(-1, 4), markers)


# ---- quality

def corner_jacobians(p: np.ndarray, cells: np.ndarray) -> np.ndarray:
    """Cross product at each corner divided by the edge lengths: the sine of the corner angle."""
    v = p[cells]
    a, b = np.roll(v, -1, 1) - v, np.roll(v, 1, 1) - v
    cross = a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]
    return cross / (np.linalg.norm(a, axis=2) * np.linalg.norm(b, axis=2))


def quality(mesh: Mesh) -> dict:
    """Validity and shape measures. A usable mesh has min_corner_sine > 0 and a closed boundary."""
    out = {"cells": mesh.cells, "nodes": len(mesh.points), "triangles": len(mesh.tris), "quads": len(mesh.quads)}
    sines, aspects, edges, total = [], [], [], 0.0
    for cells in (mesh.tris, mesh.quads):
        if not len(cells):
            continue
        s = corner_jacobians(mesh.points, cells)
        sines.append(s.min(1))
        v = mesh.points[cells]
        length = np.linalg.norm(np.roll(v, -1, 1) - v, axis=2)
        aspects.append(length.max(1) / length.min(1))
        total += float(0.5 * np.sum(v[..., 0] * np.roll(v[..., 1], -1, 1) - np.roll(v[..., 0], -1, 1) * v[..., 1]))
        edges.append(np.stack([cells, np.roll(cells, -1, 1)], 2).reshape(-1, 2))
    sine = np.concatenate(sines)
    _, count = np.unique(np.sort(np.vstack(edges), 1), axis=0, return_counts=True)
    tagged = sum(len(e) for e in mesh.markers.values())
    out.update(area=total, min_corner_sine=float(sine.min()), p01_corner_sine=float(np.percentile(sine, 1)),
               inverted_cells=int((sine <= 0).sum()), max_aspect=float(np.concatenate(aspects).max()),
               boundary_edges=int((count == 1).sum()), tagged_edges=int(tagged),
               conforming=bool(count.max() <= 2 and (count == 1).sum() == tagged))
    out["ok"] = bool(out["inverted_cells"] == 0 and out["conforming"])
    return out


# ---- structured C-grid

def geometric(first: float, total: float, n: int) -> np.ndarray:
    """n+1 values from 0 to total with a constant growth ratio and a given first step."""
    if first * n >= total:
        return np.linspace(0, total, n + 1)
    lo, hi = 1 + 1e-12, 10.0
    for _ in range(200):
        r = (lo + hi) / 2
        if n * math.log(r) > 600 or first * math.expm1(n * math.log(r)) / (r - 1) > total:
            hi = r
        else:
            lo = r
    s = first * np.expm1(np.arange(n + 1) * math.log(lo)) / (lo - 1)
    return s * (total / s[-1])


LEVELS = {0: 8, 1: 4, 2: 2, 3: 1}  # stride through the finest C-grid


def cgrid(level: int, far: float = 500.0, first: float = 2.0e-6) -> Mesh:
    """C-grid around the TMR NACA 0012. Level 0 to 3: 57x17, 113x33, 225x65, 449x129 points."""
    if level not in LEVELS:
        raise ValueError(f"level must be one of {sorted(LEVELS)}")
    step = LEVELS[level]
    n_air, n_wake, n_out = 128, 96, 128
    upper, _ = naca4("0012", n_air, "tmr", arc_stations(n_air, 5e-4, 2e-3, 0.12, "tmr"))
    d = np.gradient(upper, axis=0)
    normal = np.c_[-d[:, 1], d[:, 0]] / np.linalg.norm(d, axis=1)[:, None]
    normal[0] = (-1, 0)
    wake = 1 + geometric(float(np.linalg.norm(upper[-1] - upper[-2])), far, n_wake)[1:]
    base = np.vstack([upper, np.c_[wake, np.zeros(n_wake)]])
    # Outer boundary: a quarter circle ahead of the trailing edge, then a straight line to the outflow.
    fan = np.pi * (1 - 0.5 * np.linspace(0, 1, n_air + 1))
    outer = np.vstack([far * np.c_[np.cos(fan), np.sin(fan)] + [1, 0],
                       np.c_[1 + np.linspace(0, far, n_wake + 1)[1:], np.full(n_wake, far)]])
    # Close to the wall lines leave along the normal; behind the trailing edge they turn upright gradually.
    tilt = math.atan2(normal[-2, 0], normal[-2, 1]) * np.exp(-(wake - 1) / 0.3)
    near = np.vstack([normal, np.c_[np.sin(tilt), np.cos(tilt)]])
    near[n_air] = near[n_air - 1]
    grid = np.empty((len(base), n_out + 1, 2))
    for i, p in enumerate(base):
        aft = max(p[0] - 1, 0)
        ray = outer[i] - p
        length = float(np.linalg.norm(ray))
        s = geometric(first * (1 + 100 * aft), length, n_out)[:, None]  # relax the wake spacing downstream
        reach = 0.3 + aft
        w = s / (s + reach) * (length + reach) / length
        grid[i] = p + s * ((1 - w) * near[i] + w * ray / length)
    grid = grid[::step, ::step]
    ni, nj, ia = grid.shape[0], grid.shape[1], n_air // step
    # Full C: lower outflow -> trailing edge -> leading edge -> trailing edge -> upper outflow.
    lower = grid[:0:-1] * [1, -1]
    full = np.vstack([lower, grid])
    ident = np.arange(full.shape[0] * nj).reshape(full.shape[0], nj)
    last = full.shape[0] - 1
    for i in range(ni - ia):  # merge both sides of the wake cut and the trailing edge
        ident[last - i, 0] = ident[i, 0]
    used, inverse = np.unique(ident, return_inverse=True)
    ident = inverse.reshape(ident.shape)
    points = full.reshape(-1, 2)[used]
    quads = np.stack([ident[:-1, :-1], ident[1:, :-1], ident[1:, 1:], ident[:-1, 1:]], 2).reshape(-1, 4)
    wall = ident[ni - 1 - ia: ni + ia, 0]
    far_edges = np.vstack([np.c_[ident[:-1, -1], ident[1:, -1]], np.c_[ident[0, :-1], ident[0, 1:]], np.c_[ident[-1, :-1], ident[-1, 1:]]])
    return Mesh(points, np.empty((0, 3), int), quads, {"airfoil": np.c_[wall[:-1], wall[1:]], "farfield": far_edges},
                {"type": "structured C-grid", "level": level, "dims": [full.shape[0], nj], "far_chords": far, "first_height": first * step}, ident)


def prolong(values: np.ndarray, coarse: Mesh, fine: Mesh) -> np.ndarray:
    """Interpolate node values from a C-grid to the next finer one, linear along grid lines."""
    v = values[coarse.grid]
    for axis in (0, 1):
        v = np.moveaxis(v, axis, 0)
        out = np.empty((2 * len(v) - 1, *v.shape[1:]))
        out[::2], out[1::2] = v, (v[1:] + v[:-1]) / 2
        v = np.moveaxis(out, 0, axis)
    if v.shape[:2] != fine.grid.shape:
        raise ValueError("grids are not nested by a factor of two")
    result = np.empty((len(fine.points), values.shape[1]))
    result[fine.grid] = v
    return result


# ---- wing over moving ground

def ground_mesh(height: float | None, angle: float, code: str = "4412", scale: float = 1.0, first: float = 1.0e-5,
                far: float = 60.0) -> Mesh:
    """Hybrid mesh for an inverted section whose lowest point is `height` chords above the ground.

    height=None removes the ground and gives a free-air reference. scale < 1 refines every size.
    """
    import gmsh

    n = int(round(130 / scale))
    upper, lower = naca4(code, n, "sharp", arc_stations(n, 1e-3 * scale, 3e-3 * scale, int(code[2:]) / 100))
    ring = inverted(loop(upper, lower), angle)
    free = height is None
    ring[:, 1] += (0.0 if free else height) - ring[:, 1].min()
    te = 0
    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.NumThreads", 1)
        geo, api = gmsh.model.geo, gmsh.model
        pts = [geo.addPoint(x, y, 0) for x, y in ring]
        # Straight segments keep the prescribed node spacing exactly.
        wing = [geo.addLine(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
        hole = geo.addCurveLoop(wing)
        big = far / 12 * scale
        if free:
            corner = [geo.addPoint(x, y, 0, big) for x, y in ((-far, -far), (far, -far), (far, far), (-far, far))]
            box = [geo.addLine(corner[i], corner[(i + 1) % 4]) for i in range(4)]
            main = geo.addPlaneSurface([geo.addCurveLoop(box), hole])
            surfaces, far_curves, ground = [main], box, []
        else:
            layer = min(0.03, 0.25 * height)
            fine = 0.012 * scale
            xs = [-far, -1.0, 2.0, far]
            low = [geo.addPoint(x, 0, 0) for x in xs]
            mid = [geo.addPoint(x, layer, 0) for x in xs]
            top = [geo.addPoint(far, far, 0, big), geo.addPoint(-far, far, 0, big)]
            ground = [geo.addLine(low[i], low[i + 1]) for i in range(3)]
            roof = [geo.addLine(mid[i], mid[i + 1]) for i in range(3)]
            post = [geo.addLine(low[i], mid[i]) for i in range(4)]
            n_mid = int(round(3.0 / fine))
            n_side = int(round(34 / scale))
            ratio = _ratio(3.0 / n_mid, far - 2, n_side)
            for line in (ground, roof):
                geo.mesh.setTransfiniteCurve(line[0], n_side + 1, "Progression", 1 / _ratio(3.0 / n_mid, far - 1, n_side))
                geo.mesh.setTransfiniteCurve(line[1], n_mid + 1)
                geo.mesh.setTransfiniteCurve(line[2], n_side + 1, "Progression", ratio)
            n_layer = int(round(26 / scale))
            for line in post:
                geo.mesh.setTransfiniteCurve(line, n_layer + 1, "Progression", _ratio(first * scale, layer, n_layer))
            strip = []
            for i in range(3):
                s = geo.addPlaneSurface([geo.addCurveLoop([ground[i], post[i + 1], -roof[i], -post[i]])])
                geo.mesh.setTransfiniteSurface(s)
                geo.mesh.setRecombine(2, s)
                strip.append(s)
            sides = [geo.addLine(mid[3], top[0]), geo.addLine(top[0], top[1]), geo.addLine(top[1], mid[0])]
            main = geo.addPlaneSurface([geo.addCurveLoop([*roof, *sides]), hole])
            surfaces, far_curves = [*strip, main], [*sides, post[0], post[3]]
        for line in wing:
            geo.mesh.setTransfiniteCurve(line, 2)
        geo.synchronize()
        f = api.mesh.field
        bl = f.add("BoundaryLayer")
        f.setNumbers(bl, "CurvesList", wing)
        f.setNumber(bl, "Size", first * scale)
        f.setNumber(bl, "Ratio", 1 + 0.2 * scale)
        f.setNumber(bl, "Thickness", 0.022 if free else min(0.022, 0.25 * height))
        f.setNumber(bl, "Quads", 1)
        f.setNumbers(bl, "FanPointsList", [pts[te]])
        f.setNumbers(bl, "FanPointsSizesList", [int(round(11 / scale))])
        f.setAsBoundaryLayer(bl)
        near = f.add("Distance")
        f.setNumbers(near, "CurvesList", wing)
        size = f.add("MathEval")
        f.setString(size, "F", f"{0.010 * scale} + 0.13*{scale}*Max(F{near}-0.02, 0)")
        wake = f.add("Box")  # finer triangles where the wake goes
        for k, v in {"VIn": 0.022 * scale, "VOut": big, "XMin": 0.0, "XMax": 2.5, "YMin": ring[:, 1].min() - 0.05,
                     "YMax": ring[:, 1].max() + 0.35, "Thickness": 12.0}.items():
            f.setNumber(wake, k, v)
        both = f.add("Min")
        f.setNumbers(both, "FieldsList", [size, wake])
        f.setAsBackgroundMesh(both)
        for name in ("MeshSizeExtendFromBoundary", "MeshSizeFromPoints", "MeshSizeFromCurvature"):
            gmsh.option.setNumber(f"Mesh.{name}", 0)
        gmsh.option.setNumber("Mesh.Algorithm", 6)
        gmsh.option.setNumber("Mesh.RandomSeed", 1)
        api.mesh.generate(2)
        api.mesh.optimize("Laplace2D", niter=3)
        mesh = _collect(gmsh, surfaces, {"airfoil": wing, "ground": ground, "farfield": far_curves})
        kinds = gmsh.model.mesh.getElements(2)
        sicn = np.concatenate([gmsh.model.mesh.getElementQualities(t.tolist(), "minSICN") for t in kinds[1]])
        mesh.info["gmsh_min_sicn"] = float(sicn.min())
    finally:
        gmsh.finalize()
    mesh.info.update(type="Gmsh hybrid", section=f"NACA {code} inverted", height_c=height, angle_deg=angle, scale=scale,
                     first_height=first * scale, far_chords=far)
    return mesh


def _ratio(first: float, total: float, n: int) -> float:
    s = geometric(first, total, n)
    return float((s[2] - s[1]) / (s[1] - s[0]))


def _collect(gmsh, surfaces, curves) -> Mesh:
    tags, xyz, _ = gmsh.model.mesh.getNodes()
    index = np.zeros(int(tags.max()) + 1, int) - 1
    index[tags.astype(int)] = np.arange(len(tags))
    p = xyz.reshape(-1, 3)[:, :2]
    cells = {3: [], 4: []}
    for s in surfaces:
        for kind, _, nodes in zip(*gmsh.model.mesh.getElements(2, s)):
            k = {2: 3, 3: 4}[int(kind)]
            cells[k].append(index[nodes.astype(int)].reshape(-1, k))
    tris, quads = (np.vstack(cells[k]) if cells[k] else np.empty((0, k), int) for k in (3, 4))
    markers = {}
    for name, ids in curves.items():
        edges = [index[nodes.astype(int)].reshape(-1, 2) for c in ids for nodes in gmsh.model.mesh.getElements(1, c)[2]]
        if edges:
            markers[name] = np.vstack(edges)
    used = np.unique(np.concatenate([tris.ravel(), quads.ravel()]))
    remap = np.zeros(len(p), int) - 1
    remap[used] = np.arange(len(used))
    p = p[used]
    tris, quads = remap[tris], remap[quads]
    for c in (tris, quads):  # counter-clockwise everywhere
        if len(c):
            v = p[c]
            flip = np.sum(v[..., 0] * np.roll(v[..., 1], -1, 1) - np.roll(v[..., 0], -1, 1) * v[..., 1], 1) < 0
            c[flip] = c[flip][:, ::-1]
    return Mesh(p, tris, quads, {k: remap[v] for k, v in markers.items()})
