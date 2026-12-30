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

Everything above was committed before the first score (fc01179). Everything below came later.

## What happens in a simulated race

1. **Start.** Gaps after lap 1 grow by the measured step per grid place, with a measured spread. Some cars lose more than 12 s.
2. **Pace.** A line in grid place and form, plus an error that lasts the whole race, plus lap noise.
3. **Fuel and track** make every car quicker by the same share each lap. They change race time, not the order.
4. **Tyres** lose pace in a straight line. The rate of the day varies around what was known before the race. Compounds differ only where earlier races had tyre records.
5. **Stops of the field.** Each simulated race takes the stop laps of one real earlier race, so a one-stop race and a two-stop race both exist. Stop times are real ones. A caution can bring a car in, which replaces its next planned stop.
6. **Traffic.** A car that reaches the one ahead gets past with a fitted chance that depends on pace and circuit, or stays behind.
7. **Cautions.** They come on their own or with a retirement. Behind a safety car gaps hold for two laps and then collapse, as measured. A virtual one keeps them. A red flag closes the field and allows free tyres.
8. **The end.** The flag, the two-hour limit, or a race stopped for good. Then fewer points are paid.
9. **Weather**, only when asked for: dry, wet or heavy, changing on given laps.

The parameters, each with its label, are in `reports/twin_v7.json` and in the answer of the endpoint. **Assumed, not fitted:** the cost of the wrong tyre in rain, how fast teams react to rain, the shares of starting tyres, the chance that a red flag ends a race, and twice as many cautions and retirements in rain. The table of reduced points is written from memory, because the network is closed.

**Left out:** the physics of `pitwall/engineering`. That model drives one car on an empty track with assumed heat and wear numbers. It would add assumptions here and no measured information.

## Scores

The rule took the measured pace error (1 times) and doubled passing odds. Both lie at the edge of what the plan allowed. Lower is better, differences with 95% intervals.

| Races | Win log loss: simulator, grid only, grid and form | Against grid only | Against grid and form |
|---|---|---|---|
| 2023 and 2024, 34 races, used to choose | 1.358, 1.747, 1.465 | -0.390 (-0.635 to -0.168) | -0.107 (-0.231 to +0.065) |
| 2025, 24 races, development | 1.108, 1.172, 1.391 | -0.063 (-0.313 to +0.166) | -0.283 (-0.340 to -0.225) |
| 2026, 23 races, development | 1.389, 1.325, 1.600 | +0.064 (-0.209 to +0.283) | -0.211 (-0.340 to -0.008) |

| Races | Podium log loss against grid only | Order error in places: simulator, grid, grid and form |
|---|---|---|
| 2023 and 2024 | -0.028 (-0.049 to -0.007) | 3.01, 3.17, 2.86 |
| 2025 | -0.004 (-0.028 to +0.021) | 3.26, 3.34, 3.12 |
| 2026 | -0.009 (-0.029 to +0.009) | 3.28, 3.34, 3.09 |

- **In 2025 and 2026 the simulator is not measurably better than looking at the grid.** It was in the races that chose its settings, which proves little.
- **The order is predicted worse than by grid and form**, by 0.14 places in 2025 (0.07 to 0.21) and 0.20 in 2026 (0.12 to 0.27).

| Average per race: seen, simulated, miss (95% CI), share inside the 80% interval | 2023 and 2024 | 2025 | 2026 |
|---|---|---|---|
| Stops per car | 1.54, 1.74, +0.20 (-0.02 to +0.42), 76% | 1.26, 1.66, **+0.40 (+0.22 to +0.61)**, 71% | 1.53, 1.55, +0.02 (-0.19 to +0.24), 78% |
| Retirements | 2.4, 2.4, +0.05 (-0.50 to +0.59), 82% | 2.1, 2.3, +0.20 (-0.43 to +0.80), 83% | 4.0, 2.7, **-1.25 (-1.92 to -0.62)**, 87% |
| Slow laps | 4.8, 3.8, -1.0 (-3.7 to +1.2), 82% | 5.3, 4.3, -1.0 (-3.8 to +1.3), 83% | 6.8, 4.5, **-2.4 (-5.0 to -0.2)**, 91% |
| Overtakes | 34, 43, **+8.6 (+3.4 to +13.6)**, 82% | 29, 45, **+16.5 (+11.5 to +21.5)**, 58% | 48, 50, +2.6 (-12.4 to +15.3), 57% |
| Winning margin, s | 8.5, 12.5, **+4.0 (+1.8 to +6.0)**, 91% | 8.1, 11.9, **+3.8 (+0.6 to +6.7)**, 83% | 7.5, 11.4, **+3.9 (+0.5 to +6.8)**, 83% |

Bold: the criterion failed. The final place of a car lay inside its 80% interval in 90%, 88% and 90% of cases.

**The luck of the draw is large.** The independent auditor ran five seeds: the win log loss of 2026 lies between 1.360 and 1.445. The choice of doubled passing odds rests on a difference of 0.013, so it is not certain. That the simulator is not measurably better than the grid holds for every seed.

### Where it is wrong

- **Overtakes at Monaco: 44, 31 and 34 simulated, 3, 18 and 7 real** (2024 to 2026). The circuit factor is too weak and the doubled odds make it worse. Do not use it for questions about passing there.
- **Too many overtakes in general and too large winning margins.** Real leaders save their car. The simulated one always drives at its pace.
- **2026 retirements and cautions are too few.** New cars broke more often than the past suggested.
- **2025 stops are too many.** Teams stopped less than in 2023 and 2024.
- Slow laps include heavy rain, so some of the "cautions" were weather.

### One repair after seeing a score

At first a stop under caution replaced a planned stop only if that was due within a quarter of the distance. That gave 1.77 stops against 1.54 on 2023 and 2024, and the criterion failed (+0.23, +0.01 to +0.45). It now always replaces the next one. Win log loss changed from 1.367 to 1.358, 1.111 to 1.108 and 1.391 to 1.389. Both sets of numbers are in the report. The two settings were not chosen again.

## Sensitivity

Seven races of 2024, 1,000 runs each, the same luck. One parameter changed at a time.

| Change | Pole wins | Distance from grid place | Winning margin | Overtakes |
|---|---|---|---|---|
| as fitted | 48% | 2.12 | 13.2 s | 41 |
| pace error doubled | 33% | 2.54 | 16.8 s | 46 |
| pace error halved | 58% | 1.99 | 12.8 s | 39 |
| lap noise doubled | 47% | 2.15 | 14.3 s | 50 |
| wear doubled | 46% | 2.21 | 13.6 s | 57 |
| passing odds doubled | 49% | 2.13 | 12.9 s | 47 |
| passing odds halved | 47% | 2.12 | 13.5 s | 34 |
| stop 5 s dearer | 47% | 2.13 | 13.2 s | 41 |
| no cautions | 49% | 2.06 | 16.7 s | 38 |
| cautions doubled | 47% | 2.17 | 10.7 s | 43 |
| retirements doubled | 44% | 2.74 | 12.5 s | 37 |
| calm start | 53% | 2.01 | 13.4 s | 36 |

The lasting pace error matters most for who wins. The wear rate and lap noise decide how much passing there is. The cost of a stop hardly matters, because everybody pays it.

## Length, speed and memory

- 44, 50, 58, 60, 70, 71, 72, 78, 90, 100 and 150 laps, 1,000 races each, with 20 or 22 cars: **every race ran its full distance.** The two-hour limit is off in this test, because 150 laps take longer than two hours.
- A race stopped after lap 51 of 78 ends on lap 51 and the winner gets 19 points. With 100 s laps the two-hour limit ends 78-lap races between lap 61 and 73.
- With all rules on, 99.6% of 10,000 Monaco races go 78 laps. 0.35% are stopped for good and 0.02% run into the time limit.
- 22 cars, 78 laps, one core of the shared machine: 100 races in 0.1 s, 1,000 in 0.4 to 0.6 s, 10,000 in 5 to 7 s. Peak memory of the process 385 MB, nearly all of it the archive.

## What a race does to the title

`pitwall/sim/title.py` takes the points of the simulated race and lets `season.py` play the rest. Example, before Singapore 2025: Piastri has 72%. If he wins it becomes 83%, second or third 75%, fourth to tenth 65%, without points 56%. Norris goes from 27% to 44% with a win. These are chances in a model without sprints. By then results after round 17 were not read.

## Run it again

`python -m pitwall.sim.full_study` runs everything in about 15 minutes. Parts: choose, score, sensitivity, speed, lengths, title, save. Endpoint: `/api/v1/simulator/whole/{season}/{round}?weather=1:dry,20:wet&stop_after=&code=&stops=&seed=`. Page part: `web/src/twin.tsx`, exports `TwinView`.
