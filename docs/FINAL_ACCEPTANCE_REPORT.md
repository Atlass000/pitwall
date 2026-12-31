# Final acceptance report, version 7.0.0

26 December 2026. Grades come from an independent auditor who wrote none of the code: [ACCEPTANCE_MATRIX.md](../ACCEPTANCE_MATRIX.md), [AUDIT_V7.md](AUDIT_V7.md).

**29 gates: 20 green, 8 yellow, 0 red, 1 blocked.** The auditor found nothing that blocks a release. The status is *release candidate, not published*: the owner decides about publishing.

## What works and was seen to work

- All four Monaco races run from the grid to lap 78 and back, in the server and in a real browser. The result appears at the flag and not before.
- Races of 44 to 150 laps, 20 to 26 cars, and races that end early pass every layer.
- The auditor rebuilt the main scores with own code. They agree.
- The race forecasts do not use later laps. The strategy pages did, in version 6 and in the first builds of version 7. That is fixed and tested.

## What was run on the final code

| Check | Result |
|---|---|
| `python -m pytest`, with the private data | 834 passed, 2 skipped |
| `python -m unittest`, version 4 | 36 passed |
| `npm run check`, `npm test`, `npm run build` | no error, 31 passed, equal to `web/dist` |
| `ruff check .`, `python -m mypy` for Linux and Windows | no finding |
| Browser scenario, four Monaco races and four invented ones | all passed |
| All 24 pages at two widths, workstation, accessibility | all passed |
| Page memory and frame times | 9 of 9 limits |
| Server under load | 117 of 118 limits. The simulator takes 2.5 s in the middle, the limit is 2 s |
| Traffic for 35 minutes | 26,656 requests, no internal error |
| `SETUP` from the archive in an empty folder with spaces and Turkish letters, Linux | exit code 0, 693 passed, 142 skipped without the private data |

**After the last look of the auditor** one more fault was fixed: `SETUP` did not remake the tables of an earlier version. The rebuild was tried on a copy of the real data. The auditor has not seen this change. It touches `config.py`, `etl.py` and `launcher.py`.

## What is yellow, and why

| Gate | Reason |
|---|---|
| Full-race simulation | Not measurably better than the grid. Too many overtakes, above all at Monaco |
| Leakage | The circuit page shows a retired car as out up to a lap early. The page says so |
| Strategy | Not shown to beat one stop at half distance. Needs a clean test in 2027 |
| Driver fingerprint | Only eight pairs after a team change. Mostly the car |
| Engineering | 4 to 8% slower than reality at Monaco, 14 to 15% at Melbourne. No measured car data |
| Browsers | Only Chromium at the time. Firefox and WebKit since 7.1 |
| Security | LightGBM has a published flaw without a fix. Since 7.1 the app no longer installs it, and CodeQL has checked the code |
| Installation | The `.cmd` files had not run on Windows. They have since 7.1, on GitHub and on the owner's computer |

## What is blocked

Nothing since 31 December 2026. When version 7.0 was accepted, no NVIDIA card had run this code. It has now, see [GPU_BENCHMARK_REPORT.md](GPU_BENCHMARK_REPORT.md). What is still open with evidence and the way on: [BLOCKERS.md](../BLOCKERS.md).

## What was asked for and not done

- **Complete telemetry.** 40 whole laps exist, of one race. The providers cannot be reached from here. The collector is ready and was tested on an invented server only.
- Temporal Fusion Transformer, learning from unlabelled telemetry, Bayesian search, multi-agent learning, an airflow case in three dimensions, SolidWorks, ANSYS, MATLAB. Reasons: `TASKS.json`.
- PostgreSQL and a login: one user, one computer.
- Qualifying, practice and sprint timing are not in the archive.

## Repeat

```
python -m pytest
python tests/browser_monaco.py <folder> 2026
python scripts/audit_v7.py early
python scripts/audit_v7_future.py <empty folder>
python scripts/make_release.py
```
