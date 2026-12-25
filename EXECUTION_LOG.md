# Execution log of version 7

Times are UTC+3, 24 December 2026. The newest entry is last.

1. Handoff unpacked in an empty folder. 10 of 10 checksums match. `prepare.py` read, then run: 299 source files, 2,035 data files and 519 responses verified.
2. Recovery point: tag `v6-baseline` on the version 6 history, branch `v7`. The push address is switched off.
3. Reference 6.0.1 compared with version 6 in a separate folder. Nothing copied.
4. The lap 77 errors reproduced on version 6 for Monaco 2023, 2024, 2025 and 2026.
5. `pitwall/state.py` written. API, simulator, strategy, circuit and pages moved to it. Pages rebuilt with `npm ci`, `npm run check` and `npm run build`.
6. Database rebuilt from the complete raw archive after the red flag fix. All tables equal by value except `neutral`, as intended.
7. Forecasts published again. `reports/nested_2024.json` and both pit reports came out identical to version 6.
8. 348 tests pass with the private data, 1 skipped. 36 original tests pass. Browser scenario passes for four Monaco races and four synthetic races.
9. Four agents started: data, machine learning, pages, platform.
10. 25 December: a usage limit and two restarts of the workspace stopped the agents during the night. No committed work was lost. One SU2 run and one load test were cut off and are repeated. Agents resumed at 10:25.
