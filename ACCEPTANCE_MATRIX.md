# Acceptance matrix, version 7

GREEN: implemented, run, tested, documented, and checked again by the independent auditor. YELLOW: partial or uncertain. RED: missing or broken. BLOCKED: needs something from outside.

29 gates: 17 green, 9 yellow, 2 red, 1 blocked.

| Gate | Grade | Evidence | What is left |
|---|---|---|---|
| Complete 78-lap Monaco replay | **GREEN** | Own client: laps 0 to 78 and back, 2023 to 2026, no fault. browser_monaco.py rerun on the present build, 43 of 43 steps in each season | Store new browser evidence after the last merge (A4) |
| Correct final classification | **YELLOW** | Monaco 2023 to 2026 equals Jolpica and F1DB. Over 93 races three disqualified drivers have a place (USA 2023 HAM and LEC, Belgium 2024 RUS) | A3: fix etl.py line 59, rebuild the store |
| Correct lap 77 to lap 78 transition | **GREEN** | One lap to go at 77, flag at 78, no result before, back to 77 gives the same answers, by own client and in Chromium |  |
| Full-race simulation | **YELLOW** | Runs every distance, scores rebuilt with five seeds. Not merged. Not measurably better than the grid in 2025 and 2026, several realism checks fail and are reported | Merge v7-twin, test the page, report the noise of the seed (A7) |
| 90-lap stress test | **GREEN** | Own client and browser, no fault |  |
| 100-lap stress test | **GREEN** | Own client and browser, with red flag and restart, no fault |  |
| 150-lap synthetic endurance test | **GREEN** | Own client and browser, 26 cars, five retirements, no fault |  |
| Variable driver count | **GREEN** | 18 to 22 cars in real races, 20, 22 and 26 in synthetic ones |  |
| No unexpected sequence truncation | **GREEN** | Own forward pass without any length limit equals the stored scores over all 47 races. Every endpoint has one row per lap up to 150 |  |
| No future-data leakage in audited pipelines | **RED** | Forecasts are clean. /plan, /strategy and tyre_age in /races read laps and tyre sets the car had not reached: 26,833 and 333 of 52,316 car-laps | A1, then run scripts/audit_v7_future.py again. A2 and A8 as well |
| Full prediction probability normalization | **GREEN** | Win 1, podium 3, top ten 10 within rounding on all published laps, win <= podium <= top ten |  |
| Real telemetry coverage documented | **GREEN** | 40 of 921 whole laps counted again with own code, 519 raw answers, 47 of 93 races with tyre records |  |
| Missing telemetry correctly handled | **GREEN** | No data gives 404 with a reason, a hole of 79.7 s is listed and left empty, tested on Melbourne and Monaco 2025 | Repeat with a real whole race when there is one |
| GPU execution verified or explicitly blocked | **BLOCKED** | No NVIDIA card here: torch.cuda.is_available() is False, nvidia-smi not found | RUN_BENCHMARKS.cmd on the owner's PC |
| CPU fallback verified | **GREEN** | pitwall.train --check names the reason, the training tests pass on the processor, all scores were rebuilt without a card |  |
| Strategy engine verified | **YELLOW** | Stop forecast rebuilt exactly, next compound within 0.0013. The advice reads unfinished laps (A1) and is not proven better than one stop at half distance. Its backtest was not rebuilt | A1 |
| Driver fingerprint evaluated | **YELLOW** | Team-mate test and car shares rebuilt exactly. That the pattern belongs to the driver is not shown, and there is no telemetry in it. The documents say so | More pairs after a team change, whole-lap telemetry |
| Championship simulation evaluated | **GREEN** | All 46 seasons 1958 to 2003 rebuilt with own code: -0.490 against -0.489. Points of 1,683 drivers right. No look-ahead in the app | Correct README and LIMITATIONS (A5) |
| Reinforcement learning evaluated | **YELLOW** | Provisional. Comparison rebuilt with other luck: PPO +0.46 places behind dynamic programming, no learner wins, rewards add up, no illegal stop | Stress table, final text, merge, then one more look |
| Engineering simulation validated | **YELLOW** | 78 laps run and all own checks hold. Against real laps 4 to 15% too slow, tyre and heat numbers assumed. The report calls it not validated | Measured data |
| Energy conservation tested | **GREEN** | Sums of the 78-lap race made again from the lap table, drag and rolling also from the speed trace. 2.4 MJ of 1,746 are left, which fits pit entry and burned fuel |  |
| Backend integration verified | **GREEN** | 26,656 mixed requests, 1,533 replays, 3,000 strange requests, 763 tests. One internal error on an old synthetic archive | A9 and A10, both low |
| Database integration verified | **GREEN** | Rebuilt from the raw files: 16 of 16 tables equal, stored forecasts equal to the last digit, DuckDB equals Parquet | Rebuild after A3 |
| Frontend rebuilt from source | **GREEN** | npm ci, check, 31 tests and build in an empty folder: every file equals web/dist | Repeat after the last merge |
| Browser tests executed | **YELLOW** | Eight scenario runs and the endurance part rerun in Chromium 159, all passed. The other parts were not rerun | Firefox and WebKit are blocked here. New evidence after the last merge (A4) |
| Memory endurance tested | **GREEN** | 35 minutes: 449 to 710 MB. The same pages 42,480 times: flat at 704 MB. Ten page replays: +0.5 MB |  |
| Security reviewed | **YELLOW** | Hosts, origins, sockets, paths, model files, Git history checked by own tests. LightGBM CVE-2026-92786 has no fix | CodeQL, Windows file rights, pip-audit on a new install |
| Installation tested | **YELLOW** | Provisional. Only the author's tests of the Python part on Linux exist. No .cmd file has run on Windows | See an installation from the release archive, and SETUP.cmd on Windows |
| Release archive verified | **RED** | Provisional. There is no archive yet, and the versions still say 6.0.0 | Build it, unpack it in an empty folder, run it, compare hashes |
