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
