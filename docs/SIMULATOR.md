# Race simulator and pit agent

Code: `pitwall/sim/`. Results: `reports/simulator.json`, `reports/pit_agent.json`. Everything it produces is **simulated**.

## What happens on each lap

1. **Pace.** Each car gets a lasting pace, estimated from its recent laps, form and tyre age, plus an error drawn once per race. Lap noise is added every lap.
2. **Tyres.** Pace falls by 0.054% of lap time per lap of tyre age.
3. **Stops.** Rivals stop with the frequency of real teams at that tyre age, race stage and caution state. A car without a stop is brought in before the end, because two dry compounds are required.
4. **Traffic.** A car that catches the one ahead passes with a fitted probability or is held half a second behind.
5. **Cautions and retirements** arrive at their observed rates. Under a caution nobody passes, the field closes up and a stop costs less.

## What was measured, from 2023 and 2024

| Quantity | Value |
|---|---|
| Chance per lap to pass a car of equal pace within 1.5 s | 11%, from 13,787 cases |
| The same when 0.5% faster | 19% |
| Lasting error of the pace estimate | 0.32% of lap time |
| Lap-to-lap noise | 0.35% of lap time |
| Cost of a stop, green and under caution | 23.2 s and 16.6 s |
| Laps that start a caution | 1 in 58 |

The lasting pace error counts only what two separate ten-lap windows have in common. An earlier version used the whole error of one window and was far too uncertain about the race.

## Does it match real races?

Win chances from real mid-race states, log loss, lower is better. The baseline uses position, gap and laps left.

| Races | Simulator | Baseline | Difference (95% CI) |
|---|---|---|---|
| 2024 folds | 0.957 | 0.989 | -0.032 (-0.301 to +0.216) |
| 2025 | 0.873 | 0.756 | +0.117 (-0.081 to +0.295) |
| 2026 | 0.950 | 1.064 | -0.114 (-0.345 to +0.099) |

**It neither beats nor loses to the baseline measurably.** It is fit for comparing strategies, not for replacing the neural network as the forecast. All three rows are development scores: 2024 shaped the design, and version 5 had already used 2025 and 2026.

The wear rate is 0.054% of lap time per lap, measured on 2023 and 2024 only. The 2024 row uses 2023 alone. An earlier version borrowed the rate from 2025 and 2026.

**Tried and dropped:** the measured wear curve from [TYRES.md](TYRES.md), which levels off with age. Only about 60% of that effect shows in race pace, because cars in traffic cannot use fresh tyres fully. Even after scaling for that, it scored worse than the straight line: 0.999, 0.911 and 0.993 against 0.957, 0.873 and 0.950.

## The pit agent

Fitted Q iteration. The agent plays races from lap 3, sometimes tries stops at random, and learns the expected finishing place of stopping and of staying out. It sees laps left, tyre age, stops made, caution state, position and the gaps ahead and behind. It then plays the better choice and learns again, three times over.

Average finishing place on 42 starts from 14 races of 2024 that the agent never trained on, all with the same luck. Intervals resample races. Those circuits did appear in its training races, and the simulator itself was fitted on all races of 2023 and 2024. So this tests the agent inside the simulator, not the simulator:

| Strategy | Average finish | Against the best fixed stop |
|---|---|---|
| Habits of real teams | 10.60 | +2.16 (+2.03 to +2.27) |
| One stop at mid-race | 8.44 | -0.01 (-0.02 to +0.01) |
| Best fixed stop lap | 8.45 |  |
| Agent | 9.33 | +0.88 (+0.80 to +0.97) |

**The agent lost.** One stop at mid-race, a rule with no learning at all, finishes 0.89 places higher on average. The agent did not beat the best fixed stop in any of the 42 starts. The app therefore shows it for comparison and never recommends it.

**Why every plan beats the usual habits.** Rivals in the simulator stop on laps drawn at random with realistic frequency. That gives the right number of stops on average, 1.9 against 1.7 in the real test races, but poor timing: 24% make three stops or more, against 11% in reality. Real teams are better than this, so the simulator flatters any plan that is compared with them. An earlier version of this page blamed tyre wear. That was wrong.

## Limits

- Rivals never react to your stop and time their own stops at random, so any plan looks better than it is.
- One wear rate for all tyres and circuits. No compounds, no weather changes.
- Passing chances are the same at every circuit.
- The agent is only as good as the simulator it learned in. Nothing here shows it would help in a real race.

---

# The whole race, from lights out to the flag (V7)

Code: `pitwall/sim/facts.py`, `full.py`, `full_study.py`. Results: `reports/twin_v7.json`. Everything it produces is **simulated**. It describes a field of generic cars. It is not a model of any team's vehicle.

## Test plan, written before any score was computed

**What is simulated.** A race from the starting grid. Inputs: circuit, scheduled laps, grid order, form of driver and team before the race, planned weather unknown. Nothing from the race itself.

**Walk forward.** Every parameter is fitted on races before the simulated one. Races 13 to 46 of the archive (34 races of 2023 and 2024) choose settings. 2025 (24 races) and 2026 (23 races) are used seasons, so their scores are development scores. The next clean test is 2027.

**Settings that may be chosen on the 34 races, and nothing else:** how much wider the lasting pace error is than measured (1, 1.5 or 2 times), and how much harder or easier passing is than measured (0.5, 1 or 2 times the odds). Rule: lowest mean of win and podium log loss.

**Baselines.** Grid only: how often each grid place won or reached the podium in earlier races, smoothed. Grid and form: the Plackett-Luce model of `season.py`, fitted on earlier races.

| Measure, one number per race | Compared with | Counts as good if |
|---|---|---|
| Win log loss | grid only, grid and form | the 95% interval of the difference from grid only lies below zero |
| Podium log loss, mean over cars | the same | the same |
| Order error: mean distance between expected and official place | grid order, grid and form | the same, against grid order |
| Stops per car, retirements, slow laps, overtakes, winning margin | what happened | the 95% interval of the average miss includes zero |
| The same five, and the place of each car | 80% intervals | they hold the truth in 70% to 90% of cases |

Slow laps are laps on which the whole field was more than 10% slower than on a quick lap. This is the only definition that works in all four seasons. It also catches heavy rain. Overtakes are counted by one function on real and simulated races.

Intervals resample races (`predict.paired`, 95%, no correction for the number of questions). A measure that fails is reported as failed. If a fault is repaired after a score was seen, the report says so and gives both numbers.

**Speed.** 100, 1,000 and 10,000 races of 78 laps and 22 cars, one core: seconds and peak memory.
