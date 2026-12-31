# Pitwall

[![CI](https://github.com/Atlass000/pitwall/actions/workflows/ci.yml/badge.svg)](https://github.com/Atlass000/pitwall/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Atlass000/pitwall/actions/workflows/codeql.yml/badge.svg)](https://github.com/Atlass000/pitwall/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Atlass000/pitwall/badge)](https://scorecard.dev/viewer/?uri=github.com/Atlass000/pitwall)

Race analysis built on real Formula 1 timing data: lap-by-lap replay, win forecasts, tyre and pit strategy, driver and team pace, championship simulation, telemetry comparison and a hybrid lap simulation. Independent project, not affiliated with Formula 1.

![The race page: running order, win probability by lap and what moved the forecast](docs/images/race.png)

**Main result.** Trained on 2023 and 2024, the recurrent network was scored on 47 later races, first in version 5. Later versions have looked at the same seasons again. Its win forecasts beat a position-and-gap baseline in both seasons:

| Test season | Baseline log loss | Network | Difference, 95% interval |
|---|---|---|---|
| 2025, 24 races | 0.788 | 0.558 | −0.230 (−0.361 to −0.087) |
| 2026, 23 races, new rules | 1.066 | 0.945 | −0.121 (−0.229 to −0.013) |

The gain is not all due to the network. A linear model with the same inputs did as well in 2026 (0.907), though worse in 2025. **On the last forecast before the flag the network is worse than position and gap**, by 0.110 in 2025 and 0.231 in 2026.

**New in version 7.** Every race now runs to its real last lap: Monaco to 78, invented races to 150. The result stays hidden until the flag. The rest of the work was mostly testing ideas honestly:

| Question | Answer |
|---|---|
| Does one of 14 other model types beat the network? | No. The network stays. It is too careful near the flag: one lap from the end it loses to position and gap ([comparison](docs/MODEL_COMPARISON_REPORT.md)) |
| Can a stop be forecast? | A little better than a tyre-age table: 0.314 against 0.331 on the 2023 and 2024 folds. In 2025 and 2026 the gain is smaller and the interval at five laps includes zero ([strategy](docs/STRATEGY_V7.md)) |
| Does the pit advice beat the teams? | In a calculation, by 5.1 s in 2026 (10.2 s better to 0.1 s worse). It is not shown to beat one stop at half distance |
| Is there a driver fingerprint? | Team-mates can be told apart in 67% of unseen races. That the pattern moves with a driver to another car is not shown, and most of it is the car ([study](docs/DRIVER_FINGERPRINT.md)) |
| Is the race simulator better than looking at the grid? | Not measurably in 2025 or 2026 ([simulator](docs/SIMULATOR.md)) |
| Does a learning agent plan stops better? | No. Of six methods the best, PPO, finishes 0.46 places behind exact planning in the simulator (0.39 to 0.54) ([study](docs/REINFORCEMENT_LEARNING.md)) |
| Who wins the title? | On 1958 to 2003 the season simulation beat the points-gap rule clearly. It is a candidate, not yet the default ([study](docs/CHAMPIONSHIP.md)) |

2025 and 2026 are used test seasons, so everything new on them is development work. The next clean test is 2027. What was checked, by whom and with which grade is in the [acceptance matrix](ACCEPTANCE_MATRIX.md) and the [audit](docs/AUDIT_V7.md).

**New in version 7.2: the next race and the race day.** The page *Next race* forecasts a race that has not happened, from form, practice, qualifying, the grid and dated news. On 182 races from 2014 to 2022 it beat a simple rule at every stage: the championship order before the weekend by 0.205 in log loss (0.09 to 0.33), the qualifying order after qualifying by 0.200. These seasons were used before, so 2027 has to confirm it. In the first three rounds of a season it was not better, and the effect of news has never been scored ([plan and results](docs/PROTOCOL_V72.md), [news](docs/NEWS.md)). The page *Live* follows a race lap by lap. It has run on recordings only, never on a real live feed ([live](docs/LIVE.md)).

**Before the start.** A second study used [F1DB](https://github.com/f1db/f1db) results since 1950, and a [plan written before scoring](docs/PROTOCOL_V6.md). On 182 races from 2014 to 2022, never used before, the winner forecast scored 1.301 against 1.515 for grid position alone: −0.214 (−0.356 to −0.091). Most of that gain comes from 13 races won from sixth or lower. Against a harder baseline that also knows recent form, the gain is −0.071 (−0.128 to −0.018). An [independent audit](docs/AUDIT_V6.md) rebuilt these scores and lists what it found wrong. On those seasons the title simulation only tied a one-line points-gap rule by Brier score, so the simple rule stayed the default. A later study on 46 unused seasons favours the simulation, see the table above.

Several other models lost to simple rules. They are listed in the [validation report](docs/VALIDATION_REPORT.md) and on the Model results page.

## Run it on Windows

> The repository contains the code, trained models and results, but not the lap timing data, because of [its licence](docs/DATA_LICENSES.md). Without it you still get history since 1950, the forecasts before the start, circuit outlines in 3D, the wing study, statistics and research. The race pages need a `local` folder with that data.

1. Install Python 3.12 or 3.13.
2. Double-click `SETUP.cmd` once. It creates a private environment, installs packages (about 1 GB, mostly PyTorch) and runs the tests.
3. Double-click `START.cmd`. Pitwall opens at http://127.0.0.1:8765/

Copy your earlier `local` folder into the project first if you have one. `UPDATE_DATA.cmd` and `DOWNLOAD_TELEMETRY.cmd` show what is missing and how large it is, then ask before they download. Every file and what to do when something fails: [installation guide](docs/INSTALLATION_GUIDE.md), in Turkish and English.

## Work on it

```
python -m pitwall.etl        raw downloads to Parquet and DuckDB
python -m pitwall.history    results since 1950, add --download the first time, --newest for a newer release
python -m pitwall.weekend    what is publicly known about the next race
python -m pitwall.nextrace study    forecasts before a race at four stages
python -m pitwall.forecast test    pre-race winner, retirement and title study, 5 minutes. Needs: pip install -e .[study]
python -m pitwall.tyres      tyre wear by age, two minutes
python -m pitwall.sim.study    race simulator and pit agent of version 6, about an hour
python -m pitwall.sim.full_study    whole-race simulator, 15 minutes
python -m pitwall.fingerprint_study    driver fingerprint, 23 minutes
python -m pitwall.title_study    title forecasts since 1958, 5 minutes
python -m pitwall.engineering.study    78-lap engineering runs, 5 minutes
python -m pitwall.train        your own network, on an NVIDIA card if PyTorch can reach one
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

Training uses CUDA with mixed precision when PyTorch can see a GPU. The default Windows package is CPU only, and the full study takes about 5 minutes on two CPU cores. `SETUP.cmd gpu` installs the NVIDIA build. It ran on an RTX 4060 Laptop on 31 December 2026: [measurements](docs/GPU_BENCHMARK_REPORT.md).

## Where things are

| Path | Contents |
|---|---|
| `pitwall/` | Data, features, models, strategy, season, physics, API |
| `web/` | React and TypeScript dashboard |
| `docs/` | [Architecture](docs/ARCHITECTURE.md), [validation](docs/VALIDATION_REPORT.md), [model cards](docs/MODEL_CARDS.md), [data dictionary](docs/DATA_DICTIONARY.md), [tyres](docs/TYRES.md), [simulator](docs/SIMULATOR.md), [wing CFD](docs/CFD_GUIDE.md), [statistics](docs/MATHEMATICS.md), [research](docs/RESEARCH_SUMMARY.md), [physics](docs/PHYSICS.md), [energy](docs/ENERGY_SYSTEMS.md), [coverage of the data](docs/TELEMETRY_COVERAGE_REPORT.md), [operations](docs/OPERATIONS.md), [security](docs/SECURITY_REPORT.md), [limits](docs/LIMITATIONS.md) |
| `PROGRESS.md`, `TASKS.json` | What is done and what is not |
| `docs/legacy_v4/` and the root `.py`, `.js` files | The original V4 demo, unchanged. Its races and scores are simulated. Open `Dashboard.html` |

**Licence:** the code is under the [MIT licence](LICENSE). Race data, and the trained models and reports made from it, keep the terms of their sources, mostly non-commercial: see [docs/DATA_LICENSES.md](docs/DATA_LICENSES.md) before you use or publish them.
