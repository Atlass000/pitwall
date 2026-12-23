"""Run every study and write reports/statistics.json. python -m pitwall.stats.report [names]"""
import json
import sys
import time

import numpy as np

from ..config import REPORTS
from . import competing, hmm, kalman, mixed, overtaking, survival

STUDIES = dict(tyre_life=survival, retirements=competing, cautions=hmm, tyre_wear=mixed, overtaking=overtaking, telemetry=kalman)
FILE = REPORTS / "statistics.json"


def plain(v):
    """JSON types only. Infinite and undefined values become null, and floats keep six significant digits."""
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)):
        return [plain(x) for x in v]
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return float(f"{v:.6g}") if np.isfinite(v) else None
    return v


def main(names=()):
    out = json.loads(FILE.read_text()) if FILE.exists() else {}
    for name in names or STUDIES:
        begin = time.time()
        out[name] = plain(STUDIES[name].study())
        FILE.write_text(json.dumps(out, indent=1, allow_nan=False))
        print(f"{name}: {time.time() - begin:.0f} s", flush=True)
    return out


if __name__ == "__main__":
    main(sys.argv[1:])
