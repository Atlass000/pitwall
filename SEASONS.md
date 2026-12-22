# Pitwall | 2025 and 2026

Extract the ZIP first. Open the Pitwall folder and double-click **START-VALIDATION.cmd** on Windows with Python 3.12 or 3.13. Run the launcher again to choose another option. A terminal alternative is `python validation.py`.

| Choice | What it does | Main output |
|---|---|---|
| 5 | Check the dashboard offline in Edge or Chrome | local/browser-check.json |
| 4 | Refresh both years of GP winners, driver standings and constructor standings from Jolpica using standard Python | local/seasons/STANDINGS.html |
| 3 | Fetch race sessions, check telemetry and run the same eight forecasts separately for each season | local/real_v4/seasons/SEASONS.html |
| 1 | Check the old four-race 2022 pipeline | A single test GP |
| 2 | Reproduce the original 38-race plan | 12 test races from 2024 |

## What comes with the ZIP

The starter table in data/grand_prix_winners.csv has 252 manually entered GP winner codes across 2014 through 2025. The 24 new entries and the 2025 champion summary are unverified. They never enter the FastF1 model. No 2026 results were available locally. No downloaded telemetry, measured model scores or installed Python packages are bundled. The offline dashboard remains a simulation until you import an evaluation.

## Check results first

Option 4 writes six CSVs on a successful run. The HTML lists the last round returned for each championship and compares the 2025 winners to the starter table. Review mismatches and missing rounds. If a request fails, use the status in the current HTML. Older CSVs can remain on disk. Jolpica snapshots are under local/views/jol and raw responses under local/raw. Check both years against the official [2025 results](https://www.formula1.com/en/results/2025/races) and [2026 results](https://www.formula1.com/en/results/2026/races). These are reference links for verification. A standings snapshot describes points through the displayed round. It cannot be used to predict an earlier round.

## Run the model study

Option 3 installs project-local dependencies on first use. Expect a larger download than option 4. The launcher reads both FastF1 schedules, skips testing, ignores race dates that have not passed in UTC and requests Grand Prix race sessions only. The provider supplies round numbers. A calendar entry alone proves neither a completed race nor a published classification.

The study uses 18 races from 2022 for training and eight from 2023 for calibration. It excludes the previous 2024 test subset. Both years use the same training races, initialization, 12 epochs and calibration method. The 2025 report tests later races under the earlier rules. The separate 2026 report measures how forecasts transfer across the regulation change. Changing the model after reviewing a year turns that year into development data.

1. Open local/real_v4/seasons/SEASONS.html and compare coverage.csv with the official race list. A calendar that omits an event can still show every returned race as scored. A failed year does not prevent processing the other. A failed baseline prevents scoring both.
2. Review planned distances in data/season_distances.csv. These are candidate inputs by venue, including aliases. They do not assert a venue hosted a race. Madrid is intentionally blank until the pre-race distance is verified. If an unknown distance is reported, enter the independently confirmed scheduled distance for that location and year, then rerun. The collector retains successfully downloaded extracts under local/real_v4/season_raw. Do not use a shortened finish distance as the pre-race plan.
3. Inspect 2025.csv and 2026.csv in local/real_v4/seasons. Their test rows use observed horizons. For shortened races the classified winner distance must match the last winner crossing. Progress and replay strategy horizons use the original nominal distance. Events with ambiguous winners, missing lap numbers, inconsistent identities or fewer than 50% of driver snapshots carrying usable telemetry are excluded. A provider without winner lap counts cannot confirm a shortened race. Inspect gaps and individual entrant coverage even above the threshold.
4. Follow each year's results link. Compare GRU with RankGridGap using mean log loss, Brier score and the paired interval. A lower log loss is better. Racing laps within one GP are correlated, so the report weights each GP equally. The other forecasts are Rank, TCN, Attention, Graph, Transformer and Blend. A changed grid size can affect losses. Compare each model to its baseline within the same year.
5. In Dashboard.html select **Historical test** and open the desired local/real_v4/reports/<run>/report.json. Select a different report to switch seasons. For a simulated scenario, choose local/real_v4/YYYY_RR.anchors.json. Historical inputs are reconstructed after each leader crossing. The simulation is an estimate and the study evaluates winner probabilities only.

Rerunning option 3 reuses cached extracts. To re-extract target seasons from FastF1 on Windows, run `.validation-env\Scripts\python.exe season_update.py --refresh` in the project folder. FastF1 may still use its own upstream cache. Check the run log under local/ and preserve dated coverage records before refreshing. The latest coverage overview replaces the previous one. Keep raw provider data, caches and personal credentials local.

## Sources and further reading

- [FastF1 schedules and sessions](https://docs.fastf1.dev/fastf1.html)
- [Jolpica API documentation](https://github.com/jolpica/jolpica-f1/tree/main/docs)
- [OpenF1 documentation](https://openf1.org/docs/) for optional session comparisons using the existing collect.py tool
- [FIA Formula One regulations](https://www.fia.com/regulation/category/110)

Check current access terms and field definitions before using or sharing provider data. The build environment could only exercise offline fixtures.
