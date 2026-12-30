"""Shared fixtures. 'toy' is a synthetic race used only to test logic, never to report accuracy."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def toy():
    rng = np.random.default_rng(4)
    n, cars = 58, 12
    results = pd.DataFrame([dict(season=2024, round=r, race="Toy", date="2024-01-01", circuit="yas_marina", driver_id=f"d{c}", code=f"D{c:02}", driver=f"Driver {c}",
                                 driver_number=c + 1, constructor_id=f"t{c // 2}", constructor=f"Team {c // 2}", grid=c + 1, position=(c + r) % cars + 1, classified=True,
                                 points=0., laps=n, status="Finished") for r in range(1, 5) for c in range(cars)])
    zero = pd.Timestamp("2024-06-01T13:00:00Z")
    rows = []
    for c in range(cars):
        t = zero + pd.Timedelta(seconds=.2 * c)
        for k in range(1, n + 1):
            stop = k == 20 + c
            d = 90 + .05 * c + rng.normal(0, .2) + (5 if k == 1 else 0) + (20 if stop else 0)
            rows.append(dict(session_key=1, driver_number=c + 1, lap_number=k, date_start=t, lap_duration=d, is_pit_out_lap=k == 21 + c))
            t += pd.Timedelta(seconds=d)
    return results, pd.DataFrame(rows)


@pytest.fixture(scope="session")
def archive():
    """The private race data by (season, round), as the models see it. Tests that need it are skipped without it."""
    from pitwall.features import dataset
    return {(d["season"], d["round"]): d for d in dataset()}
