# Changelog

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
