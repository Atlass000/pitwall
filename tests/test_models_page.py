"""The endpoint behind the page part `web/src/phases.tsx`, on its own until the app includes it."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pitwall import phases, routes_models
from pitwall.config import REPORTS


@pytest.fixture
def web():
    app = FastAPI()
    app.include_router(routes_models.router)
    return TestClient(app)


@pytest.mark.parametrize("name", list(routes_models.FILES))
def test_reports_are_served_as_plain_json(web, name):
    r = web.get(f"/api/v1/models/{name}")
    assert r.status_code == 200 and json.dumps(r.json(), allow_nan=False)


def test_other_names_never_reach_a_file(web, monkeypatch, tmp_path):
    assert web.get("/api/v1/models/race_model").status_code == 422 and web.get("/api/v1/models/..%2Fmodels").status_code in (404, 422)
    monkeypatch.setattr(routes_models, "REPORTS", tmp_path)
    assert web.get("/api/v1/models/phases").status_code == 404


def test_every_stage_counts_the_races_that_have_it_and_never_the_flag():
    r = json.loads((REPORTS / "phases_v7.json").read_text())
    want = dict(before=24, lap1=24, lap40=24, lap50=21, lap60=10, lap70=4, left10=24, left1=24)
    assert {k: r["seasons"]["2025"]["scores"][k]["races"] for k in want} == want
    for laps in (44, 51, 78, 150):
        rows = laps - 1  # one forecast per lap, none at the flag
        assert phases.row_of("left1", rows) == rows - 1 and phases.row_of("left10", rows) == laps - 11
        assert phases.row_of("lap70", rows) == (69 if laps > 70 else None) and phases.row_of(f"lap{laps}", rows) is None
