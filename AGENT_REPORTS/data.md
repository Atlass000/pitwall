# Data agent (roles 02 and 03)

Nothing was downloaded. The providers were never contacted. Tests of the collector use a **synthetic** provider on this computer.

## Results
- **Archive.** 519 of 519 raw answers match their SHA-256. 471 files in `local/views` and 6 tables in `local/seasons` are exact copies and are not counted. All 1,365,605 rows of the ten provider tables are accounted for.
- **Coverage.** 495 sessions x 10 kinds of data: 418 complete, 6 partial, 150 cancelled, 4,376 missing. Tyres, pit stops, weather, race control, positions and live gaps exist for 47 of 93 races. Practice, qualifying and sprints: none. Whole-lap telemetry: 40 laps of Melbourne 2025, 5.1% of that race.
- **Deep checks.** 16 checks on 93 races: 0 new problems, 10 known exceptions with a reason, 150 notes. 11 injected errors are all found.
- **ETL.** All 16 old tables rebuilt with the same values and types (a changed value and deleted rows are noticed by the comparison). Peak memory 1,012 -> about 545 MB.
- **Synthetic telemetry**, real sample rates, 78 laps x 20 cars: 961,170 samples in 6 s, peak 305 MB. Six such races 33 s, 418 MB. 150 laps x 26 cars 392 MB.
- **Costs of the missing data** (`--plan`): small tables 298 requests, 7 MB, 11 min. Monaco 2025 and 2026 telemetry 384 requests, 336 MB, 14 min. All races 14,558 requests, 12.5 GB, 9 hours, 2.7 GB on disk.

## Repeat
    export PITWALL_LOCAL=... PITWALL_STORE=...
    python scripts/verify_data.py [--write]
    python -m pytest -q tests/test_telemetry.py
    python scripts/telemetry_load_test.py <empty folder> [--laps 150 --cars 26 --races 6]

## Findings for others
1. **Monaco 2024.** OpenF1 stamps lap 1 with the restart, 2,449 s late. `features.py` makes lap 1 last 7.6 to 77.5 s. The input `neutral` is therefore wrong on laps 2 to 12. Order does not change. Not repaired, because the frozen models were trained with it. When race control of 2024 arrives, messages before the restart will count as "before lights out", so the red flag will not show.
2. **Tyre age is one lap too high after each stop** in six races, among them Monaco 2025 and 2026. The feed is early there.
3. **Miami 2025.** OpenF1's lap 1 is wrong by up to 21.6 s, Jolpica's is right. The store keeps OpenF1's.
4. **After the download,** two tests in `test_platform.py` that expect no tyre data for 2023 would have failed, and SETUP.cmd runs them. They now have a precondition.
5. The old panel "Races covered" on the Data page counts five minutes of telemetry as one race.

## What failed on the way
- A first draft said the pace inputs of eleven laps were wrong in Monaco 2024. Measuring it showed the caution input instead.
- `--verify --repair` first led to a dead end. Damaged answers are now jobs of their own and hold back a rebuild.
- The database cost in the first plan was a guess. It is measured now.

## Open
- The collector has never met a real provider. Limits: OpenF1 from the project's notes of 2026-12-23. Jolpica's guide was never read, so its pace is a cautious choice.
- Windows file locking (`msvcrt`) is written but not run.
- No real whole race of telemetry exists, and no sample of 2026.
- `stats/kalman.py` reads the whole position table for each driver. Use `load(name, session=..., car=...)` before running it on full races.
