# Statistics lab: methods and findings

Code: `pitwall/stats/`. Results: `reports/statistics.json`. Run: `python -m pitwall.stats.report`.

These studies describe what happened. None of them is a forecast, and none feeds the race model. Every interval is 95% and resamples whole races, because laps from the same race are not independent. The one exception is the mixed model, whose intervals come from its likelihood.

## 1. How long does a set of tyres last?

A stint that ends at the flag or with a crash does not show how long the tyre could have lasted. It is *censored*. Averaging only the completed stints is biased towards short ones.

The Kaplan-Meier estimate uses both kinds. With $d_i$ stops and $n_i$ cars still on the tyre at age $t_i$:

$$\hat S(t) = \prod_{t_i \le t} \left(1 - \frac{d_i}{n_i}\right)$$

2025 and 2026, 47 races, laps until half of the sets were changed:

| Tyre | Kaplan-Meier median | Median of completed stints only |
|---|---|---|
| Soft | 25 (20 to 29) | 17 |
| Medium | 23 (21 to 25) | 20 |
| Hard | 34 (29 to 38) | 24 |

This is how long teams *chose* to run, not how long the rubber survives. A soft tyre is often fitted near the end, which is why its median exceeds the medium's. In first stints only, the medians are 19, 20 and 31 laps.

A Cox model compares stopping rates, $h(t \mid x) = h_0(t)\,e^{\beta^\top x}$. The hard tyre's rate is 0.58 (0.44 to 0.76) times the medium's. Track temperature shows no effect: 0.99 (0.85 to 1.14) per 10 °C.

## 2. What ends a race early?

A car that crashes can no longer have an engine failure, so causes compete. The Aalen-Johansen estimate gives the share lost to each cause $k$:

$$\hat F_k(t) = \sum_{t_i \le t} \hat S(t_{i-1}) \frac{d_{ki}}{n_i}$$

| Era | Mechanical | Accident |
|---|---|---|
| 1980 to 1988 | 39.5% | 12.1% |
| 1989 to 2005 | 29.3% | 14.9% |
| 2006 to 2013 | 11.8% | 10.3% |
| 2014 to 2021 | 10.7% | 7.1% |
| 2022 to 2025 | 5.8% | 6.8% |
| 2026 | 12.3% | 5.4% |

Mechanical retirements rose by 6.5 points (3.4 to 9.5) in 2026 against 2022 to 2025, the first season of new engine rules.

## 3. Can lap times alone reveal a safety car?

A hidden Markov model assumes unseen states (racing, caution) that persist from lap to lap, each with its own typical pace. It gets no labels. Each race is scored by a model fitted on the other 46.

| Method | F1 score |
|---|---|
| Hidden Markov model, 2 states | 0.61 |
| Hidden Markov model, 4 states, added after seeing the 2-state result | 0.79 |
| One pace threshold, tuned on the official labels | 0.83 |

**The simple threshold is at least as good.** The difference is −0.04 (−0.10 to +0.00). The threshold has seen labels and the hidden Markov model has not, so the latter is only useful where no labels exist.

## 4. Tyre wear with races sharing information

Fitting each race alone is noisy. A mixed model lets each race $r$ depart from a common value by an amount the data must justify:

$$y = X\beta + Z u_r + v_{\text{car}} + \varepsilon,\quad u_r \sim N(0, D)$$

Estimates of race-level wear move towards the average when a race has little data. To judge usefulness, wear was fitted on half the cars in each race and used to predict the other half, in percent of lap time:

| Method | Mean absolute error |
|---|---|
| No wear | 0.553 |
| One average for all races | 0.543 |
| Each race alone | 0.505 |
| Mixed model | 0.503 |

Wear differs by race and is worth modelling. **The mixed model is not measurably better than separate fits**: −0.002 (−0.007 to +0.001). Residuals of neighbouring laps correlate at about 0.5, so the model's own intervals are too narrow.

[TYRES.md](TYRES.md) removes the fuel trend in a better way and finds that wear levels off with age.

## 5. How much is decided on the grid?

Spearman's rank correlation between grid and finish, for classified cars, was 0.69 in 1980 to 1988 and 0.74 to 0.77 in every era since 1989.

Are some circuits harder to pass at? For each of 22 circuits with 8 or more races since 2006, a permutation test shuffles circuits within a season. With 22 tests, one false alarm is expected, so the Benjamini-Hochberg method controls the false discovery rate. **One circuit passed before the correction and none after it.** Final positions mix pace, strategy and luck, so this measure is too blunt to rank circuits. It says nothing against real differences in on-track passing.

## 6. Position and speed from two noisy sensors

GPS gives position and the car gives speed, at different times and with different errors. A Kalman filter predicts the car's motion, then corrects it with each measurement in proportion to its reliability. The Rauch-Tung-Striebel smoother then runs backwards so that every moment uses the whole recording.

The state is position, velocity and acceleration on both axes, plus the error of the GPS clock. The clock term matters: it raised the log likelihood by 2,036. It explains the along-track scatter as about 0.05 s of timing error, and leaves 0.1 m of position noise.

On a **synthetic** track where the truth is known:

| Method | Position error, m | Speed error, m/s | Acceleration error, m/s² |
|---|---|---|---|
| Fused smoother | 0.51 | 0.38 | 1.58 |
| GPS alone | 1.68 | 1.73 | 2.79 |
| Savitzky-Golay | 2.08 | 0.30 | 0.82 |
| Raw, interpolated | 2.69 | 0.44 | 1.69 |

**Fusion wins on position and loses on speed and acceleration.** Use the Savitzky-Golay filter for braking and traction.

On real data, five minutes of the wet 2025 Australian Grand Prix, hidden GPS points were predicted no better with fusion than with GPS alone. The filter's residuals are not white noise for any car, so its stated uncertainty is only approximate. It loses track of car 18, whose numbers should be ignored.
