# Validation protocol

Written and committed before any model was scored on 2025 or 2026. The Git history shows the order.

**Data status.** No model in this repository had been fitted to real races before this study. The V4 checkpoints were trained on simulated races. 2025 and 2026 therefore start as untouched test seasons.

**Task.** One snapshot per completed leader lap, taken 30 s after the leader crosses the line. The snapshot uses only laps completed by then, plus the grid and each driver's previous results. The final lap is excluded. Targets are the official classification: win, podium, top ten, finishing position. Pit target: the car's next lap ends in the pits.

| Period | Role |
|---|---|
| 2023 to 2024, three expanding folds | Model choice and hyperparameters. Fold cuts: train 22, 30, 38 races, validate on the next 8 |
| Out-of-fold 2024 predictions | Temperature calibration and blend membership |
| 2025, 24 races | Test A, same technical era |
| 2026, 23 races | Test B, new technical era |

**Primary comparison.** Win log loss per race against `RankGap`, a conditional logit on running position, gap and laps left. Each race has equal weight. Laps within a race are correlated, so confidence intervals resample whole races (10,000 bootstrap draws).

**Secondary.** Brier score, top-1 accuracy, calibration error, podium and top-ten Brier, finishing-position MAE, and results by race third. Also declared in advance: a refit that adds 2025 before scoring 2026.

**Rules.**
- One frozen scoring run on 2025 and 2026. No changes to features, models or settings after seeing it. Anything changed later must be reported as development on a used test set.
- If no model beats `RankGap` with an interval that excludes zero, the report says so.
- The dashboard's default model is chosen from the 2023 to 2024 folds, not from test results.
