# Model cards

Scores are in [VALIDATION_REPORT.md](VALIDATION_REPORT.md).

## Race outcome network (`GRU`, dashboard default)
- **Input.** 23 features per car after each leader lap: position, gaps, grid, race progress, pace against the field, stops, tyre age, recent form, caution flag. Full list: `FEATURES` in `pitwall/features.py`. No driver, team or season identity.
- **Model.** Shared 32-unit GRU per car, one attention layer across the field, five outputs. Three seeds averaged. Temperature scaled on 2024 folds.
- **Training.** 46 races, 2023 and 2024. AdamW, 8 epochs.
- **Use.** Reviewing races. Not for betting.
- **Weak points.** Only 46 training races, and Red Bull won 30 of them. Weaker on 2026 than 2025. It cannot see tyre compound, weather, penalties under review or later disqualification. Win, podium and top-ten outputs are separate heads. About 10% of rows had a podium chance below the win chance, by up to 28 points. The dashboard raises podium to at least win, and top ten to at least podium. Reported scores use the raw outputs.

## Baselines and alternatives
`Grid`, `Leader`, `RankGap` (position, gap, laps left), `CLogit` (all features, linear), `GBM` (LightGBM), `Blend` (mean of CLogit, GBM and GRU).

## Next-lap pit model
250 small boosted trees on tyre age, race stage, caution state, gaps, stops made, and whether the car ahead, the car behind, the team-mate or much of the field has just stopped. It scored 0.1317 against 0.1398 for a tyre-age table on the 2024 folds, better in 23 of 24 races, so the dashboard uses it. On 2025 and 2026, which version 5 had already scored, it was better by 0.006 in both. It cannot see compounds or weather.

The table itself still drives rivals in the simulator, where the richer inputs are not available.

## Winner and retirement before the start
Mean of a Plackett-Luce order model, CatBoost and extra trees for the winner. Logistic regression for retirement. Trained on the eight previous seasons of F1DB results. Plan and scores: [PROTOCOL_V6.md](PROTOCOL_V6.md), [VALIDATION_REPORT.md](VALIDATION_REPORT.md). Weak points: retirement forecasts barely separate cars, and a new team starts from an average.

## Race simulator and pit agent
See [SIMULATOR.md](SIMULATOR.md).

## Tyre wear
Robust regression per race: driver, lap trend, compound offset, wear per lap. Weakly pooled across the season. Fuel and track evolution share the trend. Used by the strategy planner. Short-term pace has its own model, and wear by age is measured separately: see [TYRES.md](TYRES.md).

## Strategy simulation
Scores every one-stop and a grid of two-stop plans, then compares the best seven over 1,500 random draws of wear, stop time and cautions. One car only: no traffic, no rivals reacting. Dry tyres only. Inputs come from earlier races only, so the 2025 opener has no advice.

## Championship simulation
Recent form through a Plackett-Luce model, plus a season-long random error and retirements. Grand Prix points only. A driver absent for up to three rounds is assumed to return.

## Driver rating
Ridge regression of clean-lap pace on driver and car-season. Drivers who never changed team are hard to separate from their car, and the errors shown do not fully cover that.

## New in version 7

2025 and 2026 are used seasons, so scores on them are development work.

### Stop within 1 to 10 laps (`stop_horizon.pkl`)
Boosted trees, one model per horizon, from the same inputs as the next-lap pit model. Trained on 2023 and 2024. Mean log loss 0.314 against 0.331 for a tyre-age table on the folds. In 2025 and 2026 the gain at five laps is 0.007 and 0.011, and both intervals include zero. It forecasts what teams do and is no advice. It sees no weather. Details: [STRATEGY_V7.md](STRATEGY_V7.md).

### Gain of stopping first (`first_stop.pkl`)
A robust line in the laps between two stops, from 2023 and 2024. Mean error 6.1 s on the folds, 3.4 s in 2025 and 4.5 s in 2026. For 2026 the interval against "no gain" includes zero.

### Next compound and tyre life
Counts by present compound and laps left, and a curve of how long teams keep a set. Only 2025 and 2026 have tyre records, so the choice was made on 2025. The life curve says when teams change a set, not when it fails.

### Pit plan
Dynamic programming over lap, compound and tyre age with the rules of each race, a pit loss per circuit and random cautions. One car, dry tyres, no reaction of rivals. Not shown to beat one stop at half distance.

### Driver fingerprint
18 numbers per car and race from lap and sector times, with linear discriminant analysis on the difference to the team-mate. Use it to look at a season. Do not use it to rank drivers or to say how somebody drives. Details: [DRIVER_FINGERPRINT.md](DRIVER_FINGERPRINT.md).

### Title forecast since 1958
The points-gap rule is the default, the season simulation is a candidate. Details: [CHAMPIONSHIP.md](CHAMPIONSHIP.md).

### Race networks that were tried
Fourteen model types on the same races, none in use: [MODEL_COMPARISON_REPORT.md](MODEL_COMPARISON_REPORT.md). Networks from `python -m pitwall.train` stay in `local/train`.

## Forecast before a race, four stages (7.2)
Linear order models, one for each stage, averaged over drawn grids and drawn retirements. Fitted to the eight seasons before the race when it is asked, so there is no weights file. Inputs: form, team form, pace in practice and qualifying, circuit, grid. Used for races that have not started. Choices on 2004 to 2013, reported on 2014 to 2026, which are used seasons. Weak in the first three rounds. News move the grid or the entry list by fixed rules and are not learned. Details: [PROTOCOL_V72.md](PROTOCOL_V72.md).
