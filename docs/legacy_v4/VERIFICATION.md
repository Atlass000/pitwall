# Verification record

**Historical ML accuracy is unverified.** External providers were unreachable. All bundled ML benchmarks are synthetic. The 38-event list in examples/chronological.csv is the proposed study, with 18 training, 8 calibration and 12 test races. The 2025 and 2026 collections are separate. Their download workflows require an online run. Browser checks validate interface behavior only.

Use START-VALIDATION.cmd option 5 to repeat the browser checks. The build report is browser-check.json and a new run writes local/browser-check.json. A temporary isolated browser profile is created alongside the project when writable and cleaned up after testing.


Build date 22 December 2026. Executed locally with Python 3.12, NumPy 2.5.4 and Node 24.19.0. Optional dependency ranges are not a verified lock file.

| Component | Verification |
|---|---|
| NumPy training | Completed 72 simulated training races × 10 epochs, 14 validation and 20 held-out simulated races. Metrics in data/metrics.json. Separate replay seed 900. |
| V4 networks | Trained and evaluated the graph and causal Transformer models on synthetic races. Checked gradients, symmetry, causal prefixes, saved probabilities and generated outcomes against earlier models. |
| V4 policy and twin | Double DQN trained for 253,440 simulator transitions. 512 paired policy tests. Checked browser/Python action values, 27 full-field runs and fork reproducibility. |
| V4 historical path | Exercise with generated fixtures only. Verified chronology rejection, missing-data separation, changes in roster size, auxiliary label masking, report generation and prefix isolation. Provider access unavailable. |
| Version 3 | Trained twelve track-specific models in simulation. Ran masked telemetry reconstruction on generated traces. Tested grouped SHAP additivity and prefix invariance, replay of saved embeddings, CSV input and order updates. |
| V3 integration | Node checks cover 190 distinct pairings, podium and top-ten mass, queue order, point conservation, title shares, assistant routing, input validation and 18 projection settings. A real loopback HTTP smoke test returned the HTML, all scripts and a simulated standings update. Unlisted files returned 404. |
| Version 2 | TCN and attention models trained on 72 simulated races and calibrated on 14. The comparison includes the original GRU and uses 60 separate simulated races. The policy was trained on 16,000 generated states and evaluated on 720 additional scenarios. |
| Extra checks | Saved-weight replay, risk masks, gradients, field symmetry, temporal causality, Bellman costs, policy reproduction, paired-action symmetry and deterministic browser simulation. All 720 decision scenarios rendered in a minimal DOM. |
| Model logic | Sampled finite-difference gradient tests, consistent probabilities from saved weights, no change under future truncation and entrant permutation. |
| Race data | Rank permutation, probability sums for winner and both titles, pit range and rounded sector totals checked for 44 frames. |
| Archive adapter | Tested on an in-memory nested timing fixture. The extra Archive tab has empty, timing and telemetry render tests. No provider responses were retrieved. |
| Historical starter | 252 unique year-round pairs through 2025. This tests structure only. Hand-entered values require reconciliation. |
| 2025 and 2026 | Offline tests for 20 and 22 cars, season separation, shortened races, date filtering, standings parsing and exclusion reporting. Live provider responses are unverified. |
| Dashboard | Node syntax check and 792 combinations of tab and lap tested with a minimal DOM substitute. Microsoft Edge also loaded all 21 tabs at 1414 and 496 CSS pixels. See browser-check.json for the measured sizes and tab counts. Offline controls, visible panels, page overflow and chart sizing were checked. Race control and Historical test were inspected visually at desktop and 390-pixel widths. Touch devices, screen readers, other browser engines and provider-backed imports remain unverified. |
| Geometry | Four closed part meshes in each configuration checked for paired oriented edges and positive signed volume. No independent CAD, clearance or CFD validation. |
| Energy | Python simulation executed. SoC bounds, storage and brake conservation tested. MATLAB script supplied but not executed. |
| Network | DNS unavailable for provider sites, GitHub, PyPI and Kaggle. No external research pages were fetched. Check current docs, APIs, licensing, season coverage and rule editions. |

Run `python -m unittest -v` and `node check_dashboard.cjs` plus `node check_v3.cjs` and `node check_v4.cjs` from the project root. Open `Dashboard.html` after extracting. The tests check logic, not real-world correctness. No credentials, downloaded proprietary feeds or third-party executable dependencies are bundled.
