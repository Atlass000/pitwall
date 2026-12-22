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

## Next-lap pit table
Smoothed stop rate by tyre age, race fraction and caution state. It beat the network's pit output, so the dashboard uses it.

## Tyre wear
Robust regression per race: driver, lap trend, compound offset, wear per lap. Weakly pooled across the season. Fuel and track evolution share the trend. Fits describe a race but did not predict short-term pace change better than "no change".

## Strategy simulation
Scores every one-stop and a grid of two-stop plans, then compares the best seven over 1,500 random draws of wear, stop time and cautions. One car only: no traffic, no rivals reacting. Dry tyres only. Inputs come from earlier races only, so the 2025 opener has no advice.

## Championship simulation
Recent form through a Plackett-Luce model, plus a season-long random error and retirements. Grand Prix points only. A driver absent for up to three rounds is assumed to return.

## Driver rating
Ridge regression of clean-lap pace on driver and car-season. Drivers who never changed team are hard to separate from their car, and the errors shown do not fully cover that.
