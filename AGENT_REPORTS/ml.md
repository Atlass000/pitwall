# Agent report: machine learning (roles 04, 05, 06, 07)

Branch `v7-ml`. Details: [model comparison](../docs/MODEL_COMPARISON_REPORT.md), [hardware](../docs/GPU_BENCHMARK_REPORT.md), [leakage](../docs/DATA_LEAKAGE_AUDIT.md), [plan](../docs/PROTOCOL_V7_MODELS.md). 2025 and 2026 are used test seasons, so all V7 scores on them are development.

## Results

1. **V6 reproduced.** Stored models: exact. Retrained: largest difference 7.2e-07.
2. **No new model.** 14 families with three settings each. None passes the rule committed before the runs. The V6 network stays.
3. **Late in the race the network is worse than the simple baseline**: +0.110 on the last forecast in 2025, +0.231 in 2026. The single temperature makes it too careful. The best repair is not proven on the folds, so it is not offered.
4. **A small leak in V6**: 37 of 5,506 snapshots depend on a later row. Largest effect on a win chance 0.063, on a season's score 0.00006. Repaired in the option `rule="v7"`, default unchanged.
5. **Running cars**: the same option removes the zero chance of cars that are late on lap 1. It passed its rule and waits for a decision.
6. **Streaming** equals the full pass up to 150 laps and 26 cars. The state can be saved, restored in another process, and is dropped when the race changes.
7. **Training on a card is BLOCKED here.** The processor path is tested.

## Mistakes and changes on the way

- The first leakage tests failed because my changed future contradicted the past (retired cars got an end for their last lap; wrong start times in the archive were taken literally). The tests were corrected. The remaining difference was the real fault in point 4.
- The plan was extended once, for that fault, before any score of its section existed. It is marked in the plan.
- The stage benchmark would have shown the calibration that had not passed. Corrected before 2025 and 2026 were scored.

## To wire the page part

- `pitwall/api.py`: add `routes_models` to the import of the route modules and `app.include_router(routes_models.router)` before the static files are mounted.
- `web/src/main.tsx`: `import { PhasesView } from './phases'`, an entry `phases: 'Forecast by stage'` in `VIEWS`, `'phases'` after `'models'` in the Evidence area, and `{view === 'phases' && <PhasesView />}`.

## For the orchestrator to decide

- Use `rule="v7"` in the app? The frozen weights work with it (win log loss 0.5574 against 0.5579 in 2025, 0.9442 against 0.9445 in 2026). `publish.py` and `api.race_frames` would both have to pass it, and `config.FORECASTS` must go up.
- `TRAIN_MODELS.cmd` should call `python -m pitwall.train --check` first. `SETUP.cmd` probably installs a PyTorch without CUDA on Windows.

## Repeat

Set `PITWALL_STORE`. Then `python -m pitwall.compare report`, `python -m pitwall.phases report`, `python -m pitwall.memory`, `python -m pitwall.train --benchmark`, `python tests/test_leakage.py`.

## Changes outside my files

`tests/conftest.py`: one fixture. New: `tests/test_train.py`, `tests/test_models_page.py`, `pitwall/phases.py`, `pitwall/memory.py`, `reports/memory_v7.json`, `docs/PROTOCOL_V7_MODELS.md`. No new dependency.
