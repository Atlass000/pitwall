# Acceptance matrix, version 7

GREEN: implemented, run, tested, documented, and checked again by the independent auditor. YELLOW: partial or uncertain. RED: missing or broken. BLOCKED: needs something from outside.

29 gates: 20 green, 8 yellow, 0 red, 1 blocked.

| Gate | Grade | Evidence | What is left |
|---|---|---|---|
| Complete 78-lap Monaco replay | **GREEN** | Own client: laps 0 to 78 and back, 2023 to 2026. Browser scenario 43 of 43, Monaco 2025 again from the unpacked archive |  |
| Correct final classification | **GREEN** | Classified order equals F1DB in 93 of 93 races, Monaco also in points, laps, status and grid |  |
| Correct lap 77 to lap 78 transition | **GREEN** | One lap to go at 77, flag at 78, no result before, back to 77 gives the same answers, by own client and in Chromium |  |
| Full-race simulation | **YELLOW** | Merged, page opens, runs every distance, does not read the race. Scores rebuilt with five seeds: not measurably better than the grid in 2025 and 2026, several realism checks fail and are reported | 2027 as a clean test, passing at Monaco |
| 90-lap stress test | **GREEN** | Own client and browser, no fault |  |
| 100-lap stress test | **GREEN** | Own client and browser, with red flag and restart, no fault |  |
| 150-lap synthetic endurance test | **GREEN** | Own client and browser, 26 cars, five retirements, no fault |  |
| Variable driver count | **GREEN** | 18 to 22 cars in real races, 20, 22 and 26 in synthetic ones |  |
| No unexpected sequence truncation | **GREEN** | Own forward pass without any length limit equals the stored scores over all 47 races. Every endpoint has one row per lap up to 150 |  |
| No future-data leakage in audited pipelines | **YELLOW** | A1, A2 and A8 closed: 53,249 car-laps without an early set or lap, 20 changed futures. Forecasts, plans, titles and simulators are clean. The circuit page still knows a retirement up to a lap early (A15, low) | A15: say it on the page or show it later |
| Full prediction probability normalization | **GREEN** | Win 1, podium 3, top ten 10 within rounding on all published laps, win <= podium <= top ten |  |
| Real telemetry coverage documented | **GREEN** | 40 of 921 whole laps counted again with own code, 519 raw answers, 47 of 93 races with tyre records |  |
| Missing telemetry correctly handled | **GREEN** | No data gives 404 with a reason, a hole of 79.7 s is listed and left empty, tested on Melbourne and Monaco 2025 | Repeat with a real whole race when there is one |
| GPU execution verified or explicitly blocked | **BLOCKED** | No NVIDIA card here: torch.cuda.is_available() is False, nvidia-smi not found | RUN_BENCHMARKS.cmd on the owner's PC |
| CPU fallback verified | **GREEN** | pitwall.train --check names the reason, the training tests pass on the processor, all scores were rebuilt without a card |  |
| Strategy engine verified | **YELLOW** | No look-ahead any more. Stop forecast rebuilt exactly. The advice is not proven better than one stop at half distance, and its backtest was not rebuilt | Clean test in 2027 |
| Driver fingerprint evaluated | **YELLOW** | Team-mate test and car shares rebuilt exactly. That the pattern belongs to the driver is not shown, and there is no telemetry in it. The documents say so | More pairs after a team change, whole-lap telemetry |
| Championship simulation evaluated | **GREEN** | All 46 seasons 1958 to 2003 rebuilt with own code: -0.490 against -0.489. Points of 1,683 drivers right. The texts agree now |  |
| Reinforcement learning evaluated | **GREEN** | Comparison and one stress case rebuilt with other luck: PPO +0.46 places behind dynamic programming, level when wear levels off. Rewards add up, no illegal stop. No policy is used | README and CHANGELOG say seven methods, there are six (A16) |
| Engineering simulation validated | **YELLOW** | 78 laps run and all own checks hold. Against real laps 4 to 15% too slow, tyre and heat numbers assumed. The report calls it not validated | Measured data |
| Energy conservation tested | **GREEN** | Sums of the 78-lap race made again from the lap table, drag and rolling also from the speed trace. 2.4 MJ of 1,746 are left, which fits pit entry and burned fuel |  |
| Backend integration verified | **GREEN** | 26,656 mixed requests, 1,533 replays, 3,000 strange requests, 2,400 requests at the first and last laps of all races, 833 tests. The two internal errors now give a reason |  |
| Database integration verified | **GREEN** | Rebuilt from the raw files: equal to the store before the repair, and three cells apart from it after, as intended. Stored forecasts equal, DuckDB equals Parquet |  |
| Frontend rebuilt from source | **GREEN** | npm ci, check, 31 tests and build in an empty folder: every file equals web/dist, after the last merge |  |
| Browser tests executed | **YELLOW** | New records after the last build, all passed in Chromium 159. Monaco 2025 and 24 pages at two widths rerun from the unpacked archive | Firefox and WebKit are blocked here. No person with a screen reader |
| Memory endurance tested | **GREEN** | 35 minutes: 449 to 710 MB. The same pages 42,480 times: flat at 704 MB. Ten page replays: +0.5 MB |  |
| Security reviewed | **YELLOW** | Hosts, origins, sockets, paths, model files and Git history checked by own tests. pip-audit on the new installation: LightGBM CVE-2026-92786 only, no fix exists | CodeQL, Windows file rights, a fix for LightGBM |
| Installation tested | **YELLOW** | On Linux, folder with spaces and Turkish letters: SETUP of the build before the last installed everything and stopped at one test. That test is repaired, all 693 pass in that environment, START and STOP work | SETUP.cmd and START.cmd on Windows, and one SETUP run of the last build that ends with 0 |
| Release archive verified | **GREEN** | Build 5045048395c4 from b28f043: 498 checksums right, equal to Git, no private data, runs with and without the timing data | The last build with these grades: compare its manifest with this one. Only documents, reports and audit scripts may differ |
