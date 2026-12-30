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

Everything above was committed before the first score (b3f9124). Everything below came later.

## What departed from the plan

- **Three choices were made on 2025, not on 2023 and 2024.** The compound model, one life curve or one per compound, and how strongly the wear rates are steadied. All three need the compound or its wear, and 2023 and 2024 have no tyre records. So **no 2025 score of these three is a test**. The numbers for 2025 only show how the choice was made. The plan announced the first two. The third was added later.
- **The steadied wear rates were added after a failure.** The first backtest used wear rates as V6 fits them, and the advice was no better than the teams: +0.4 s (-5.6 to +7.6). In Bahrain and Suzuka 2025 it lost 73 s and 59 s, because only one or two earlier races had been fitted. The rates are now pulled toward equal compounds with the wear measured on 2023 and 2024. Weights of 0, 5 and 20 races were compared on 2025, and 5 won. I had seen the 2026 result of the first version by then, so 2026 is not clean for this either.
- **Two changes to the gain of stopping first came after its first scores**: a candidate that also sees the gap, which was not taken, and separate error samples for cars that start from behind and from ahead. The first version promised too much to the car behind.
- **The page uses the pit loss of the circuit to say where a car comes out.** The rule picked one loss for all circuits. The difference is 0.03 to 0.06 places. The planner already uses the circuit's value, and two different costs on one page would confuse.

## Forecast: what the team will do

Mean log loss over the five horizons on 34 races of 2023 and 2024. Trees per horizon won, and nothing simpler was close enough.

| Candidate | Log loss |
|---|---|
| Table chained | 0.3307 |
| Table per horizon | 0.3301 |
| V6 one-lap trees chained | 0.3239 |
| Hazard trees | 0.3183 |
| **Trees per horizon** | **0.3136** |

Development scores against the chained table. PR-AUC is the area under precision and recall. Guessing gives the base rate.

| Horizon | 2025 difference | 2026 difference | 2026 base rate | 2026 PR-AUC | 2026 calibration error |
|---|---|---|---|---|---|
| 1 lap | -0.005 (-0.009 to -0.002) | -0.006 (-0.011 to -0.002) | 0.04 | 0.11 | 0.006 |
| 2 laps | -0.008 (-0.012 to -0.003) | -0.008 (-0.013 to -0.002) | 0.07 | 0.17 | 0.011 |
| 3 laps | -0.009 (-0.014 to -0.003) | -0.010 (-0.017 to -0.002) | 0.10 | 0.24 | 0.013 |
| 5 laps | -0.007 (-0.015 to +0.002) | -0.011 (-0.022 to +0.001) | 0.17 | 0.35 | 0.016 |
| 10 laps | -0.003 (-0.017 to +0.013) | -0.014 (-0.033 to +0.007) | 0.32 | 0.56 | 0.024 |

- **At 5 and 10 laps it does not measurably beat the table** in either used season.
- **It does not measurably beat the chained V6 model** either: +0.001 (-0.005 to +0.007) in 2025 and -0.004 (-0.011 to +0.003) in 2026.
- Counting retirements as no, or leaving out laps on which the whole field left the pits, does not change the picture.
- With one lap to go the chance is zero by rule. In the archive 14 of 1,554 such cars did stop. They were more than 30 s behind and still had to finish the lap before the last.

**Next compound.** Counts won on 2025. In 2026, 727 stops: log loss 0.820 against 1.063 for "the most common other compound", right in 65% against 42%. Average calibration error 0.07. Small sample, two seasons.

**Laps a set stays on.** Age as a share of the distance beats age in laps on the folds: -0.022 (-0.041 to -0.003). **One curve per compound adds nothing**: +0.004 (-0.039 to +0.048) in 2026. In 2026, 11%, 55% and 85% of sets came off before the stated 10, 50 and 90% points. This is how long teams use a set. When the rubber fails is not recorded.

## Stopping first, stopping together, coming out

| Archive, 2023 to 2026, cars within 5 s, green laps | Pairs | Median gain of stopping first |
|---|---|---|
| All | 1,827 | 2.8 s (2.3 to 3.1) |
| From behind (undercut) | 921 | 2.0 s (1.5 to 2.4) |
| From ahead | 906 | 3.6 s (3.2 to 4.0) |
| Answered on the next lap | 591 | 1.3 s (0.9 to 1.6) |
| Answered after 3 laps | 188 | 3.6 s (2.8 to 3.9) |

Staying out longer (overcut) is the same table with the sign turned: on average it loses. 40% of cars that started from behind were ahead after both stops. These are only pairs in which the other car answered within eight laps, so they are not a random sample.

- A line in the laps until the answer beats "no gain" on the folds (-1.0 s, -1.6 to -0.5) and in 2025 (-0.8, -1.4 to -0.3). **In 2026 the gain is not certain**: -0.5 (-1.0 to +0.1). A single pair is still missed by 3 to 6 s.
- The chance of being ahead afterwards beats the base rate in 2025 and **not in 2026** (Brier 0.214 against 0.217). For unlikely passes it is still too high, by 0.15 on the folds and 0.2 in 2026.
- **Double stack: no model beat "no extra cost"** on 88 cases, so none is used. Pit lane records of 2025 and 2026 do show a cost: the second car stood or queued 1.9 s longer in the median when it came in within 8 s (34 cases), and 0.1 s when it came later.
- **Place after a stop** is missed by 0.7 places in 2026 and 1.0 in 2025, against 3.1 and 5.0 for "keeps its place".
- **Traffic after a stop: failed.** The projected chance was worse than a fixed share in 2026 (Brier 0.221 against 0.188), so the page does not show it.

## Advice: what the car should do

`planner.solve` goes backward from the flag over lap, tyre age, compound, compounds used, sets used and caution. It is exact for its own cost model, and a test compares it with trying every plan. `planner.fixed` does the same for plans fixed now, with exactly 0 to 4 stops.

**The optimiser.** 297 real situations, 33 races, 400 random races each. Extra seconds against the driver who may react to a caution:

| Method | Extra time |
|---|---|
| Best fixed plan | +0.2 s (0.1 to 0.3) |
| V6 search | +0.2 s (0.2 to 0.3) |
| Random plans (Monte Carlo) | +0.3 s (0.2 to 0.4) |
| One stop at half distance | +2.9 s (2.4 to 3.5) |
| Stop at the usual age | +5.3 s (4.1 to 6.6) |

**The exact method is hardly better than the V6 search.** Its worth is that it handles special rules, any length and the reaction to a caution.

**The backtest.** 575 cars, 33 dry races without a red flag. Advice from lap 1, costed with what the race later turned out to be:

| Against the teams | 2025 and 2026 | 2026 alone |
|---|---|---|
| Advice that reacts to cautions | -4.4 s (-7.8 to -1.2) | -5.1 s (-10.2 to +0.1) |
| One stop at half distance | -3.2 s (-6.4 to -0.2) | |
| Stop at the usual age | +0.6 s (-3.4 to +4.3) | |

- **The advice is not proven better than one stop at half distance**: -0.9 s (-3.0 to +0.9).
- 2025 helped to choose the weight, so the first column is not a test. 2026 alone just includes zero.
- It was quicker than the team for 65% of cars. Worst races: Shanghai 2026 (+14 s) and Madrid 2026 (+12 s).
- With wear that levels off instead of a straight line the result is much the same: -4.7 s (-8.4 to -1.2).
- The costing sees neither traffic, damage, penalties served in the pits nor the defence of a place. All of these make real teams look worse than they are.
- In the race simulator the advice finished 0.7 places better than the team's plan (0.5 to 1.0), and half distance 0.8 places better. That simulator knows one kind of tyre and rivals who stop at random, so it flatters every tidy plan.

## Rules and refusals

- **Two dry compounds** are required, unless the car has used wet-weather tyres.
- **Monaco 2025, three sets.** All 18 classified cars used at least three. Elsewhere in 2025 two were enough for some.
- **Lusail 2025, 25 laps per set.** No set went further and 29 stopped at exactly 25. In 2026 sets ran 27 laps.
- Monaco 2026 is not treated as special. All classified cars used three sets there too, but a safety car and a red flag came late, so the archive proves nothing. No official source could be read, because the network is closed.
- **Cautions.** Median cost of a stop in 2025 and 2026: 22.8 s green (1,072 stops), 18.3 s under a virtual safety car (103), 15.3 s under a safety car (138). The planner uses one caution cost from earlier seasons.
- **Red flag.** Tyres can be changed without losing time. 71 sets in 4 races were changed that way. The advice then names the best set to restart on.
- **Wet tyres and changing weather: refused.** Six races with wet-weather tyres are too few to say when to change. If rain is measured while all cars are on slicks, the page warns.
- **No tyre records (2023, 2024): refused.** The forecast of a stop still works there.
- **No useful window left:** the answer says why. Either one lap is left, or the best stop costs more than it wins back. If uncertain wear could turn that around, it says that the plans are close.

## Limits

- 2025 and 2026 are used seasons. The next clean test is 2027.
- The optimiser and the backtest cover dry races without red flags only.
- The recorded tyre age is one lap too high after stops in six races. The page corrects it, the study above did not.
- Free sets of a team, fuel load and the true compounds behind the weekend names are not in the data.

## Run it again

`python -m pitwall.strategy_study` runs all parts, about 20 minutes on a shared machine. Parts: forecast, compound, life, pairs, rules, optimiser, advice, save. `save` fits `models/stop_horizon.pkl` and `models/first_stop.pkl` on 2023 and 2024. Results: `reports/strategy_v7.json`. API: `/api/v1/plan/{season}/{round}?lap=&code=` and `/api/v1/plan/report`. Page part: `web/src/plan.tsx`.
