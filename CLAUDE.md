# Pitwall V5, read this first

V5 is the real-data platform in `pitwall/`, `web/` and `tests/`. Everything below the line describes the V4 simulated demo. Its guides now live in `docs/legacy_v4/`.

- Start with README.md, PROGRESS.md and docs/VALIDATION_REPORT.md.
- **2025 and 2026 are used test seasons.** They were scored once with frozen settings. Any new model compared on them is development work and must say so. The next clean test is the 2027 season.
- Do not change the default model because of its test score.
- Every number on screen carries one label: measured, estimated, predicted or simulated.
- Features may use only laps finished by the cut. `test_future_laps_cannot_change_a_snapshot` guards this. Extend it when adding inputs.
- Report results per race with intervals that resample races. Keep failed comparisons visible.
- After changes run `ruff check pitwall tests`, `python -m pytest`, `python -m unittest`, `npm run build` in `web`, then `tests/browser_check.py`.
- After changing results or tables run `scripts/make_docs.py`. Track tasks in `scripts/tasks.py`.
- Never commit `local/`. Never rebuild the database from a partial `local/raw`.

Best next steps: run COLLECT.cmd, then add tyre compound and caution state to the race model using 2023 and 2024 folds only.

---

## Verification status

Read docs/legacy_v4/VERIFICATION.md and docs/legacy_v4/VALIDATION.md first. All bundled model accuracy scores are synthetic. The 38-race study in examples/chronological.csv is proposed. The build environment could not reach the telemetry providers. Keep simulated scores and acquired data separate and preserve the report comparison in Historical test. Repeat the browser checks after UI changes with python check_browser.py and inspect any errors.

## Priority for 2025 and 2026

Read SEASONS.md first. Preserve the existing validation options. Verify the 2025 manual starter data against the Jolpica refresh and official results. Check 2026 dates, venue distances, grid changes and classifications before treating the provider list as complete. Run season_results.py for standings and season_update.py in the validation environment for the two independent tests. Report coverage and every exclusion by year. Keep 2025 and 2026 out of fitting, calibration and feature selection. Use the earlier milestones below as background.

# Pitwall project instructions

Goal: build an educational, independent F1 race and championship probability dashboard backed by point-in-time data, reproducible evaluation and separate engineering experiments. The owner wants to learn. Explain both the implementation and the mathematics in plain English.

## Version 4

Start with research/09_V4_MODELS_AND_TWIN.md. Keep all 21 tabs. Existing code includes a trained graph network and Transformer, a Double DQN agent, full-distance simulation and an optional historical backtest. Do not present a plan file or an artificial test fixture as acquired race data. Keep the race twin explicitly labeled as a reduced-order simulation. The fixed tyre rule outscored the DDQN in average time. Preserve the rule as default until independent results justify a change.

Run python -m unittest -v, node check_dashboard.cjs, node check_v3.cjs and node check_v4.cjs. On a networked machine, first validate real_weekends.py against a permitted historical GP. Inspect the cache, check telemetry field availability and compare official and reconstructed classification. Test backtest_v4.py with the smoke plan, then predeclare and audit a larger chronological evaluation. Keep the 2026 regulation shift separate. Report per-race errors, paired uncertainty, exclusions and a strong grid-plus-gap comparator. Model selection must use validation results. The simulated V4 seeds are no longer untouched.

## Version 3

Read research/08_V3_GUIDE.md before editing. Retain these earlier features. The five groups of tools already have working educational implementations in race_ai.js, strategy_ai.js, driver_ai.js, championship_ai.js and engineering_ai.js. engineer.js routes local English questions. v3_models.py computes exact grouped explanations for the GRU and fits synthetic track-specific risk models. fingerprints.py trains the offline masked telemetry encoder. Do not overwrite the bundled models with real data or mix the two domains.

Run python -m unittest -v, node check_dashboard.cjs and node check_v3.cjs from the project root. Validate the real telemetry data contract on a permitted historical weekend, use the existing local position bridge and add a dated source manifest. Evaluate across events before replacing any forecast. Distinguish hypothetical strategy outcomes from observed labels. The local server is optional. Keep it bound to loopback and serve only the allowlisted assets.

## Version 2

Read research/06_DEEP_LEARNING.md and research/07_NEXT_EXPERIMENTS.md. Preserve deep_models.py, train_deep.py, evaluate_deep.py, policy_lab.py, deep_view.js and their tests. Reproduce the simulation benchmark before proposing changes. The 60 simulated test seeds have been inspected and are no longer a locked set for new experiments. Keep a fresh holdout. Do not assume the synthetic policy is valid for a real team. Use templates/experiment.csv and templates/MODEL_CARD.md. The first new learning experiment after M1 should test whether permitted practice telemetry adds to a timing-only real-world baseline.

## Read before editing

1. README.md and VERIFICATION.md for actual status.
2. research/01_SOURCES.md through research/05_LIVE_PLATFORM.md for definitions, unverified links and target design.
3. model.py, simulate.py, build_demo.py and test_lab.py for the runnable demonstration. The static page reads data/replay.js, not an API.
4. collect.py, historical.py, open_analysis.py, telemetry.py, pace.py and kaggle_inventory.py for optional networked paths. These have not been validated against live providers.
5. engineering/ for source CAD, energy balance and solver planning. Never report hypothetical coefficients as solved CFD.

The Archive tab already has a post-session file viewer via export_archive.py and archive.js. Test this path against a real response and extend it into a causal replay during M1. Keep source badges and forecasts separate.

## Invariants

- Keep the offline demo reproducible. Keep simulated, reconstructed historical, verified archive, live and scenario data visibly distinct. Do not remove simulation badges until a separately selected real mode passes tests.
- No future labels, race-end aggregates, final stint lengths, eventual retirements, future weather, later flags or edited standings in earlier features. Use both occurrence and availability timestamps. Record missing receipt times and assumptions. No random lap split. Test race prefix invariance.
- Use one stable entrant axis per session and a shared softmax over eligible cars. Separate the probability of a stop from recommended strategy. Label pit horizon, stop definition, target classification and point system. Allow different grid sizes and substitute drivers.
- Never bundle API credentials or ingest arbitrary Kaggle archives into training. Review licenses and deduplicate. Treat third-party data as untrusted input. Preserve raw source hashes and revisions. Do not buy subscriptions, accept new agreements, publish externally or redistribute media.
- Use small, testable changes. Keep real weights, raw responses and manifests under local/. Do not replace the synthetic checkpoint with a timing-only network. Measure against strong baselines and report negative results. No claimed forecast quality without dated held-out evidence.
- Keep the energy study and wing study separate from team performance features unless a real measurement is available and the feature survives an ablation test.

## Milestones

**M1 • Reproducible archive.** Run offline tests. Locate current official provider documentation. Fetch permitted small samples for 2024 Bahrain. Confirm pagination, field names, units, pit timing and lap coverage. Check event identities against an independent classification. Create a schema fixture with redistribution-safe minimal examples, a coverage report and a chronological replay. Track failed calls explicitly. Connect a new read-only archive view with no synthetic forecasts. Keep an offline fixture if online access fails.

**M2 • Causal forecasts.** Implement live-like cuts, source staleness and event revision tests. Add rank + gap calibrated baseline, ridge pace and pit hazard with proper censoring. Build chronological rolling folds, model cards, paired intervals and reliability plots. Refit the GRU on the identical cuts. Measure whether it earns inclusion.

**M3 • Weekend intelligence.** Ingest practice, qualifying and race signals. Verify tyre-set history, prior long-run form, distance alignment and control-message scope. Build the shared fastest eligible lap viewer, all-driver matrix, adjusted pit service and tyre hazard/compound models. Track event-supported passes separately from raw rank changes.

**M4 • Season and strategy.** Version event rules. Reproduce standings and tie-breaks. Simulate finishing orders including sprint, DNF, reliability and shared team effects. Compare pit plans under paired random scenarios with legal compound constraints. Quantify uncertainty and flag missing inventory.

**M5 • Authorized live operation.** Add server-side feed adapter and snapshot/delta protocol, reconnect and correction tests, lag indicators and synchronized panels. Perform a full private replay plus shadow run before any public deployment. No video redistribution.

**E1/E2 • Independent engineering.** Validate an isolated wing, then paired wings and sensitivity. Recreate geometry in SOLIDWORKS only when available. Reconcile MATLAB energy output with Python, then introduce torque and thermal limits. Preserve evidence for every solver run.

For each milestone produce changed-file list, test commands and exact outcomes, measured data coverage, open problems and the next smallest experiment. Keep a project-local progress log. Avoid a large rewrite before M1 works.
