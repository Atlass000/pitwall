# Independent audit, 23 December 2026

A separate agent that had not written the code reviewed it with its own scripts.

**Reproduced.** Test log loss for the baseline and network: 0.788 and 0.558 in 2025, 1.066 and 0.945 in 2026, with matching intervals. All 519 downloads, record counts, results and 60 lap times matched the raw files. No path traversal or SQL injection found. 160 prefix checks found no real leak in the race features. Six small differences came up: four were traced to the audit script and two were not fully traced.

| Finding | Outcome |
|---|---|
| After wet tyres, strategy still demanded two dry compounds, and crashed late in races | Fixed, tested |
| Strategy for 2025 used some later races | Fixed: earlier races only. The 2025 opener now returns no advice |
| 2024 scores calibrated on the races they score | Corrected figures added. Dashboard forecasts use earlier blocks only |
| Pit table chosen on test seasons | Disclosed. 2024 folds support the same choice |
| Podium chance below win chance in 10% of rows | Fixed for display |
| Four of five red flags missed | Fixed, tested |
| Title simulation dropped drivers absent from the latest race | Fixed, tested |
| "Laps on tyre" was laps since the last stop | Fixed: recorded tyre age where available |
| Title eligibility ignored sprints | Fixed: allows the maximum possible sprint points |
| Obscure errors for odd input, some valid local host names refused | Fixed |
| Monaco 2025 special tyre rule not modelled (suspected) | Disclosed on the strategy page |
| Local Git times cannot prove no earlier uncommitted test run (suspected) | True of any local history |
