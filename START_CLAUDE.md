## Historical validation

Run the offline tests and python check_browser.py. No real telemetry could be downloaded during packaging. Treat the 38-race plan as a proposal and benchmark results as synthetic. Review the actual run manifests and coverage before reporting historical accuracy.

## Priority for 2025 and 2026

Read SEASONS.md first. Preserve the existing validation options. Verify the 2025 manual starter data against the Jolpica refresh and official results. Check 2026 dates, venue distances, grid changes and classifications before treating the provider list as complete. Run season_results.py for standings and season_update.py in the validation environment for the two independent tests. Report coverage and every exclusion by year. Keep 2025 and 2026 out of fitting, calibration and feature selection. Use the earlier milestones below as background.

For the Windows validation edition, follow VALIDATION.md first. Keep the 2024 test subset sealed until the study protocol is fixed. Develop using the four-race 2022 plan and 2023 calibration data. Defer the 2024 review below until after the study.

# First message to Claude Code

Open the extracted Pitwall folder as your project. Read CLAUDE.md, README.md, VERIFICATION.md and all nine research chapters, especially research/09_V4_MODELS_AND_TWIN.md. I am learning how to build a race and season forecasting system. Teach me as you implement it.

Start with M1. Run the offline tests and preserve the working synthetic dashboard. Then verify the current OpenF1, Jolpica-F1 and FastF1 documentation and build a point-in-time archive replay of the 2024 Bahrain Grand Prix using permitted historical data. Validate winner, driver mapping, sector times, pit field meanings, stints, control messages and weather. Record coverage, retrieval dates, licensing references, timing assumptions and every mismatch. Use actual receipt times when present. If they are unavailable, mark replay as reconstructed. Add tests showing that a future event cannot change an earlier snapshot.

Extend the existing Archive tab into a point-in-time replay and leave win probabilities blank until a real model is trained and evaluated. Do not use synthetic weights for actual races. Do not download all of Kaggle indiscriminately. Inventory candidates, identify mirrors, document licenses and avoid duplicate labels. Do not buy access, accept new agreements or expose tokens. If access fails, keep working on offline contracts and automated fixtures and describe the exact missing data.

Keep the synthetic data, all 21 tabs and decision policy separate from real predictions. Review V2 through V4, verify real_weekends.py against actual FastF1 coverage, exercise backtest_v4.py with a dated manifest, preserve the fixed policy baseline, test the telemetry encoder on permitted real data and verify the local standings bridge. Run all four test commands in CLAUDE.md. Review the results and define the next real data comparison without tuning against the simulated holdout. Finish with a concise walkthrough of what changed, commands I can run on Windows, test evidence, a sample lap explained from input to screen, limitations and the next experiment. Use the later milestones in CLAUDE.md for continuity.
