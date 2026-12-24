"""Stored CFD results. Nothing is solved on request."""
import json
from functools import lru_cache

import numpy as np
from fastapi import APIRouter, HTTPException

from .cfd import OUT, study
from .limits import remembered

router = APIRouter(prefix="/api/v1/cfd", tags=["engineering"])


@lru_cache(maxsize=1)
def results():
    if not study.RESULTS.exists():
        raise HTTPException(503, "No CFD results are stored. Run: python -m pitwall.cfd.study")
    r = json.loads(study.RESULTS.read_text())
    keep = ("cl", "cd", "converged", "reason", "iterations", "residual_drop_orders", "wall_time_s", "solver")
    r["validation"] = [dict(alpha=c["alpha"], level=c["level"], cells=c["mesh"]["cells"], **{k: c.get(k) for k in keep}) for c in r["cases"] if c["kind"] == "validation"]
    r["wing_cases"] = sorted((dict(id=c["id"], height=c["height"], scale=c["scale"], cells=c["mesh"]["cells"], **{k: c.get(k) for k in keep}) for c in r.pop("cases") if c["kind"] == "ground"), key=lambda c: (c["scale"], c["height"] or 99))
    return r


@lru_cache(maxsize=1)
def names():
    return {c["id"]: OUT / f"{c['id']}.npz" for c in results()["wing_cases"]}


@router.get("")
@remembered(1)
def overview():
    return results()


@router.get("/wing/{case}")
def wing(case: str):
    file = names().get(case)  # the request picks an entry, it never forms a path
    if file is None or not file.exists():
        raise HTTPException(404, "No such case")
    s = np.load(file)
    x, y, cp = study.ordered(s["x"], s["y"], s["cp"])
    out = dict(kind="simulated", id=case, x=x.round(4).tolist(), y=y.round(4).tolist(), cp=cp.round(3).tolist(), field=None)
    if "speed" in s:
        v = s["speed"]
        out["field"] = dict(box=[-.5, 2., 0., 1.], shape=[v.shape[1], v.shape[0]], speed=(v / np.median(v[-1])).round(2).ravel().tolist())
    return out
