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
