# Changelog

## 7.2.0, 31 December 2026
- New page "Next race": who is likely to win, reach the podium, score or retire before the race has started. The forecast has four stages: before the weekend, after practice, after qualifying and on the grid. It says what it knows, since when, and what is missing.
- `NEXT_RACE.cmd` gathers the calendar, entry list, session results, weather and news. News become dated facts with a source and a fixed effect, for example a grid penalty. Each forecast is locked in a chain of checksums before the start, and only locks are scored.
- The calendar and line-ups of 2027, read from Formula 1 and FIA pages.
- New page "Live" with `RACE_DAY.cmd`: order, gaps, stops, tyres, messages and a forecast after each lap. It plays recorded races, and it has an adapter for the paid live access of OpenF1, which nobody has used yet.
- `UPDATE_DATA.cmd` also takes the newest F1DB release after checks, so the results of 2027 can come in.
- Fixed: the title chances of 2021 to 2023 did not count the sprints left. The scores change by at most 0.007 in a single season and no conclusion changes: simulation minus points-gap rule on 2014 to 2022 is +0.004 instead of +0.003.

## 7.1.3, 31 December 2026
- First training on a real NVIDIA card, an RTX 4060 Laptop. It showed that the first steps in half precision overflowed and were left out while the learning rate went on. Such a step is now repeated with the same races.
- The full telemetry of Monaco 2025 is on the owner's computer: every driver lap has car data and positions, without a hole.
- The telemetry page asks for the race first. With two recorded races it offered laps of different circuits for comparison.
- The coverage report describes each race with telemetry on its own.

## 7.1.2, 31 December 2026
- Fixed: when a telemetry download had ended but the database was not built, the next run said there was nothing left and the answers stayed out of the database. They are now added without a new request. Found and fixed by the owner with Codex.

## 7.1.1, 31 December 2026
- Fixed: SETUP.cmd opened from inside the ZIP file now stops with an explanation. On the owner's computer Windows removed files from that temporary folder during setup, and 23 tests then failed.
- Fixed: one test needed a right that ordinary Windows users do not have.
- Fixed: one leakage test asked for equality to the last digit, which differs between processors. It now allows 1e-6 and proves that one race too many still fails.
- The code is now under the MIT licence. Race data and what was made from it keep their own terms.
- First full setup on the owner's Windows computer with the private race data: 847 tests passed, that one failed, 5 skipped.

## 7.1.0, 30 December 2026
- Forecast: over the last five planned laps the leader gets back the chance the network withheld. The rule was written before any score and passed on the 24 races of 2024: the last forecast of a race went from 0.272 to 0.215. 2025 and 2026 agree, but they are used test seasons. See docs/LATE_RACE.md.
- Security: trained trees are plain number arrays. The app no longer installs or loads LightGBM, which has an advisory without a fix. The answers differ by less than 1e-15.
- Security: CI and the container install only Python packages with a known checksum.
- Fixed: the strategy page did not know the special tyre rules of Monaco 2025 and Qatar 2025.
- Fixed: a setup that stopped halfway is recognised and finished, a new NVIDIA driver text is read, two programs can use the model registry at once, and tables are not rebuilt while downloads are missing. Partly from the owner's work with Codex.
- Fixed: charts were drawn again inside the notice of a size change, which WebKit reported as an error.
- Tests: the race pages run in Chromium, Firefox and WebKit on Linux and Windows for every change. Random inputs for the calculations of the page.

## 7.0.0, 26 December 2026
- Fixed: Monaco stopped at lap 77. Distance, laps run, forecasts and simulation were one number. `pitwall/state.py` now owns them, with explicit race states from the grid to the classification. Every page, endpoint and model runs to the real last lap. Tested on 93 real races and on invented ones of 44 to 150 laps.
- Fixed: the first lap of a replay carried the final result in the answer. The result now has its own endpoint, asked for at the flag.
- Fixed: 37 of 5,506 forecasts depended slightly on a later row. The pages no longer do. The published scores are the same within rounding.
- Fixed: podium chances could add up to 3.37. All chances now add up and are nested.
- Fixed after the independent audit: strategy pages used the leader's lap for every car. For half of all car-laps the pace took in an unfinished lap, and in 333 cases a tyre was named before the stop.
- Fixed: three disqualified drivers were listed with a place.
- Fixed: red flags without an end, a lost safety car in Mexico 2026, and tyre sets shown before the stop.
- New pages: timeline with zoom, one clock for all race pages, charts by lap, multiview with saved layouts, pit plan, forecast by stage, driver fingerprint, race simulation of the car, data coverage.
- Strategy: forecasts of the next stop, the next compound and tyre life, and an exact planner that knows the rules of each race.
- Models: 14 model types on the same races. None replaced the network. A training command with checkpoints for the owner's computer.
- Driver fingerprint from lap and sector times, with the share that belongs to the car.
- Championship: the points rules of every season since 1950, checked against 1,683 official totals, and the title forecast tested on 1958 to 2003.
- Simulator: whole races from lights out, with weather, cautions, red flags, retirements and points. 10,000 races in 5 to 7 s.
- Learning agents: a Gymnasium environment and six methods, compared with exact planning, search, fixed rules and the real teams. Exact planning won. No learned policy is in use.
- Engineering: 78 to 150 laps with load transfer, slip, heat and an energy balance that closes. A third CFD mesh.
- Setup makes the tables of an earlier version again, so that the fixes above reach an existing data folder.
- Data: checksums of all 519 files, a coverage report for 495 sessions and a collector that can go on after a stop.
- Server: limits for calculations and connections, a WebSocket replay, backups, a model registry with a way back, drift checks and 13 Windows files.
- Security: model files are opened by a reader that knows 20 names and refuses everything else.

## 6.0.0, 24 December 2026
- Independent audit in docs/AUDIT_V6.md, with a script that rebuilds the scores. Every headline number matched. Its findings are fixed below.
- Fixed: title chances counted the races left from the final calendar. They now use the races planned at each date. Both sets of scores are published.
- Championship page: shows the two methods that were tested, with sprints, instead of the version 5 simulation. It works without the timing data.
- Fixed: strategy advice on laps 1 and 2 read lap times up to lap 3.
- Pit agent: intervals now resample races, not starts. It still loses.
- Model files are opened only if they match their checksum. Internal errors no longer reach the browser.
- What-if page: warns when cars were on wet-weather tyres. SETUP.cmd rebuilds forecasts made by an older version.
- Removed: a short converted telemetry series that no page used.
- Tyres: pace loss by age measured from cars that share a lap. It is fast at first and levels off. A new short-term pace forecast beats no change in 2024, 2025 and 2026. See docs/TYRES.md.
- Strategy planner: an assumed extra penalty after 30 laps is gone, because the data contradicts it.
- Simulator: the wear rate now comes from 2023 and 2024 only.
- Circuit in 3D: the outline of all 26 circuits used since 2023, with the estimated place of every car at each lap. Height is real for Melbourne only. The outlines also work without the timing data.
- The app now opens without the private timing data and shows every page that does not need it.
- First solved CFD: 27 converged SU2 cases of a wing near the ground, checked against NASA, with a 3D view. Lift matches, drag is still 8 to 13% high. See docs/CFD_GUIDE.md.
- Portfolio text in English and Turkish.
- Dashboard: 16 pages in five areas, with new pages for history, what-if races, pre-race forecasts, statistics and research.
- Pit stops: a new model beats the tyre-age table in 2024, 2025 and 2026, and is the default.
- Race simulator for the whole field with traffic, cautions and retirements, and a pit agent trained inside it. The agent lost to a fixed mid-race stop. See docs/SIMULATOR.md.
- Research library: 40 checked sources with search, and what they mean for the project in docs/RESEARCH_SUMMARY.md.
- Statistics lab: tyre life, causes of retirement, safety car detection, tyre wear, grid advantage and sensor fusion, with methods and failures in docs/MATHEMATICS.md.
- History since 1950 from F1DB, with an API. Every driver season total since 1991 rebuilds exactly.
- Pre-race winner and retirement forecasts beat their baselines on 2014 to 2022, a clean test. The title simulation tied a points-gap rule, so that rule is the default.
- Security: imported files in the original demo can no longer inject markup, and local servers map requests to a fixed file list.
- Fixed: the tyres page failed with pandas 2.
- Security: PyArrow 26.0.1 or newer is required (CVE-2026-25087 and a flaw in its bundled Brotli). CI tools and Docker images are pinned by hash.
- Releases: a workflow builds the source ZIP, checksum, parts list and signed provenance as a draft.
- Repository: CI on Linux and Windows, CodeQL, dependency audit, Scorecard, Dependabot, issue forms, code of conduct.

## 5.0.0, 23 December 2026
- Real-data store from 519 verified downloads. Fixed two provider problems: cooldown laps counted as race laps, and 446 missing laps in Miami 2025.
- First models trained on real races, with a written protocol and one held-out scoring run.
- Tyre, pit, strategy, driver, championship and hybrid lap models.
- API, new dashboard, tests, collector and Windows scripts.
- V4 demo kept unchanged. Its guides moved to `docs/legacy_v4/`.
