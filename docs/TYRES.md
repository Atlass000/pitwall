# Tyre model

Code: `pitwall/tyres.py`. Results: `reports/tyre_model_v6.json`. Run: `python -m pitwall.tyres`, two minutes.

## The idea

Lap times mix three things: tyres wear, fuel burns off and the track changes. A single car cannot separate them. Two cars **on the same lap with tyres of different age** can, because fuel load and track are nearly the same for both. So every lap time is compared with the other cars on that lap and with the same car on other laps:

$$y_{car,lap} = a_{car} + b_{lap} + f(age) + \varepsilon$$

This needs tyre age but no compound, so it also works for 2023 and 2024.

## Tyres lose pace early, then level off

Pace lost against a new set, percent of lap time, with 95% intervals from resampling races:

| Tyre age, laps | 2023 and 2024 | 2025 | 2026 |
|---|---|---|---|
| 8 | 0.55 (0.45 to 0.68) | 0.58 (0.43 to 0.76) | 0.62 (0.49 to 0.78) |
| 12 | 0.86 (0.72 to 1.00) | 0.89 (0.69 to 1.09) | 0.92 (0.73 to 1.09) |
| 22 | 1.36 (1.18 to 1.54) | 1.26 (1.00 to 1.52) | 1.21 (0.92 to 1.41) |
| 32 | 1.57 (1.38 to 1.75) | 1.53 (1.24 to 1.84) | 1.50 (1.19 to 1.74) |
| 40 or more | 1.95 (1.72 to 2.26) | 1.67 (1.36 to 2.19) | 1.92 (1.56 to 2.24) |

About 0.08% per lap over the first ten laps, and about 0.03% per lap after the twentieth. **An earlier version of docs/SIMULATOR.md guessed the opposite, that wear speeds up. That guess was wrong.**

Is it an illusion, because only healthy sets are run long? Partly possible, so it was checked: using only stints of 25 laps or more, where the same sets are followed all the way, the curve still flattens. A sudden collapse at the very end of a set's life would stay hidden, because the driver pits.

## Does it predict anything?

**The gain from a stop.** Average miss in percent of lap time, curves from earlier seasons only:

| Season | Stops | Curve | Straight line | Same gain for all | Curve against line |
|---|---|---|---|---|---|
| 2024 | 497 | 0.838 | 0.934 | 0.802 | -0.096 (-0.145 to -0.044) |
| 2025 | 485 | 0.860 | 0.916 | 0.844 | -0.056 (-0.100 to -0.011) |
| 2026 | 502 | 0.823 | 0.857 | 0.860 | -0.034 (-0.092 to +0.025) |

The curve beats a straight line in 2024 and 2025, and not reliably in 2026. **It does not beat assuming that every stop gains the same.**

**Pace three to five laps ahead.** Version 5 lost this test to "no change".

| Season | Model | No change | Difference | What wear adds |
|---|---|---|---|---|
| 2024 | 0.761 | 0.772 | -0.012 (-0.019 to -0.005) | -0.000 (-0.001 to +0.000) |
| 2025 | 0.729 | 0.745 | -0.016 (-0.021 to -0.011) | +0.000 (-0.001 to +0.001) |
| 2026 | 0.680 | 0.698 | -0.017 (-0.024 to -0.011) | -0.000 (-0.002 to +0.001) |

The new model wins in all three seasons. It works because a car that is briefly quick or slow returns to its usual pace. **Wear itself adds nothing measurable.**

2024 was scored by a model trained on 2023. 2025 and 2026 had already been used by version 5, so these are development scores.

## What changed in the app, and what did not

- The strategy planner no longer adds an assumed extra penalty after 30 laps. The data does not support it.
- The planner keeps a straight line per race. On held-out cars the curve was no better: +0.002 (-0.002 to +0.007) in 2025 and -0.001 (-0.007 to +0.006) in 2026.
- The simulator keeps a straight line too, now measured on 2023 and 2024 only. See [SIMULATOR.md](SIMULATOR.md).

## Limits

- One curve for all circuits and compounds. Compounds for 2023 and 2024 are not in the archive.
- A car on new tyres often also has clean air. That is part of the measured effect.
- Used sets count as new, because their earlier laps are unknown before 2025.
