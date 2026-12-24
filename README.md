# Pitwall

[![CI](https://github.com/Atlass000/pitwall/actions/workflows/ci.yml/badge.svg)](https://github.com/Atlass000/pitwall/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Atlass000/pitwall/actions/workflows/codeql.yml/badge.svg)](https://github.com/Atlass000/pitwall/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Atlass000/pitwall/badge)](https://scorecard.dev/viewer/?uri=github.com/Atlass000/pitwall)

Race analysis built on real Formula 1 timing data: lap-by-lap replay, win forecasts, tyre and pit strategy, driver and team pace, championship simulation, telemetry comparison and a hybrid lap simulation. Independent project, not affiliated with Formula 1.

![The race page: running order, win probability by lap and what moved the forecast](docs/images/race.png)

**Main result.** Trained on 2023 and 2024, the recurrent network was scored once on 47 later races. Its win forecasts beat a position-and-gap baseline in both seasons:

| Test season | Baseline log loss | Network | Difference, 95% interval |
|---|---|---|---|
| 2025, 24 races | 0.788 | 0.558 | −0.230 (−0.361 to −0.087) |
| 2026, 23 races, new rules | 1.066 | 0.945 | −0.121 (−0.229 to −0.013) |

The gain is not all due to the network. A linear model with the same inputs did as well in 2026 (0.907), though worse in 2025.

**Before the start.** A second study used [F1DB](https://github.com/f1db/f1db) results since 1950, and a [plan written before scoring](docs/PROTOCOL_V6.md). On 182 races from 2014 to 2022, never used before, the winner forecast scored 1.301 against 1.515 for grid position alone: −0.214 (−0.356 to −0.091). Most of that gain comes from 13 races won from sixth or lower. Against a harder baseline that also knows recent form, the gain is −0.071 (−0.128 to −0.018). An [independent audit](docs/AUDIT_V6.md) rebuilt these scores and lists what it found wrong. The title simulation only tied a one-line points-gap rule, so the simple rule stayed the default.

Several other models lost to simple rules. They are listed in the [validation report](docs/VALIDATION_REPORT.md) and on the Model results page.

## Run it on Windows

> The repository contains the code, trained models and results, but not the lap timing data, because of [its licence](docs/DATA_LICENSES.md). Without it you still get history since 1950, the forecasts before the start, circuit outlines in 3D, the wing study, statistics and research. The race pages need a `local` folder with that data.

1. Install Python 3.12 or 3.13.
2. Double-click `SETUP.cmd` once. It creates a private environment, installs packages (about 1 GB, mostly PyTorch) and runs the tests.
3. Double-click `START.cmd`. Pitwall opens at http://127.0.0.1:8765/

`COLLECT.cmd` downloads the 2023 and 2024 tyre, pit, weather and race control records the archive lacks. Copy the `raw` folder from your earlier `local` folder into `local` first. It asks before downloading.

## Work on it

```
python -m pitwall.etl        raw downloads to Parquet and DuckDB
python -m pitwall.history    results since 1950, add --download the first time
python -m pitwall.forecast test    pre-race winner, retirement and title study, 5 minutes. Needs: pip install -e .[study]
python -m pitwall.tyres      tyre wear by age, two minutes
python -m pitwall.sim.study    race simulator and pit agent, about an hour
python -m pitwall.stats.report    six statistical studies, 5 minutes. Needs the study packages
python -m pitwall.predict    full study: folds, then tests. Overwrites models and reports
python -m pitwall.publish    out-of-sample forecasts for the dashboard
python -m pitwall.strategy   tyre and pit reports
python -m pitwall.season     pre-race and championship reports
python -m pitwall.api        server, API docs at /api/docs
python -m pytest             platform tests
python tests/browser_check.py     needs a running server and: playwright install chromium
python -m unittest           original V4 tests
cd web && npm ci && npm run build
```

Training uses CUDA with mixed precision when PyTorch can see a GPU. The default Windows package is CPU only, and the full study takes about 5 minutes on two CPU cores. For a GPU build, follow the install selector on pytorch.org. The GPU path has not been run.

## Where things are

| Path | Contents |
|---|---|
| `pitwall/` | Data, features, models, strategy, season, physics, API |
| `web/` | React and TypeScript dashboard |
| `docs/` | [Architecture](docs/ARCHITECTURE.md), [validation](docs/VALIDATION_REPORT.md), [model cards](docs/MODEL_CARDS.md), [data dictionary](docs/DATA_DICTIONARY.md), [tyres](docs/TYRES.md), [simulator](docs/SIMULATOR.md), [wing CFD](docs/CFD_GUIDE.md), [statistics](docs/MATHEMATICS.md), [research](docs/RESEARCH_SUMMARY.md), [physics](docs/PHYSICS.md), [energy](docs/ENERGY_SYSTEMS.md), [limits](docs/LIMITATIONS.md) |
| `PROGRESS.md`, `TASKS.json` | What is done and what is not |
| `docs/legacy_v4/` and the root `.py`, `.js` files | The original V4 demo, unchanged. Its races and scores are simulated. Open `Dashboard.html` |

Data licence: see [docs/DATA_LICENSES.md](docs/DATA_LICENSES.md) before publishing anything.
