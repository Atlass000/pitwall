"""Run the CFD study: validation against NASA, then a wing over a moving ground. python -m pitwall.cfd.study [workers]

Finished cases are kept in engineering/cfd/results.json, so the study can stop and resume. The plan and the convergence
rule were fixed before the runs. A case that misses the rule stays in the file and is marked.
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from . import OUT, mesh, solver

# NASA Turbulence Modeling Resource, SA model, Mach 0.15, 897 x 257 grids: lowest and highest of seven codes (CFL3D, FUN3D,
# NTS, JOE, SUMB, TURNS, GGNS). https://tmbwg.github.io/turbmodels/naca0012_val_sa.html, read 23 December 2026.
NASA = {0: dict(cl=(0., 0.), cd=(.00812, .00830)), 10: dict(cl=(1.0891, 1.1000), cd=(.01225, .01245)), 15: dict(cl=(1.5446, 1.5642), cd=(.02073, .02159))}
HEIGHTS = (.06, .08, .1, .15, .2, .3, .5, 1., None)
ANGLE, RE_WING = 4., 1e6
SCALES = (1.4, 1.)
WORK = Path(os.getenv("PITWALL_CFD_WORK", OUT / "work"))
RESULTS = OUT / "results.json"


def cases():
    out = [dict(id=f"naca0012_a{a}_l{level}", kind="validation", alpha=a, level=level, needs=f"naca0012_a{a}_l{level - 1}" if level > 1 else None) for level in (1, 2, 3) for a in NASA]
    out += [dict(id=f"wing_h{'free' if h is None else h}_s{s}", kind="ground", height=h, scale=s, needs=None) for s in SCALES for h in HEIGHTS]
    return out


def surface(folder):
    t = solver.read_table(folder / "surface_flow.csv")
    return dict(x=t["x"], y=t["y"], cp=t["Pressure_Coefficient"])


def ordered(x, y, *values):
    """Surface nodes as one closed loop, nearest neighbour first. SU2 writes them in solver order."""
    left, path = set(range(1, len(x))), [0]
    p = np.column_stack([x, y]).astype(float)
    while left:
        rest = np.fromiter(left, int)
        path.append(int(rest[np.argmin(((p[rest] - p[path[-1]]) ** 2).sum(1))]))
        left.remove(path[-1])
    return tuple(np.asarray(v)[path] for v in (x, y, *values))


def field(folder, points, box=(-.5, 2., 0., 1.), shape=(200, 80)):
    """Speed over free-stream speed on a regular grid, for a picture. Points inside the wing are removed by the reader."""
    from scipy.interpolate import LinearNDInterpolator
    t = solver.read_table(folder / "restart_flow.csv")
    v = np.hypot(t["Momentum_x"], t["Momentum_y"]) / t["Density"]
    x, y = np.meshgrid(np.linspace(box[0], box[1], shape[0]), np.linspace(box[2], box[3], shape[1]))
    near = (points[:, 0] > box[0] - .5) & (points[:, 0] < box[1] + .5) & (points[:, 1] < box[3] + .5) & (points[:, 1] > box[2] - .5)
    return np.nan_to_num(LinearNDInterpolator(points[near], v[near])(x, y))


def solve(case):
    folder = WORK / case["id"]
    folder.mkdir(parents=True, exist_ok=True)
    if case["kind"] == "validation":
        m = mesh.cgrid(case["level"])
        if case["needs"]:
            t = solver.read_table(WORK / case["needs"] / "restart_flow.csv")
            state = np.column_stack([t[k] for k in solver.STATE])
            solver.write_restart(folder / "restart_flow.csv", m.points, mesh.prolong(state, mesh.cgrid(case["level"] - 1), m))
        text = solver.config(reynolds=6e6, alpha=case["alpha"], iterations=4000, restart=bool(case["needs"]))
    else:
        m = mesh.ground_mesh(case["height"], ANGLE, scale=case["scale"])
        text = solver.config(reynolds=RE_WING, moving_ground=case["height"] is not None, iterations=5000)
    mesh.write_su2(m, folder / "mesh.su2")
    out = dict(case, mesh=mesh.quality(m) | {k: v for k, v in m.info.items() if k != "type"}, **solver.run(folder, text, timeout=3600))
    if case["kind"] == "ground" and (folder / "surface_flow.csv").exists():
        s = surface(folder)
        np.savez_compressed(OUT / f"{case['id']}.npz", **{k: v.astype("f4") for k, v in s.items()}, **({"speed": field(folder, m.points).astype("f4")} if case["scale"] == 1 and case["height"] in (.1, .2, 1.) else {}))
    return out


def main(workers=2):
    solver.require_su2()
    OUT.mkdir(parents=True, exist_ok=True)
    done = {r["id"]: r for r in json.loads(RESULTS.read_text())["cases"]} if RESULTS.exists() else {}
    todo = [c for c in cases() if c["id"] not in done]
    running = {}
    with ProcessPoolExecutor(workers) as pool:
        while todo or running:
            for c in [c for c in todo if not c["needs"] or c["needs"] in done]:
                todo.remove(c)
                running[pool.submit(solve, c)] = c
            job = next(as_completed(running))
            c = running.pop(job)
            done[c["id"]] = job.result()
            r = done[c["id"]]
            print(c["id"], {k: r.get(k) for k in ("cl", "cd", "iterations", "converged", "reason", "wall_time_s")}, flush=True)
            RESULTS.write_text(json.dumps(dict(label="simulated (2D CFD)", nasa=NASA, wing=dict(section="NACA 4412 inverted", angle_deg=ANGLE, reynolds=RE_WING, mach=solver.MACH), cases=list(done.values())), indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2)
