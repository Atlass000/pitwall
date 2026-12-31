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
11. 25 December: strategy, physics, data, machine learning and platform work merged. The agent for the pages was stopped by the user before its report. Its commits were complete, its tests were run again here.
12. 25 December, 11:18 to 22:47: work stood still, usage limit. Two agents (simulator with learning agents, driver fingerprint with championship) went on after it.
13. 25 December, 23:15: an independent auditor started, who had written none of the code. 26 December, 01:35: report with one high finding, the look-ahead on the strategy pages. Fixed the same night, the auditor's tests stay in the suite.
14. 26 December: store rebuilt beside the old one. 15 of 16 tables equal, three cells of `classified` changed as intended. Published forecasts identical.
15. 26 December: 833 tests pass with the private data, 2 skipped. 36 original tests and 31 page tests pass. All browser tests and the load test repeated on the final build.
16. 26 December: installation from the release archive into an empty folder with spaces and Turkish letters. It showed two tests that depended on this workspace. Both were corrected.
17. 29 December: the owner asked for eight open items. The Codex copy on the owner's computer was compared with 7.0.0. Its setup had failed because its session had no internet access.
18. 29 December: LightGBM objects converted, late-race correction written down, scored and passed. 849 tests pass with the private data, 2 skipped.
19. 30 December: package checksums made by a workflow, because this workspace cannot reach the PyTorch server. The whole suite was run with LightGBM blocked: only the tests that train a model need it.
20. 30 December: pull request 33 opened. Its first run found three things this workspace could not: two study modules that did not start on Windows, two type errors, and notes missing on commands read earlier. CodeQL found an exception passed to a page. All fixed. Firefox and WebKit passed on Linux and Windows.
21. 31 December: the owner installed the NVIDIA build and trained on the RTX 4060. One test failed there: the first steps in half precision overflowed and were left out. Fixed, repeated on the card, 10 of 10 passed.
22. 31 December: the owner fetched the telemetry of Monaco 2025. All 1,423 finished laps of 20 cars are whole. The same answers were added to this workspace and give the same tables.
23. 31 December: the owner asked for everything that is left, done in parallel. Four agents built the forecast, the weekend data, the page and the race day in separate work areas after one contract (docs/CONTRACT_V72.md). A fifth audited the result.
24. 31 December: joined, 967 tests passed with the private data, 2 skipped.
25. 31 December: the audit reproduced the scores and found no leakage. It found two serious faults in the news rules and five of medium weight. All are fixed, see docs/AUDIT_V72.md.
