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
| `substitution` | the stand-in takes the seat, or already has it in the entry list. If the fact says whom he replaces, the forecast without news gets that driver back |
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

## Results of the first version

**The app now uses the amended version. Its scores are at the end of this file.** This part stays as it was.

Run once with the frozen choices, then once more after a fault in the data was repaired, see below. **2014 to 2026 are used test seasons, so this is development evidence.** Differences are model minus baseline, a minus is better, with 95% intervals over races.

| Seasons | Stage | Log loss | Baseline | Difference | Races better | Podium Brier | Top-ten Brier | Favourite won, model / baseline | True grid place inside 90% range, width |
|---|---|---|---|---|---|---|---|---|---|
| 2014-2022 | `before_weekend` | 1.556 | 1.764 | -0.208 (-0.330 to -0.101) | 112 of 182 | -0.0048 (-0.0077 to -0.0020) | -0.0042 (-0.0088 to +0.0003) | 42.3% / 41.2% | 89%, 10.2 |
| 2014-2022 | `after_practice` | 1.464 | 1.836 | -0.372 (-0.507 to -0.249) | 133 of 182 | -0.0100 (-0.0138 to -0.0063) | -0.0048 (-0.0093 to -0.0003) | 44.0% / 33.0% | 88%, 9.0 |
| 2014-2022 | `after_qualifying` | 1.333 | 1.537 | -0.204 (-0.345 to -0.078) | 108 of 182 | -0.0032 (-0.0060 to -0.0005) | -0.0061 (-0.0104 to -0.0018) | 52.2% / 51.6% | 90%, 3.9 |
| 2014-2022 | `on_the_grid` | 1.310 | 1.515 | -0.206 (-0.351 to -0.076) | 112 of 182 | -0.0028 (-0.0058 to +0.0002) | -0.0100 (-0.0148 to -0.0051) | 53.3% / 52.2% | known |
| 2023-2026 | `before_weekend` | 1.622 | 1.768 | -0.146 (-0.348 to +0.020) | 50 of 93 | -0.0037 (-0.0076 to +0.0001) | -0.0075 (-0.0140 to -0.0010) | 46.2% / 44.1% | 90%, 11.6 |
| 2023-2026 | `after_practice` | 1.539 | 2.153 | -0.614 (-1.009 to -0.278) | 58 of 93 | -0.0131 (-0.0200 to -0.0064) | -0.0215 (-0.0318 to -0.0114) | 44.1% / 35.5% | 91%, 11.0 |
| 2023-2026 | `after_qualifying` | 1.179 | 1.408 | -0.228 (-0.468 to -0.032) | 50 of 93 | -0.0023 (-0.0065 to +0.0020) | -0.0087 (-0.0161 to -0.0014) | 61.3% / 61.3% | 95%, 4.5 |
| 2023-2026 | `on_the_grid` | 1.164 | 1.478 | -0.314 (-0.585 to -0.087) | 57 of 93 | -0.0017 (-0.0059 to +0.0026) | -0.0130 (-0.0211 to -0.0051) | 61.3% / 60.2% | known |

**Rule 2 is met at all four stages** on 2014 to 2022. Retirement passes rule 3: -0.0064 (-0.0116 to -0.0013) in log loss.

After practice the championship order was the stronger baseline in the test seasons. Against it the model still wins: -0.300 (-0.439 to -0.179) and -0.229 (-0.438 to -0.052).

**What each stage adds** (log loss, later stage minus earlier one):

| Step | 2014 to 2022 | 2023 to 2026 |
|---|---|---|
| before weekend to after practice | -0.092 (-0.148 to -0.037) | -0.083 (-0.133 to -0.032) |
| after practice to after qualifying | -0.130 (-0.205 to -0.052) | -0.360 (-0.489 to -0.230) |
| after qualifying to on the grid | -0.024 (-0.061 to +0.020) | -0.015 (-0.055 to +0.025) |

## What is weak in the first version

- **The favourite is hardly right more often than with the simple order.** The gain is in how sure the forecast is, not in who is named first.
- **Before the weekend, 2023 to 2026:** the interval contains zero.
- **Rounds 1 to 3.** With 27 and 12 races little can be said, but in 2023 to 2026 the model was worse than the simple table once qualifying was known. The next race is a round 1, so the forecast should say this in `missing`. Until the audit it only said that the model was not shown to be better. See the last part.

| Stage | Rounds 1 to 3, 2014 to 2022 | Rounds 1 to 3, 2023 to 2026 |
|---|---|---|
| `before_weekend` | -0.385 (-0.942 to +0.032) | +0.093 (-0.395 to +0.521) |
| `after_practice` | -0.425 (-0.847 to -0.069) | -0.193 (-0.875 to +0.389) |
| `after_qualifying` | -0.028 (-0.231 to +0.166) | +0.319 (+0.082 to +0.570) |
| `on_the_grid` | -0.031 (-0.237 to +0.169) | +0.267 (+0.009 to +0.559) |

- **High chances of points and podiums are too high.** Cars with a chance of points above 70% before the weekend were given 92% on average and scored in 83% (2014 to 2022). A Plackett-Luce model has no sudden retirement of a strong car, so the chance of points and the chance to retire on one row can add up to more than one. The forecast says it in `missing`. Mixing the retirement chance into the drawn races is the obvious next candidate. It was not tried, because of rule 4.
- **On the grid the V6 blend stays the better model for 2023 to 2026:** the order model is +0.048 (+0.003 to +0.098) against it, and +0.009 (-0.026 to +0.046) on 2014 to 2022. The blend needs CatBoost and cannot be asked in the app.
- **Drawn grids are not what makes the score.** `direct`, without them, scored about the same at each stage. They are there for the range and for the news.
- **The official grid adds little to qualifying.** The interval contains zero. The history marks few real penalties, so this says nothing about a single car with a large one.
- **News was never scored.** There is no dated archive of news. The effects are rules of the sport written as code.
- **New teams** start from an assumed value (0.4 of the finishing scale) and new names of old teams count as new.

## The fault found after the first run

The history has no date of the sprint before 2024. The first run therefore took the second practice of the six sprint weekends of 2021 and 2022 as known before qualifying, although it was run after it, and counted those weekends when measuring drops on the grid. This broke the plan above. It was repaired by using the sprint results to find these weekends, and the run was repeated with the same choices. The development seasons have no sprints, so no choice was touched. The effect was small: after practice 1.4653 became 1.4636 on 2014 to 2022, and 1.5347 became 1.5392 on 2023 to 2026. The first scores stay in `reports/nextrace_v72.json` under `first_scored`.

## Locks

`python -m pitwall.nextrace lock` writes the forecast of the moment into `local/next/{season}-{round}/locks.jsonl`. Each line holds the checksum of the line before it, and `score` checks the whole chain first. The chain shows changed, moved, added and removed lines. It cannot show that the last lines were cut off or that the whole file was written anew, and the time comes from the clock of the computer. Only a copy at a third party, for example a commit pushed before the race, proves the time.

Scores of locks appear once the history release holds the result of the race. `pitwall/history.py` names one fixed release, so it must be raised first.

# Amendment after the first reporting run: retirement inside the drawn races

This part was written and committed after all scores above were known and before any score of the amendment. Rule 4 said that nothing is chosen again. This is the one exception, and it is named as such in the report.

**Reason.** Coherence, seen on the page, not a score. For Bahrain 2027 one row said points 99% and retire 9%. Both cannot be true. The chance to retire came from its own model and the drawn races knew nothing of it.

**Change.** In each drawn race every car may retire, with the chance of the retirement model. A retired car cannot win and gets no podium and no points. Win, podium, points and `retire` are all read from the same drawn races. So win + podium + points still add up to 1, 3 and 10, and for each car points + retire is at most 1.

**Can a retired car score?** It can, if it is classified. In the history a car counts as retired when an accident or a fault stopped it. In 2004 to 2013 this happened 913 times, and 12 of these cars were among the first ten. That is about 1 in 75, so no exception is made: retired means no points. At least ten cars always reach the finish in a drawn race. If more would retire, the ones that were closest to staying in stay in. With ten cars or fewer in the race the points add up to the cars that finish.

**Candidates**

| Name | Retirement in the draw | The order model learns from |
|---|---|---|
| `first` | none, as in the first run. Only for comparison | all cars, retired ones at the end |
| `whole` | full chance | the same model as `first`. It already contains part of the effect, so retirement may count twice |
| `finishers` | full chance | only the cars that did not retire, so nothing counts twice |

A scaled chance was considered and left out. The page would then show a retirement chance that is known to be too low, or two different ones.

**Rules**
1. Choice between `whole` and `finishers` on 2004 to 2013 only, one choice for all four stages: the lower log loss of the winner, as the mean of the four stages. If they are within 0.005, the lower top-ten Brier score. Inputs, depths and the early factor stay as chosen before.
2. Then one reporting run on 2014 to 2022 and 2023 to 2026 with the chosen one and with `first` beside it. Both stay in the report.
3. Coherence decides, not the score. The new version is used even if it is somewhat worse, and the text says so. Only if the 95% interval of the log loss difference to `first` lies above zero on 2014 to 2022 at any stage, `first` stays at all stages.
4. The sentence about too high chances of points in `missing` follows from the report, as before: it appears if the highest bin says more than 3 percentage points more than what happened, over all races from 2014 to 2026.

## Result of the amendment

**Choice on 2004 to 2013: `finishers`.** Mean log loss of the four stages 1.613 against 1.649 for `whole`. It was better than `first` at every stage:

| Stage | `first` | `whole` | `finishers` | `finishers` minus `first` |
|---|---|---|---|---|
| `before_weekend` | 1.975 | 1.971 | 1.962 | -0.013 (-0.025 to -0.001) |
| `after_practice` | 1.768 | 1.770 | 1.741 | -0.027 (-0.042 to -0.012) |
| `after_qualifying` | 1.430 | 1.438 | 1.384 | -0.046 (-0.065 to -0.026) |
| `on_the_grid` | 1.410 | 1.418 | 1.364 | -0.046 (-0.065 to -0.027) |

**Reporting run on the used test seasons.** Development evidence, as before. A minus is better.

| Seasons | Stage | Log loss, new | `first` | New minus `first` | New minus baseline | Top-ten Brier, new minus `first` |
|---|---|---|---|---|---|---|
| 2014-2022 | `before_weekend` | 1.5591 | 1.5556 | +0.0035 (-0.0039 to +0.0110) | -0.205 (-0.326 to -0.098) | -0.0059 (-0.0080 to -0.0039) |
| 2014-2022 | `after_practice` | 1.4634 | 1.4636 | -0.0001 (-0.0083 to +0.0083) | -0.372 (-0.505 to -0.250) | -0.0070 (-0.0092 to -0.0049) |
| 2014-2022 | `after_qualifying` | 1.3371 | 1.3332 | +0.0039 (-0.0090 to +0.0173) | -0.200 (-0.338 to -0.076) | -0.0061 (-0.0084 to -0.0038) |
| 2014-2022 | `on_the_grid` | 1.3101 | 1.3095 | +0.0005 (-0.0129 to +0.0144) | -0.205 (-0.348 to -0.078) | -0.0062 (-0.0087 to -0.0038) |
| 2023-2026 | `before_weekend` | 1.6185 | 1.6219 | -0.0034 (-0.0124 to +0.0050) | -0.150 (-0.350 to +0.016) | -0.0016 (-0.0038 to +0.0004) |
| 2023-2026 | `after_practice` | 1.5286 | 1.5392 | -0.0105 (-0.0195 to -0.0014) | -0.625 (-1.014 to -0.292) | -0.0025 (-0.0045 to -0.0006) |
| 2023-2026 | `after_qualifying` | 1.1637 | 1.1793 | -0.0156 (-0.0277 to -0.0041) | -0.244 (-0.482 to -0.048) | -0.0040 (-0.0063 to -0.0019) |
| 2023-2026 | `on_the_grid` | 1.1541 | 1.1640 | -0.0100 (-0.0242 to +0.0043) | -0.324 (-0.588 to -0.103) | -0.0043 (-0.0066 to -0.0022) |

- **On 2014 to 2022 the winner is forecast no better than before.** The log loss is slightly higher at three of the four stages, and every interval contains zero. The clear gain of 2004 to 2013 did not repeat there. In 2023 to 2026 it is lower at all stages, and the interval is below zero after practice and after qualifying.
- **Rule 3:** no interval lies above zero on 2014 to 2022, so the new version is used. All four stages still beat their baseline there. Before the weekend in 2023 to 2026 they still do not.
- **The chances of points and podiums became better.** The top-ten Brier score fell at every stage, only before the weekend in 2023 to 2026 with an interval that contains zero.

| Seasons | Stage | Highest bin of points: said / happened, `first` | The same, new |
|---|---|---|---|
| 2014-2022 | `before_weekend` | 92.0% / 83.4% | 83.1% / 83.0% |
| 2014-2022 | `after_practice` | 92.9% / 83.7% | 83.3% / 82.8% |
| 2014-2022 | `after_qualifying` | 92.8% / 84.0% | 83.0% / 83.5% |
| 2014-2022 | `on_the_grid` | 92.8% / 84.6% | 83.0% / 84.1% |
| 2023-2026 | `before_weekend` | 91.3% / 86.2% | 85.1% / 85.6% |
| 2023-2026 | `after_practice` | 91.5% / 86.4% | 85.1% / 85.7% |
| 2023-2026 | `after_qualifying` | 93.4% / 87.8% | 85.5% / 87.1% |
| 2023-2026 | `on_the_grid` | 93.6% / 88.4% | 85.6% / 87.4% |

By rule 4 the sentence about too high chances of points is gone from `missing`.

**Still weak.** Rounds 1 to 3 of 2023 to 2026 after qualifying: +0.275 (+0.070 to +0.486) against the simple table. On the grid: +0.220 (-0.005 to +0.468). Against the V6 blend on the grid: +0.009 (-0.023 to +0.044) and +0.039 (-0.007 to +0.088). Cars retire independently of each other in the draws, so a crash that takes out several cars, or a race of rain, is not in them. The draws also hold no car that is classified in the points after a retirement, which happened 12 times in 2004 to 2013.

The scores before the amendment are in `reports/nextrace_v72.json` under `before_amendment`, and those with the sprint fault under `first_scored`.

# Repairs after the audit

The findings are in [AUDIT_V72.md](AUDIT_V72.md). No choice was made again.

**Order of ties (L5).** Cars without a qualifying place were ranked in finishing order, which is later knowledge. They are now ranked by name. This changed 7 rows since 1988: two in round 6 of 2011, three in round 1 and two in round 14 of 2026. The study was run again. All choices of 2004 to 2013 came out the same. The scores of 2014 to 2022 are equal to six decimals. Of 2023 to 2026 only these moved:

| Stage, 2023 to 2026 | Log loss before | After | Top-ten Brier before | After |
|---|---|---|---|---|
| `after_qualifying` | 1.163691 | 1.163655 | 0.143051 | 0.143061 |
| `on_the_grid` | 1.154059 | 1.154060 | 0.141499 | 0.141500 |

The leak had no measurable effect. The numbers before the repair stay in the report under `before_tie_repair`.

**Rounds 1 to 3 (M6).** `missing` now also says that the forecast was worse than the simple table in rounds 1 to 3 of 2023 to 2026, with the difference and interval of each stage where that is so. The sentence is made from the report. At present: before the weekend +0.070 (-0.411 to +0.494), after qualifying +0.274 (+0.069 to +0.486), on the grid +0.220 (-0.005 to +0.468), all with 12 races.

**After the start (M5).** The API gives the last valid lock from before the start. Only without one does it calculate, and it says so. An official grid that was read after the start counts from the start on, because it is always published before it. A penalty that the program dropped because the grid contains it counts again where the grid is not used.

**Start time (L2).** No lock is made if the start in the weekend file and the start in the season file or the history are more than a day apart, or if the earlier of them has passed. If a race is really moved by more than a day, the season file must be changed first.
