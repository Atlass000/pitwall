# Strategy agent, role 08

Branch `v7-strategy`. Full results, failures and limits: `docs/STRATEGY_V7.md`. Numbers: `reports/strategy_v7.json`.

## What was built

| File | Purpose |
|---|---|
| `pitwall/horizon.py` | Forecast: stop within 1, 2, 3, 5 and 10 laps, next compound |
| `pitwall/tyres.py` (added part) | How long a set stays on, with censoring |
| `pitwall/undercut.py` | Gain of stopping first, double stack, place after a stop |
| `pitwall/planner.py` | Advice: exact dynamic programming, rules, reasons |
| `pitwall/strategy_study.py` | All scores and `save` for the stored models |
| `pitwall/routes_strategy.py` | `/api/v1/plan/{season}/{round}?lap=&code=` and `/api/v1/plan/report` |
| `web/src/plan.tsx` | Exports `PlanView`, same props as `StrategyView` |
| `tests/test_strategy.py` | 44 to 150 laps, 20 to 26 cars, every lap, brute-force check, no look ahead |

## "Chosen on 2025": what, why, and what follows

Commit d1abc59 says that something was chosen on 2025. That is **the weight of the steadied wear rates** (0, 5 or 20 races, 5 won). Two more choices were made on 2025: the **model for the next compound** and **one life curve instead of one per compound**. All three depend on tyre compounds, and the archive has no tyre records for 2023 and 2024, so the folds could not be used. **Every 2025 score of these three is therefore not a test.** The weight was added after a failed first backtest that had already shown 2026 too, so 2026 is not clean either. Everything else was chosen on 2023 and 2024.

## Results

- **Stop forecast.** Folds: 0.3136 against 0.3307 for the chained table. Better at 1 to 3 laps in both used seasons. Not measurably better at 5 and 10 laps, and not better than chaining the V6 model.
- **Next compound, 2026.** 65% right against 42%.
- **Advice, 2026.** -5.1 s (-10.2 to +0.1) against the teams, costed in hindsight. 2025 and 2026 together: -4.4 s (-7.8 to -1.2), of which 2025 is not a test.
- **Place after a stop, 2026.** Missed by 0.7 places against 3.1.

## What failed

- The advice is not proven better than one stop at half distance: -0.9 s (-3.0 to +0.9).
- The first version of the advice did not beat the teams: +0.4 s (-5.6 to +7.6).
- The exact planner beats the V6 search by only 0.2 s.
- The traffic chance was worse than a fixed share in 2026. It is not shown.
- No double stack model beat zero. Compounds add nothing to the life of a set.
- The gain of stopping first is not certain in 2026: -0.5 s of error (-1.0 to +0.1).

## Repeat

```
export PITWALL_STORE=... PITWALL_THREADS=1
python -m pitwall.strategy_study
python -m pytest -q tests/test_strategy.py
```

The parts were run one by one, and the later code changes to `planner.advise` do not touch the study. The whole study was not run in one go at the end.

Checks: full suite 478 passed, 1 skipped, 8 minutes. After that run I changed the red flag answer and the future test. `tests/test_strategy.py`, ruff, `npm run check`, `npm test` and the Vite build passed on the final code.

## Changes outside my files

- `pitwall/api.py`: two lines, import and `include_router`.
- `models/`: `stop_horizon.pkl` (1.2 MB), `first_stop.pkl` and their lines in `SHA256SUMS`. No new dependency.

## Open

- Wire `PlanView` into `web/src/main.tsx`. I checked the page with a temporary change and took it back. There is no automated browser test for it.
- The test that rewrites the future covers three races, one lap each. The red flag answer was looked at in three real races, but its gain was not scored.
- `/strategy` of V6 is unchanged. It counts tyre age one lap lower than `/plan`.
