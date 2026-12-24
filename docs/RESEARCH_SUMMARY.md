# What the literature means for PITWALL

Ids in brackets refer to [research/library.json](../research/library.json). Our numbers come from [VALIDATION_REPORT.md](VALIDATION_REPORT.md). Log loss: lower is better. 23 of the 40 sources were read as an abstract or in part. Not a systematic review.

## Agreement and disagreement

| Question | Literature | PITWALL |
|---|---|---|
| Does the car outweigh the driver? | About 88% of result variance lies with constructors, 2014-2021 [vankesteren-bergkamp2023]. Same direction since 1979 [bell2016-formula-for-success] | Consistent. Our driver rating cannot separate drivers who never changed team. We have not measured a variance share |
| Is grid position enough before the race? | Qualifying relates to the finish far more than practice does, without a held-out test [weissbock-mills2025-qualifying] | Not with enough history. V5's grid-plus-form model, trained on two seasons, lost to grid alone. V6 trains on eight and beats it on 2014 to 2022 (1.301 against 1.515) |
| Do networks beat simple models? | Trees led on medium tabular data [grinsztajn2022-trees]. One field's gains vanished once leakage was removed [kapoor-narayanan2022-leakage] | Mixed. GRU won 2025 (0.558; linear model 0.664). On 2026 the linear model led it (0.907 against 0.945), and LightGBM led after 2025 was added (0.825) |
| Can a network call the next stop? | Pit AUC 0.64-0.66 against a decision tree at 0.5 [mistry-smith2025-autof1] | Disagrees in practice. Our tyre-age table beat the GRU in all three seasons. Metrics and baselines differ |
| Is tyre wear predictable from lap times? | A state-space model beat ARIMA on one driver in one race [cappello-hoegh2025-tyres] | Pace is, wear is not. The V6 model beats "no change" in 2024, 2025 and 2026, but tyre wear adds nothing measurable over five laps |
| Does calibration survive new rules? | Calibration fitted on old data degrades under shift; model averages cope better [ovadia2019-shift] | Consistent. GRU calibration error was 0.003 in 2024, 0.015 in 2025 and 0.020 in 2026. The 2024 value was fitted on the races it scores |
| How good is a quasi-steady lap? | One study found 2.3 s between quasi-steady and dynamic optimisation [massaro-limebeer2021-review] | Ours is 5-6 s slow. Causes not tested |

## Design choices

**Keep**
- Simple baselines, whole-season tests and race-resampled intervals.
- Log loss with Brier. Both are proper scores [gneiting-raftery2007].
- Listing one-stop plans. For one car, exact optimisation beat a trained agent by about 5 s per race [fieni2025-benchmark].
- The small GRU. A Temporal Fusion Transformer has many more parts, and we have 46 training races.

**Change**
- Separate win, podium and top-ten outputs can contradict each other; about 10% of rows did. Published driver models use one ranking likelihood instead.
- The strategy simulator varies wear, stop time and cautions. Heilmeier and colleagues also vary starts, lap noise, accidents and failures [heilmeier2020-montecarlo].
- Reinforcement learning becomes interesting only with rivals. PPO gained 0.66 places over actual strategies in replays, but those rivals did not react to it [mendez-thraves2026-drl]. Build and check a 20-car simulator first.

**Do not claim**
- A driver fingerprint from telemetry. One study identified drivers with 78.3% accuracy, while its authors note that car pace dominates [taylor-secco2026-driving-styles].
- A change in dirty air since 2022. One preprint found none, but its lap counts are inconsistent [joshi2026-dirty-air].

## Five ideas to test, ranked by expected value

The order is our judgement. Settle every choice on 2023-2024 folds. The next clean test is 2027.

1. **One ranking for all race outputs.** Derive win, podium, top ten and finish from the network's existing ranking output.
   *Pass:* contradictions fall to zero, podium Brier drops below the GRU's 0.056 on 2024, and log loss rises by no more than 0.01.
   *Why first:* the ranking output and sampler exist already.

2. **Calibration that updates during a season.** Compare a frozen temperature with one refitted after each race on earlier races only, for the GRU and the blend, with three and ten seeds.
   *Pass:* lower log loss than the frozen version on 2024 blocks fitted without the scored races (GRU 0.962), with a race-resampled interval below zero.
   *Risk:* too few races early in the year, so shrink towards last season's temperature.

3. **Pit hazard built on the tyre-age table.** Use the table as the baseline of a discrete-time hazard [gensheimer2018-nnet-survival], then add a few regularised terms: gap behind, stops made, rival stops in the last two laps.
   *Pass:* below 0.1398 on 2024 folds.
   *Note:* compound must wait until 2023-2024 tyre data are collected.

4. **Evolving car and driver strength before the race.** V6 already beats grid alone with form averages, so this now has to beat that model. Fit random walks for constructor and driver with a Plackett-Luce likelihood and grid as an input [lindner2026-state-space].
   *Pass:* better pre-race log loss than the V6 blend. 2014 to 2022 has been scored, so the next clean test is 2027.
   *Risk:* that paper found top finishes predicted too rarely, and new rules reset car strength. Widen constructor steps at a rules change.

5. **State-space tyre pace.** Hidden pace that resets at each stop, heavy-tailed errors and terms for traffic and cautions.
   *Pass:* lower five-lap error than "no change", reported per race with CRPS.
   *Constraint:* our tyre data cover 2025-2026 only, so collect 2023-2024 first.

## Gaps in this review

- We found no study that scores live win probabilities by log loss on whole unseen seasons. Only one search looked for outcome prediction, so one may exist.
- Tyre energy forecasts rest on private Mercedes telemetry [todd2025-tyre-energy] and cannot be repeated from public feeds.
- Not opened: Plackett (1975), Pacejka's original papers, Perantoni and Limebeer on F1 optimal control, and any CFD study of a wing in ground effect.
