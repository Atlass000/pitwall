# Race strategy in V7

Two questions, kept apart in the code, the API and the page:

- **What will the team do?** A forecast, learned from what teams did. Label: predicted. Code: `pitwall/horizon.py`.
- **What should it do?** Advice, computed from a model of lap time. Label: simulated. Code: `pitwall/planner.py`.

A forecast that a team will stop is not advice to stop, and the other way round.

## Test plan, written before any score was computed

**Data.** 2023 and 2024 have lap times and stops, but no tyre, weather or race control records. 2025 and 2026 have them and are used seasons, so every score on them is a development score. The next clean test is 2027.

**Folds.** Races in order of date. Train on the first 12, 17, 22, 30 and 38 races, score on the next 5, 5, 8, 8 and 8. All lie in 2023 and 2024. After the choice, train on both seasons and score once on 2025 and once on 2026.

**Errors.** One number per race, then the mean. Intervals resample races (`predict.paired`, 95%).

**Choice rule, the same everywhere.** Candidates are listed from simple to complex. Take the one with the lowest mean error on the choosing races. Then step back to the simplest candidate whose difference from it has an interval that includes zero.

| Question | Candidates, simple first | Error | Chosen on |
|---|---|---|---|
| Stop within 1, 2, 3, 5, 10 laps | table chained, table per horizon, V6 one-lap trees chained, trees that see how far ahead they look (hazard), trees per horizon | mean log loss over the five horizons | folds |
| Next dry compound | most common, most common other than the present one, counts by present compound and laps left, logistic regression | log loss | walk forward inside 2025, from race 9 |
| Laps a set stays on | one curve in laps, one curve in shares of the distance (both chosen without compounds on the folds), then the winner with one curve per compound | log likelihood of the next 15 laps, with censoring | folds, then 2025 from race 9 |
| Gain of stopping first | zero, one median, a line in laps between the stops, line plus tyre ages | absolute error in seconds | folds |
| Cost of a double stack | zero, one median, waiting time from the gap between the cars | absolute error in seconds | folds |
| Position after a stop | keeps its place, one pit loss for all, pit loss per circuit | absolute error in places | folds |

**What counts as a stop.** A lap that begins in the pit lane, as in V6. Now and then the whole field is led through the pit lane or restarts from it. Those laps are kept in the main score, so that it can be compared with V6, and left out in a second one.

**Censoring.** If the race ends inside the horizon and no stop came, the answer is no. If the car retired inside the horizon, the answer is unknown and the window is left out. A second score counts those windows as no.

**Advice.** Dynamic programming is compared with the V6 search, with plain sampling of plans (Monte Carlo) and with two habits: one stop at half distance, and the lap at which teams usually stop. All run in the same simulated races with the same luck. This tests the optimiser, not the model of tyre wear.

**Backtest of the advice.** The advice uses only what was known before the race and at the lap. It is then costed with the wear fitted afterwards on that race, the pit loss measured there and the cautions that really came. The plan the team drove is costed in the same way. This is fairer than comparing results, but a cost in a model is not a race result. If the advice is slower than the teams, the report says so.

**Refusals.** Wet tyres, changing weather and races without tyre records get a reason, not a number.
