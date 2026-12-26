# Data leakage audit

This is the author's part: the tests of the machine learning work and their results. The independent auditor adds a section below.

## Result

- **One real fault in the V6 inputs, small.** In 37 of 5,506 snapshots an input depended on a row that arrived after the cut. The largest change of a win chance is 0.063, the median 0.0002. The mean log loss of a season moves by at most 0.00006, so no reported score changes in its printed digits.
- **No other leak found** in inputs, models, pit models, published forecasts or the choice of drivers on the chart.
- The default inputs are unchanged, because the frozen model was fitted on them. The option `rule="v7"` has no such case in any of the 5,506 snapshots.

## The fault

V6 dates the end of a lap by the start of the car's next lap. Only if no next lap exists does it use the lap's own start plus duration. The archive stamps some starts late. Then a car had finished its lap by its own time, but V6 called the lap unfinished, because the next start came after the cut. With the later rows deleted, the answer changes. The option takes the earlier of the two times, since each is known at its own moment.

The worst case is Japan 2024, lap 2, after a red flag. All cases (season, round, lap): 2023 R9 L66, 2023 R18 L15, 2023 R18 L44, 2023 R19 L32, 2023 R20 L29, 2023 R20 L44, 2024 R3 L19, 2024 R4 L2, 2024 R5 L14, 2024 R10 L13, 2024 R10 L47, 2024 R11 L14, 2024 R14 L18, 2024 R15 L27, 2024 R15 L60, 2024 R15 L62, 2024 R18 L12, 2024 R18 L40, 2024 R20 L63, 2025 R4 L37, 2025 R7 L25, 2025 R19 L47, 2025 R21 L60, 2026 R2 L54, 2026 R3 L13, 2026 R3 L35, 2026 R6 L14, 2026 R8 L11, 2026 R8 L45, 2026 R9 L43, 2026 R11 L43, 2026 R12 L63, 2026 R13 L5, 2026 R13 L22, 2026 R14 L41, 2026 R16 L3, 2026 R23 L37.

## How it was tested

The tests change the raw tables, build everything again and compare the rows up to the cut. Tolerance: 1e-6 for inputs and chances, 0.01 for expected places, which come from 400 random orders.

| Question | Test in `tests/test_leakage.py` | Result |
|---|---|---|
| Later laps deleted, later laps changed, later stops changed, a longer race, every result changed | cuts at lap 1, 30 and the last forecast in eight races: Monaco 2023 to 2026, Japan 2024, Australia 2025, Malaysia 2026, Belgium 2023 | pass |
| Which models | frozen and refitted Grid, Leader, RankGap, CLogit, GBM, GRU, the streamed GRU, pit table, pit model | pass |
| Every snapshot of all 93 races, later rows deleted | `python tests/test_leakage.py` | V6: 37 cases above. New rule: none |
| Published forecasts of 2025 and 2026 | made again from races that end at the cut | same within rounding |
| Drivers shown on the chart | the page's own function on published forecasts, later laps deleted and replaced | pass |
| Flags and cautions | not an input of any race model. The race state is tested in `tests/test_endurance.py` | pass |
| Folds | in time order, no shared race, no race twice under another name | pass |
| Scaling | the stored means and spreads equal those of the training races alone | pass |
| Names, numbers and teams changed | same inputs, other row order | pass |
| Real race length | rows are cut at the real end. Predictions do not change with the cut, and shortened races still count from the planned distance (Monza 2023: 3 laps to go after lap 50 of 51) | pass |
| Can the test fail at all? | inputs shifted by one lap and an input that knows the real length are both caught | pass |

With two of the five changes, all models run at lap 1 and the last lap too. For the other three, inputs are compared at every cut and the models at lap 30, because equal inputs give equal forecasts.

The other network types (LSTM, TCN, Transformer, graph attention) were checked for padding, batch mates and lost laps in `tests/test_sequence.py`. Changing the future was run only for the models that are kept.

## Can the inputs recognise a driver?

Not by name. Through form and grid, partly. A tree model trained on 2023 to name the driver from one snapshot is right in 17.7% of cases in 2024, against about 5% by guessing among 22 drivers. With the form inputs alone 15.1%, without them 11.6%. It recognises Verstappen in half of his rows and calls others Verstappen in 6.5%. He won most training races, so part of what the network calls form may be one driver's dominance. Without the form inputs the folds score 0.937 against 0.962, interval of the difference -0.164 to +0.111, so the score does not rest on them.

## What remains

- **Earlier exposure.** 2025 and 2026 were scored by V5, V6 and now V7. All V7 scores on them are development. V6 picked its network on the 2024 folds, so those scores are a little flattering too.
- **The length of an answer.** Stored forecasts of a race have one row per lap, so their number tells the real distance. A program that shows a replay must not read it. `state.timeline` gives the distance known at each lap.
- **Corrections after the race.** The archive holds final lap times. It does not say when each value was first published or changed.
- **The order of the work** is shown by local commits only. Nobody outside can verify their times.

# Independent audit

By the agent `audit`, 26 December 2026. Method, evidence and all findings: [AUDIT_V7.md](AUDIT_V7.md).

**The race forecasts are clean. The strategy pages are not.** The author's statement "No other leak found" holds for what it covers: inputs, models and published forecasts. It does not cover `/plan` and `/strategy`.

How it was tested: a second archive with another future, 15 laps in five races, among them three with a red flag and two that were shorter than planned. The real server answered for the same lap from both archives.

| Part | Result |
|---|---|
| Race forecast, its explanation, order, timeline, messages, replay, stream | no difference |
| Forecast of a stop | the forecast itself does not change. Which set is on the car does, see the next row |
| Pit plan and strategy | **high.** The leader's lap is taken for the car's own. In 51% of the car-laps of 2025 and 2026 the pace takes in an unfinished lap. In 333 of 52,316 a tyre set is named before the stop |
| Tyre age in `/races/{s}/{r}` | the same fault. The replay page does not use this field |
| Circuit page | medium. A stop is marked up to a lap early |
| Mid-race simulator | low. It uses the median lap of the whole race |
| Titles, fingerprint | no difference in what the app shows |
| Whole-race simulator | no difference in three cases |

The test `test_the_future_cannot_change_the_plan` could not see the fault, because it does not rewrite the pace query or the tyre sets.

## Second look

26 December 2026, after the repairs. **The strategy pages are clean now.** All 53,249 car-laps of 2025 and 2026 were compared with the times in the archive: no tyre set, no lap time, no tyre age and no pit mark is early. 20 changed futures in nine races leave forecasts, plans, strategy, replay and both simulators as they were. Still different: the gaps of the circuit page, which are declared there, and the old championship simulation of 2023, which that season trained. One low point is left: the circuit page calls a car "out" up to a lap early (A15 in [AUDIT_V7.md](AUDIT_V7.md)).
