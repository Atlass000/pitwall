# Race simulator and pit agent

Code: `pitwall/sim/`. Results: `reports/simulator.json`, `reports/pit_agent.json`. Everything it produces is **simulated**.

## What happens on each lap

1. **Pace.** Each car gets a lasting pace, estimated from its recent laps, form and tyre age, plus an error drawn once per race. Lap noise is added every lap.
2. **Tyres.** Pace falls by 0.05% of lap time per lap of tyre age.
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
| 2024 folds | 0.957 | 0.989 | -0.032 (-0.297 to +0.214) |
| 2025 | 0.869 | 0.756 | +0.113 (-0.085 to +0.290) |
| 2026 | 0.950 | 1.064 | -0.114 (-0.346 to +0.100) |

**It neither beats nor loses to the baseline measurably.** It is fit for comparing strategies, not for replacing the neural network as the forecast. All three rows are development scores: 2024 shaped the design, and version 5 had already used 2025 and 2026.

The wear rate is 0.054% of lap time per lap, measured on 2023 and 2024 only. The 2024 row uses 2023 alone. An earlier version borrowed the rate from 2025 and 2026.

**Tried and dropped:** the measured wear curve from [TYRES.md](TYRES.md), which levels off with age. Only about 60% of that effect shows in race pace, because cars in traffic cannot use fresh tyres fully. Even after scaling for that, it scored worse than the straight line: 0.999, 0.911 and 0.993 against 0.957, 0.873 and 0.950.

## The pit agent

Fitted Q iteration. The agent plays races from lap 3, sometimes tries stops at random, and learns the expected finishing place of stopping and of staying out. It sees laps left, tyre age, stops made, caution state, position and the gaps ahead and behind. It then plays the better choice and learns again, three times over.

Average finishing place on 42 starts from races it never trained on, all with the same luck:

| Strategy | Average finish | Against the best fixed stop |
|---|---|---|
| Habits of real teams | 10.59 | +2.20 (+2.06 to +2.33) |
| One stop at mid-race | 8.40 | +0.01 (-0.01 to +0.03) |
| Best fixed stop lap | 8.39 |  |
| Agent | 9.25 | +0.86 (+0.76 to +0.96) |

**The agent lost.** It beats the stopping habits of real teams inside the simulator, but one stop at mid-race, a rule with no learning at all, finishes 0.85 places higher on average. The agent did not beat the best fixed stop in any of the 42 starts. The app therefore shows the agent for comparison and never recommends it.

The table also points to a weakness of the simulator. Real teams would hardly give away two places by habit. The likely reason is that worn tyres get worse faster than the straight-line wear used here, which makes the simulator too kind to long stints and single stops. This has not been tested. Better tyre data comes before a better agent.

## Limits

- Rivals never react to your stop, so an undercut looks safer than it is.
- One wear rate for all tyres and circuits. No compounds, no weather changes.
- Passing chances are the same at every circuit.
- The agent is only as good as the simulator it learned in. Nothing here shows it would help in a real race.
