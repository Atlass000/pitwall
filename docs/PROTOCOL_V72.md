# V7.2 test plan: a race that has not happened

Written and committed before any score of this study was calculated. The interface is in [CONTRACT_V72.md](CONTRACT_V72.md).

**The question.** The V6 winner model needs the grid. Before that there was no forecast. This study asks what can be said at four moments, and how sure it may sound at each of them.

## What is known at each stage

| Stage | Known | Not known |
|---|---|---|
| `before_weekend` | results of earlier races: form and pace of driver and team, points, reliability, results at the circuit | practice, qualifying, grid |
| `after_practice` | the same, and the best lap of each car in the timed sessions so far that came before qualifying | qualifying, grid |
| `after_qualifying` | the same, and order and gaps of qualifying | penalties after qualifying |
| `on_the_grid` | the same, and the official grid | the race |

- Sprint weekends have one practice. From 2024 on the sprint qualifying comes before the qualifying and counts as a timed session. In 2021 and 2022 the second practice, and in 2023 the sprint qualifying, came after the qualifying, so they are not used. The result of the sprint is never used.
- A car without a practice lap gets the gap of its team mate, else the upper quartile of the field. It never gets its qualifying gap. V6 did that, which is fine on the grid and a leak before qualifying.
- The entry list of the study is every car that started or was entered as "did not start". On the grid it is the cars that started. A car that withdrew earlier in the weekend is left out, which is a small piece of later knowledge. The history has no entry list with a date, so this cannot be repaired.
- The history has no news with a time. The effect of news is therefore defined, see below, and is not scored.

## Method

**Uncertain grid.** A grid model draws many possible grids. The race model gives chances for each grid, and the chances are averaged. The same race model is never told that a drawn grid is certain.
- Before qualifying the grid model is a Plackett-Luce model over the first ten grid places, linear in the inputs of the stage. How wide it draws is set by the likelihood of past grids, not by hand.
- After qualifying the grid is the qualifying order, and each car may drop. How often and how far is measured on past races. The sprint weekends of 2021 and 2022 are left out of this measurement, because the sprint made their grid.
- On the grid nothing is drawn.

**Race model.** Plackett-Luce, linear, with the inputs of the stage and the grid. Fitted for each stage with the true grids of past races.

**Training.** Each season is forecast by models fitted on the eight seasons before it, and by nothing else. Inputs exist from 1994 on.

**Candidates**, all fixed here:

| Stage | Candidates |
|---|---|
| `before_weekend`, `after_practice` | inputs `form` or `form + mate` (driver against team mate), times `plain` or `early` (a factor on the scores in rounds 1 to 3, fitted on the training seasons), times depth 3 or 10 of the race model. Eight each |
| `after_qualifying`, `on_the_grid` | inputs `form` or `form + mate`, times depth 3 or 10. Four each |
| every stage before the grid | `direct`: one Plackett-Luce model without drawn grids. After qualifying it takes the qualifying order as the grid. It is only a comparison and cannot be chosen, because news about the grid needs a grid |

**Baselines.** Each is a table: the share of wins, podiums and top tens of cars with that rank in the training seasons.

| Stage | Baselines |
|---|---|
| `before_weekend` | order of the race before, order of the championship. In round 1 both come from the season before |
| `after_practice` | practice order, and the two above |
| `after_qualifying` | qualifying order |
| `on_the_grid` | grid table. The V6 blend is also shown, as it is stored |

Where a stage has several baselines, the one with the best log loss on 2004 to 2013 is the one to beat.

**Retirement.** Same chance at each stage, from earlier races only. Candidates: the recent rate of the whole field (baseline) and a logistic regression.

## Seasons

| Seasons | Role |
|---|---|
| 1996 to 2003 | first training data |
| 2004 to 2013 | development. All choices are made here |
| 2014 to 2022 and 2023 to 2026 | one reporting run with frozen choices. **Both are used test seasons**, because V6 was scored on them. The result is development evidence and not a clean test |
| 2027 | the next clean test, only through locks made before each race |

## Measures, one value per race

- Main: log loss of the winner, with the floor of the project (a chance below 0.0001 counts as 0.0001).
- Brier score per car for podium and top ten, hit rate of the favourite with shared favourites sharing the credit, calibration in fixed bins.
- For the drawn grids: how often the true grid place lies between `low` and `high`. The target is 90%.
- Intervals: 95%, 10,000 draws of races, `predict.paired`. They are not corrected for the number of comparisons.
- Also shown, without any decision: rounds 1 to 3, sprint weekends, and the gain from each stage to the next.

## Decision rules

1. **Choice.** On 2004 to 2013, take all candidates within 0.005 of the best win log loss of the stage. Of these take the lowest Brier score for the top ten.
2. **Use.** A stage counts as better than its baseline only if the interval of the log loss difference on 2014 to 2022 lies below zero. If not, the forecast still appears, because the baseline has no grid range and no effect of news, but it says in `missing` that it was not shown to be better than the baseline.
3. **Retirement** follows the same rule. If it fails, the field rate is used.
4. Nothing is refitted or chosen again after the reporting run. If a fault in the code is found later, the first scores stay in the report.

## Effects of news, defined and not learned

| Kind | Effect |
|---|---|
| `grid_penalty` | the car drops by the stated number of places in every drawn grid. Once the official grid is known the fact changes nothing, because the grid already contains it |
| `pit_lane_start` | the car starts behind all others, also when the official grid is known |
| `not_racing` | the car leaves the entry list |
| `substitution` | changes the entry list, see `pitwall/nextrace.py` |
| `power_unit`, `upgrade`, `other` | none. The reason is stated |

A fact counts only if it is usable and was published at or before the time of the forecast. Each forecast is also made without news, with the same random draws.

## Addition after the development scores and before the reporting run

On 2004 to 2013 the race models that learn from three places were clearly better for the winner, and those that learn from ten places were clearly better for the top ten. No single candidate had both. One more candidate was therefore added: win and podium from the model of rule 1, and the chance of points from a second race model with the same inputs and depth 10. **Rule:** it is used at a stage if the interval of the top-ten Brier difference on 2004 to 2013 lies below zero. This was written after seeing the development scores above and before any score on 2014 to 2026.

**Choices frozen by these rules** (184 races, 2004 to 2013). Baselines to beat: championship order, practice order, qualifying order, grid table.

| Stage | Inputs | Early factor | Win and podium | Points |
|---|---|---|---|---|
| `before_weekend` | form | yes | depth 3 | depth 10 |
| `after_practice` | form | no | depth 3 | depth 10 |
| `after_qualifying` | form + mate | no | depth 3 | depth 10 |
| `on_the_grid` | form + mate | no | depth 3 | depth 10 |

The candidates differ by less than 0.005 in several places, so the early factor and the inputs against the team mate are not findings. Rule 1 settled them. Retirement: logistic regression.

## Results

Not calculated yet.
