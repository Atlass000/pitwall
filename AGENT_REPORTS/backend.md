# Platform agent: backend, operations, security, Windows

Branch `v7-backend`, with `v7` merged in. Not graded by me: an independent audit is still to come.

## Results

| Subject | Result |
|---|---|
| Same behaviour | 1,196 answers on real data equal the V6 code, value by value |
| Speed, single requests | Race page warm 492 to 3 ms, cold 1.7 to 0.6 s. Strategy 314 to 45 ms |
| Memory after all pages | 970 to 473 MB. PyTorch is no longer loaded by the server |
| Load test, 10,000 requests | **107 of 118 limits held, 11 missed.** No request failed |
| Tests | 562 passed, 2 skipped on the merged branch, 128 of the tests are mine. The 36 V4 tests pass too |
| Package versions | The lowest and the newest allowed set pass my server tests |

## Missed limits

Simulator P95 19.0 s and lap model P95 18.3 s against 5 s, with P50 and P99 missed as well. `explain` P50 0.33 and P95 1.15 s against 0.25 and 1. Lap file P50 0.27 and P95 0.65 s against 0.1 and 0.5. Laps P50 0.16 s against 0.1. Six readers without a pause, two cores shared with other agents. One simulation alone takes 1 to 2 s. The limits were not moved. Details: `docs/PERFORMANCE_REPORT.md`.

## Defects found and fixed

- The server kept two copies of the API module, each with its own caches.
- A deeply nested request body, a damaged database, an archive without training seasons and `/coverage` on a synthetic archive gave internal errors.
- Two SQL names failed on older DuckDB versions that `pyproject.toml` allows.
- My own: a time budget that was too tight (load test), a registry repair that missed the good copy (test), tyre fields in the stream that would have shown a set too early (found by the frontend agent in its own data).

## Open

- **The command files have not run on Windows, and CI has not run.** The Docker image was not built. SETUP for NVIDIA cards was not tried.
- LightGBM has an advisory without a fix (CVE-2026-92786). Model files stay pickles, now with a restricted reader.
- No page shows `/api/v1/registry` or `/api/v1/drift` yet, and no page uses the WebSocket.

## For the merge

- `routes_replay.py` (frontend): take `Season` and `Round` from `pitwall.checks` and `shared` from `pitwall.limits`.
- New model classes need a line in `SAFE` in `pitwall/config.py`. Saving names the missing one.
- Install again (`pip install -e .[dev]`): `websockets` is new. Without it everything but the WebSocket works.
- After an update of `local/store`: `python -m pitwall.history --features` makes the first title page fast.

**Changes outside my files:** `routes_circuit.py`, `routes_history.py`, `routes_sim.py`, `routes_cfd.py`, `routes_data.py` (types, caches, lanes), `season.py` (two clear answers for incomplete archives), `history.py` and `forecast.py` (stored features), `telemetry/plan.py` (one type), `config.py` (model files), `scripts/make_synthetic.py` (tables the data routes read), `scripts/audit_v6.py` (guarded reader), `tests/test_history.py` (one test), `pyproject.toml`.

Repeat: `python -m pytest`, `python scripts/load_test.py`, `python -m pitwall.drift`, `python -m pitwall.registry verify`.
