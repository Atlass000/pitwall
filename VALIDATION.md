For the 2025 and 2026 workflows, see [SEASONS.md](SEASONS.md). Options 3 and 4 can run independently of options 1 and 2.

# Pitwall • First historical evaluation on Windows

Extract the whole folder to a short local path, for example C:\Pitwall. Use Python 3.12 or 3.13. The offline simulation works without Python. The historical workflow needs internet access to the package registry and FastF1 data providers on the first run. No Kaggle or OpenF1 credentials are required by this launcher.

1. Double-click START-VALIDATION.cmd. Choose 1. This makes a project-local .validation-env if needed, installs NumPy, pandas and FastF1 with their dependencies and retrieves four 2022 Grands Prix. It trains on Bahrain and Saudi Arabia, calibrates on Australia, and tests on Emilia-Romagna. One training epoch keeps the diagnostic short.
2. The RESULTS.html page should open. Check that Imola has 62 prediction cuts for 63 scheduled laps, that the classified winner is VER, and that coverage is plausible. Verify against the [official results archive](https://www.formula1.com/en/results/2022/races). This checks the workflow only. The 2022 races are part of the larger training set.
3. Before opening the final test, check disk use in local/real_v4 and review examples/chronological.csv against the official calendar. The 38 events are a selected subset. Keep a record of any exclusions or changes and their reasons. Choose 2 in the launcher to reuse cached events and collect the remaining ones. There are 18 training GPs from 2022, eight calibration GPs from 2023 and 12 test GPs from 2024. The study retrains from scratch for 12 epochs. A GPU is optional and unused by this NumPy code.
4. Inspect local/real_v4/reports/<run>/RESULTS.html. The folder also contains report.json for the Historical test tab, predictions.json, race_by_race.csv, package versions and model checkpoints. Select report.json in Dashboard.html under Historical test if you prefer. For help interpreting results, only report.json and race_by_race.csv are needed. Keep all credentials, raw provider data and large caches local.

## Check the dashboard without a data download

Choose 5 in START-VALIDATION.cmd, or run `python check_browser.py`. The check needs a local Edge or Chrome installation and no ML packages. It opens a temporary dashboard copy in a separate headless browser profile. It checks the wide and narrow layouts, navigation, driver changes, chart sizing, the timing tower and the Historical test controls. Read the measured viewport sizes, any errors and each tab name in local/browser-check.json. Device and browser minimum window widths can change the effective size.

The Historical test tab compares imported report entries with the proposed rounds in examples/chronological.csv by season, round and split. A dash means no report is loaded. This screen reads a local file and cannot inspect a download cache or certify the origin of an arbitrary JSON file.

## How to interpret the experiment

The primary question is whether the GRU assigns higher probabilities to the eventual winner than the RankGridGap baseline across unseen races. The latter uses running position, time deficit and starting grid. Its coefficients and neural temperatures are selected on 2023. Rank uses only current order. Lower mean log loss and multiclass Brier are better. Each GP has equal weight. Evaluate all competitors but declare the primary comparison before viewing 2024.

- A negative GRU loss difference means improvement. If its paired 95% interval crosses zero, the evidence is inconclusive. Even if entirely below zero, check that earlier quarters improve and that no one event drives the gain. The bootstrap uses complete races, with 12 test races in the larger run. It excludes training randomness and era changes.
- The GRU confidence table groups snapshots by the probability of the leading model choice. If that choice averages 70% confidence but wins only 45% of the time, it is overconfident. Predictions within a race are correlated. Do not count every snapshot as an independent GP.
- This study measures race-winner forecasts only. Pit timing, title predictions, physics, incident probabilities and the DDQN policy require different evaluations. Matching historical strategy does not establish an optimal intervention.
- After using the 2024 results to change a model, treat that set as development data. Freeze the improved model and reserve a later, untouched season such as 2025 for independent confirmation. Assess 2026 separately because of the regulation change. Record live timestamps and forecast revisions during an authorized shadow weekend before claiming live accuracy.

## Diagnostics

If double-click is unavailable, open a terminal inside the extracted folder and run python validation.py. If you already have FastF1, the following direct commands also work.

    python real_weekends.py data/smoke_plan.csv
    python backtest_v4.py data/smoke_plan.csv --epochs 1

The direct commands generate the JSON report. The launcher additionally generates the HTML and CSV summaries. Each run writes a timestamped log under local/. If a download fails, rerun the same option after connectivity returns. Extracts from completed events are reused. A missing or shortened event, duplicate identity, unexpected distance or coverage below the 50% safety floor should be investigated. Do not silently remove the race to improve metrics. Coverage means the fraction of driver snapshots with measured telemetry summaries. Audit missingness by driver too.

Read research/09_V4_MODELS_AND_TWIN.md for the full model and data contract. The cuts are reconstructed five seconds after the leader's recorded crossing. Historical timestamps and corrections do not prove what was available to a live subscriber. Provider access, the Windows installer and a real GP run could not be verified in the build environment. No real performance results are bundled.
