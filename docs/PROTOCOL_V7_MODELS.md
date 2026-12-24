# V7 test plan: the live race forecast

Written and committed before any of the comparisons below was run. The Git history shows the order.

**What was known at that moment.** The V6 scores of all V6 models on 2025 and 2026 (docs/VALIDATION_REPORT.md), and one number from V6 forecasts: on the last lap of Monaco 2025 the network gave the leader 62% and the simple baseline 76%. Nothing else on 2025 or 2026 has been looked at for this plan.

**2025 and 2026 are used test seasons.** Everything scored on them here is development work. Settings and choices come from the 2024 folds only. The next clean test is the 2027 season.

## The same for everything below

- Snapshots, inputs, labels and folds are those of V6: one snapshot 30 s after the leader completes a lap, 23 inputs, training on the first 22, 30 and 38 races, scoring on the next 8 each time. That gives 24 scored races, all of 2024. 2023 is only ever training data.
- The snapshot at the flag is a result and is never scored.
- Each race counts once. Main measure: log loss of the winner. Intervals resample whole races (10,000 draws, `predict.paired`).
- A temperature for a block of races comes from earlier blocks only (the first block has none), as in reports/nested_2024.json. For 2025 and 2026 it comes from all 24 races of 2024.

## 1. Phase benchmark

Checkpoints: before the start, lap 1, 5, 10, 20, 30, 40, 50, 60, 70, then 10, 5 and 1 laps to go. The last three count back from the distance that was run. The scorer uses that distance to pick the row. No model sees it.

A race counts at a checkpoint only if it has a forecast there. The number of races is reported each time.

Measures: log loss, Brier (sum over the cars), right favourite, winner among the three highest chances, calibration error of the win chances (ten steps), mean absolute error of the finishing place for cars still running, and the rank correlation between expected and official places of cars still running. The forecast before the start gives win and podium chances only, so its rank correlation uses the order of win chances over all starters, and it has no place error.

Models: the six of V6 and their blend. Before the start: the V6 pre-race blend and its grid table. Added later only if a rule below lets them in: a new calibration and a new network, marked as development.

## 2. Is the network underconfident late in a race?

Measured first: over the last ten forecast laps, the mean chance given to the favourite against how often the favourite won.

Candidates, all fitted on predictions for races the network had not seen. `s` is the share of the race left, from the planned distance.

| Name | Form | Free numbers |
|---|---|---|
| C0 | one temperature (V6) | 1 |
| C1 | temperature that changes with the race: log T = a + b s | 2 |
| C2 | mix with the baseline: log p = u log p_network + v log p_baseline | 2 |
| C3 | mix that changes with the race: u and v are each a + b s | 4 |

Choice: leave one race out over the 24 races of 2024 (fit on 23, score the other). The lowest mean log loss wins, but a form with more free numbers must be better by at least 0.005, otherwise the simpler one is taken. Check: fit on earlier blocks only, 16 races. The chosen form is then fitted on all 24 races, frozen, and scored once on 2025 and 2026.

It is offered as an option if the 95% interval of its difference to C0 on the 24 races lies below zero. The default stays C0 either way.

## 3. Which cars still count as running?

V6 rule: a car counts if it has finished a lap and its last crossing is less than 2.1 of the leader's latest laps ago. Two faults were seen in 2023 and 2024 data. A car that needs more than 30 s longer than the leader for lap 1 gets chance zero for one snapshot (13 of 20 cars in Monaco 2024). And a car that retired long ago counts again when a red flag stretches the leader's lap.

New rule, from the same inputs: before its first finished lap a car's clock starts at lights out, and its gap is the time since the leader crossed. A car once judged out stays out until it finishes another lap.

*Added on 24 December, before any score of this section was computed.* The leakage audit found a third fault. V6 dates the end of a lap by the start of the next lap, and by the lap's own time only if there is no next lap. In 37 of 5,506 snapshots the car had finished its lap by its own time, but the start of the next lap was stamped after the cut, so the inputs depended on a later row. In the new rule a lap is over at the earlier of the two times.

Measured on 2024 folds, laps 1 to 3 and all laps: how many cars that later finished in the top ten, on the podium or first had chance zero; log loss of the top ten and podium chances with a floor of 0.001; win log loss. The new rule is offered as an option if the first count falls and the win log loss over all laps does not rise by more than 0.005. Two ways are scored: the old weights with the new inputs, and new weights.

**Laps to go.** V6 counts them from the planned distance, also when an extra formation lap has already shortened the race. A second option feeds the distance known at each lap. Race control messages exist for 2025 and 2026 only, so the 2024 folds cannot judge it. It is reported for the races it changes and stays off.

## 4. Model comparison

Every family gets three settings, written here. For each block the setting is the one with the lowest log loss on earlier blocks (after their own temperatures). The first block uses the setting listed first. So no block picks its own setting. The best of three on all blocks is also shown and marked as optimistic.

One snapshot at a time. Each has one model per question (win, podium, top ten, place), rows weighted so that races count alike, chances rescaled over the field:

| Family | Settings |
|---|---|
| Logistic regression | C = 0.1, 0.01, 1 on the inputs scaled as for the network |
| Random forest, 300 trees, 40% of inputs per split | smallest leaf 200, 50, 800 rows |
| Extra trees, same | smallest leaf 200, 50, 800 rows |
| XGBoost, 200 rounds, rate 0.03 | depth 2, 3, 1 |
| LightGBM, 200 rounds, rate 0.03 (V6 is the first) | 3, 5, 8 leaves |
| CatBoost, 200 rounds, rate 0.03 | depth 2, 3, 4 |

The whole race so far. All share the V6 recipe: 8 passes, AdamW, dropout 0.2, three seeds averaged, attention across the field, same five outputs and losses unless stated:

| Family | Settings |
|---|---|
| GRU (V6 is the first) | width 32, 16, 64 |
| LSTM | width 32, 16, 64 |
| TCN: causal convolutions, kernel 2, steps 1 to 128, so it sees 256 laps | width 32, 16, 64 |
| Causal Transformer: two layers, four heads, bias by distance in laps, no position table | width 32, 16, 64 |
| Graph attention: the GRU with attention across cars that also sees the difference in position and gap of each pair | width 32, 16, 64 |
| Deep ensemble: the GRU with ten seeds | width 32, 16, 64 |
| More tasks: the GRU also learns each car's position and gap five laps later | weight 0.3, 0.1, 1 |
| One task: the GRU learns the winner only (shows what the other tasks bring) | width 32, 16, 64 |

Also in the table, without tuning: Grid, Leader, RankGap and CLogit from V6, and the V6 blend.

**Rule for a new option.** The fourteen families in the two tables are the candidates. Compared with the V6 network on the same 24 races, a candidate must pass all four:
1. Mean log loss lower, and the 95% interval below zero after widening it for the number of candidates (the bootstrap of the largest t-value over all candidates).
2. Podium and top-ten Brier not worse by more than 0.003, place error not worse by more than 0.1.
3. The tests in tests/test_sequence.py and tests/test_leakage.py: later laps, padding, other races in the batch and the order of the cars change nothing, and 150 laps and 26 cars work.
4. One lap of 22 cars takes less than 50 ms on one processor core.

If none passes, no model is added and the report says so. The default model does not change here in any case. After the choice, all families are fitted on 2023 and 2024 with the setting that is best on the folds and scored once on 2025 and 2026.

The V6 network was itself picked on these 24 races, so its score is a little flattering. That makes the rule stricter for the others.

**Left out, with the reason.** Temporal Fusion Transformer: its extra parts serve fixed traits, known future inputs and forecasts of many horizons, which this task does not have, and what remains is a recurrent encoder with attention, which is in the table. Learning from telemetry without labels, contrastive or not: the archive holds five minutes of one race. Bayesian search of settings: with 24 scored races, more search mostly finds luck.

Also planned: the V6 network without one group of inputs at a time, on the folds, to see what it relies on.

## Choices made on the 2024 folds, written down before 2025 and 2026 were scored

- **Calibration:** C2, the mix with the baseline (0.885 against 0.929 for C0). Its interval, -0.116 to +0.024, crosses zero and the check with earlier blocks shows no gain (1.174 against 1.172). So it is not offered. It is scored once on 2025 and 2026 as the plan says.
- **Running cars:** the new rule passes. Four top-ten finishers had chance zero in laps 1 to 3, now none has, and the win log loss does not rise (0.959 against 0.962).
- **Models:** no family passes. The closest is the GRU with more tasks, 0.005 better, widened interval -0.095 to +0.085.
