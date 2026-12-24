# V6 test plan: before the race and over the season

Written and committed before any V6 model was scored on 2014 to 2022.

**Why a new plan.** V5 already used 2025 and 2026 as test seasons, and its pre-race and title models lost to simple rules there. Those seasons are no longer untouched. F1DB adds results since 1950, so V6 uses seasons that never influenced a Pitwall model.

| Seasons | Role |
|---|---|
| 1994 to 2003 | First training data only |
| 2004 to 2013 | Development: features, model choice, settings |
| **2014 to 2022** | **Clean test. Scored once with frozen settings** |
| 2023 to 2026 | Reported separately. V5 looked at these seasons, so they are not a clean test |

Each season is predicted by models trained on the eight seasons before it.

**1. Race winner, known on the grid.** Inputs: grid, qualifying and practice gaps, recent form and pace of driver and team, reliability, results at the circuit, how much grid order usually holds there. Main measure: log loss of the winner, one value per race. Baseline: `Grid`, the share of wins from each grid slot over the same eight seasons. Also reported: right favourite, podium Brier.

**2. Retirement.** Will this car retire? Main measure: log loss per race. Baseline: the recent retirement rate of the whole field.

**3. Drivers' title after each round.** Simulation with the points rules of each season, sprints and countback. Main measure: Brier score over all drivers, one value per season (mean over rounds). Baselines: `Leader` (the points leader wins) and `Gap`, a one-parameter model of points gap against points still available, fitted on development seasons.

**Decision rule.** A model replaces the baseline in the app only if its 95% interval on 2014 to 2022, resampling races or whole seasons, excludes zero. Otherwise the baseline is used and the result is published anyway.

**Frozen settings.** Chosen on 2004 to 2013 only. Winner: `Blend`, the mean of the order model, CatBoost and extra trees (log loss 1.374 against 1.595 for the grid). Retirement: logistic regression. Title: driver drift 0.3 and team drift 0.6 for the simulation, 25 for the gap model.

## After the test: what changed and what cannot be proved

**The calendar looked ahead.** The audit found that title chances counted the races left from the season as it was finally run. In four seasons the calendar changed after the first race, so the first scores used information from the future. The forecast now uses the races planned at each date. No setting was refitted. The title scores were then computed again, which is development work and no longer a clean test. The first scores stay in `reports/forecast_v6.json` under `title_first_scored`. Winner and retirement forecasts are not affected.

| Season | Races planned after each round | When it changed |
|---|---|---|
| 2020 | 8 from round 1, 10 from round 2, 13 from round 4, 17 from round 7 | [2 June](https://www.fia.com/node/32128), [10 July](https://fia.com/node/32369), [24 July](https://www.skysports.com/f1/news/12433/12035235/nurburgring-portugal-and-imola-races-added-to-f1-2020-calendar), [25 August](https://fia.com/node/32930) |
| 2021 | 23, then 22 from round 12 | [28 August](https://www.formula1.com/en/latest/article/breaking-formula-1-announces-revised-22-race-calendar-for-2021.6OaQqLr4jrU5Ia2va3sjkv) |
| 2023 | 23, then 22 from round 6 | [17 May](https://www.skysports.com/f1/news/12433/12882749/emilia-romagna-gp-imola-race-will-not-proceed-amid-heavy-flooding-in-northern-italy) |
| 2026 | 24, then 22 from round 2, then 23 from round 11 | [14 March](https://www.the-race.com/formula-1/f1-bahrain-saudi-arabia-races-cancelled-no-replacement/), [26 July](https://www.beinsports.com/en-us/motorsports/articles/malaysia-to-host-additional-formula-one-grand-prix-in-october-2026-07-26) |

Two approximations remain. Sprints left are counted from the season as run. Seasons before 2020 were not checked for changes during the year.

**The order of the work is self-reported.** The plan, the frozen settings and the scores are three separate commits in that order, kept under [pull request 23](https://github.com/Atlass000/pitwall/pull/23). They reached GitHub together, so their times come from the author's computer. Nobody outside can rule out an earlier run. The next study should push its plan first.
