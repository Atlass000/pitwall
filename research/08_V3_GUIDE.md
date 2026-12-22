# V3 • Race, strategy, driver, engineering and season tools

Open **Dashboard.html** after extracting the whole ZIP. All original screens remain. V3 adds seven tabs. The running race is fictional. No paid API, secret, remote model or video feed is required. The new models use synthetic data. Network access to OpenF1 and Jolpica was unavailable in the build environment. Treat the external acquisition scripts as unverified until run against a permitted provider response.

## Try the new screens

1. Select **Race forecast** and compare the same leading pair on Meridian, Foundry and Solstice. The risk models respond to the scenario track. The original running order, timings and win model remain fixed. Scroll the pair table to see all 190 unordered pairs with the trailing car designated as chaser.
2. On lap 14 open **Pit planner**. Select cars with a small gap. Set rain to 0%, then 100%. Compare the projected earlier stop, same-lap stop, later stop and no-stop plan. Select a teammate stop and change lane congestion. Check how waiting time in the service box differs from merge delay.
3. Open **Driver lab**. The teammate panel always compares the focus driver with the other member of its team. The learned telemetry panel compares the two selected drivers. Imported telemetry replaces only the latter panel.
4. Open **SHAP**. Step from one lap to another and inspect which groups account for the largest probability changes in percentage points.
5. In **Title scenarios**, move a driver to P1. Choose zero later GPs to see the title outcome if it ended now. Choose four to see the sensitivity to simulated future results. For an offline import choose `examples/standings.json`.
6. In **3D engineering** change the view from Track to Vehicle. Rotate the scene, change elevation, select straight, balanced or corner wing positions, and vary speed. Drag power grows as speed cubed under constant coefficients. The battery model is a separate prescribed lap.
7. In **Race engineer** select cars above the question box. Ask “Why did the forecast change?”, “Can we pass the rival?” or “When should we pit?”. The answer uses the active lap, model output and current scenario settings. Unknown topics trigger an abstention.

## Architecture and model boundaries

| Component | Implementation | Meaning |
|---|---|---|
| Race Prediction AI | race_ai.js, v3_models.py, original deep models | Calibrated synthetic GRU and TCN family, equal mean plus joint finishing draws, and independent conditional risk estimates |
| Strategy AI | strategy_ai.js, policy_lab.py, deep_view.js | Weather and traffic scenarios, queues, first-stop forecasts and a separate imitation experiment |
| Driver Intelligence AI | driver_ai.js, fingerprints.py | Paired laps, masked signal reconstruction and embedding comparison |
| Engineering AI | engineering_ai.js, engineering/ | Explicit physical and geometry models. No neural surrogate trained on real CFD. |
| Championship AI | championship_ai.js, local_board.py, position_bridge.py | Real-time local order ingestion, points and Monte Carlo title scenarios |
| Assistant | engineer.js | Offline multinomial word classifier and grounded response functions. No general-purpose language model or team radio. |

The combined system is modular. The scenario risk model does not inject fictional retirements into the original race. The imported order affects only Title scenarios. The driver embeddings are separate until a chronological experiment proves they improve race forecasts. The race engineer does not answer about imported records. A class name or a mathematical tool alone is not evidence of prediction quality.

### Race probabilities

Each path samples one winner from the precomputed three-model blend. Other entrants receive a perturbed current-order score using relative pace and Gumbel noise that decreases towards the finish. Sorting gives one permutation, exactly three podium positions and ten top-ten spots per path. Win shows the analytical mixture. Podium, top ten and mean position are frequencies or means across 1,800 paths. Small Monte Carlo fluctuations are possible. The leader becomes deterministic at the finish.

The three fictional track profiles differ in passing, incident exposure and mechanical stress. Each has four independently fitted ridge-regularized logistic regressions. Each target uses 36,000 generated training situations and 10,000 separate test situations, totaling 432,000 generated training rows. The Brier reference is the training incidence. These samples are draws from assumed equations, not recorded GPs.

- The passing label comes from three simulated laps of closing speed and conditional pass opportunities. Inputs are time gap, recent pace advantage, rank separation, age advantage, wet and neutral status. The model is directional from trailing car to car ahead. Widely separated cars can fall far outside the training support. All 190 estimates are marginal probabilities. They need not form a simultaneous physically possible sequence.
- The new safety car target uses density of adjacent gaps under 1.5 seconds, opening phase, wet status and recent neutralization. An active safety car is marked active instead of predicting another deployment.
- Mechanical and incident probabilities use limited proxies including normalized track temperature and tyre age. These are invented stress predictors, not diagnostic vehicle telemetry. DNF = 1 − (1−mechanical)(1−incident) assumes independence and omits other retirement modes. Shorter horizons use constant-hazard rescaling. For real data replace the generator with dated, independently classified incidents and a competing-risks validation set. Never infer a real driver's mechanical problem from this screen.

### Pit timing and weather

Every strategy shares 800 weather, pace, merge and service draws, evaluated over at most six laps. Enumerate each possible first stop with S, M, H or I, plus staying out. The rival normally stops on the second future lap. A selected teammate schedule can override that assumption when the rival is the teammate. The rival selects an intermediate on a wet stop and a soft on a dry one. A transition is sampled within the first three future laps, followed by stable conditions. The displayed rain probability is a user-controlled scenario prior. It is independent of external forecasts.

Effective loss includes a fixed lane component, a service draw, warm-up, merge delay and any service-box queue. A first-come first-served queue uses each car's gap and stochastic arrival offset. Team service is serialized. Waiting time is max(0, previous release minus arrival). The merge penalty is the largest overlap with other simulated arrivals. When a teammate arrives first, a close focus car can incur a queue. If the gap is large, two stops on the same lap may have zero queue cost.

“Loss” is mean elapsed time relative to the fastest candidate. “Ahead” is the fraction of paths in which the focus car is ahead of the rival by time at the cutoff. In the few laps remaining, one of the earlier/later alternatives can be unavailable. This is a short-horizon optimization. No mandatory tyre changes, wet-rule exceptions, set inventory, lap debt, post-horizon stop costs or passing constraints are enforced. No action is binding.

### SHAP in this build

`v3_models.py` evaluates all 2⁵ = 32 coalitions of five disjoint input groups in the original GRU, jointly across all cars. Omitted running-order, tyre, pace and grid features are replaced with contemporaneous field averages. Omitted phase and weather use a dry, green start. With everything omitted the drivers are symmetric and each receives 5%. This is an exact single-reference grouped Shapley calculation, implemented directly in NumPy. It is not a Monte Carlo approximation or a call to a third-party package.

For group g, sum v(S ∪ {g})−v(S) over subsets excluding g with weight 1/[5 × choose(4, |S|)]. Evaluate v on winner probability, not on logits. Tests verify the reference plus the five contributions equals the saved GRU prediction for all 860 driver-lap observations. Future truncation preserves earlier values. The engineer compares each group's change against the preceding lap. Correlated inputs and unrealistic counterfactual feature combinations limit causal interpretation. These attributions do not explain the blend.

## Self-supervised driver telemetry

Each completed lap is represented by 128 normalized distance samples with speed, throttle, brake and gear. A shared encoder reads a nine-bin circular patch. The centre and one adjacent bin are blanked after training-set normalization. A 36 → 12 → 4 tanh network reconstructs the four missing centre values. Training needs no driver or race outcome label. Each lap receives a 24-value vector by pooling the mean and standard deviation of hidden values across patches. The comparison score is cosine similarity. Braking and full-throttle percentages are shares of distance samples. Gear shifts are changes between adjacent sampled gears.

Circular windows cross the lap boundary. This is completed-lap retrospective analysis. Do not run it over the unseen end of a lap in a live prediction. Gear and brake use numerical reconstruction error here. A production encoder should also compare categorical or threshold-based objectives. The generated set contains 460 training traces and 20 new traces of the same fictional drivers and route. It tests signal reconstruction, not new-driver generalization.

| Hidden signal | Encoder RMSE | Linear interpolation RMSE |
|---|---:|---:|
| Speed, km/h | 5.405 | 7.490 |
| Throttle, percentage points | 19.670 | 28.687 |
| Binary brake, numeric error | .226 | .340 |
| Gear, numeric error | .283 | .396 |

### Train from permitted real laps

After installing `requirements.txt` as described in README.md, collect earlier practice traces and later qualifying traces. These example commands use the optional FastF1 path and require network access. Check the session, driver coverage and data use terms first. Use the project root for every command.

```powershell
python telemetry.py 2024 1 FP2 VER LEC NOR HAM
python telemetry.py 2024 1 Q VER LEC NOR HAM
python fingerprints.py --train local/telemetry/2024/1/FP2/VER.csv local/telemetry/2024/1/FP2/LEC.csv local/telemetry/2024/1/FP2/NOR.csv local/telemetry/2024/1/FP2/HAM.csv --test local/telemetry/2024/1/Q/VER.csv local/telemetry/2024/1/Q/LEC.csv local/telemetry/2024/1/Q/NOR.csv local/telemetry/2024/1/Q/HAM.csv
```

Choose `local/fingerprints/comparison.json` in **Driver lab**. The local weights go into `local/fingerprints/encoder.npz`. No data is sent to a model service. Identical file hashes are rejected. Use separate dated files and check for duplicate laps across differently formatted sources. Four training traces are a smoke test only. Expand to many earlier sessions, then hold out complete circuits and unfamiliar team combinations. Compare against teammate features, simple PCA and rolling pace. No internet data was actually downloaded in this build.

## Standings updates from a local feed

Open the HTML directly for the offline replay. For continuous local updates run `python local_board.py` and open [the local board](http://127.0.0.1:8787/). Choose **Title scenarios → Watch local feed**. In a second terminal run the following command from the same project directory.

```powershell
python position_bridge.py examples/position.json examples/ledger.csv --seconds 4
```

The sample is fictional. The script writes `local/standings.json` atomically and replaces that derived file on every accepted order. The server exposes only the dashboard, its scripts and the snapshot. The browser polls every two seconds. An unchanged sequence for ten seconds produces a stale warning. A stable race order can also produce this warning. Reset returns to the replay. Stop the server with Ctrl+C.

For a supplied cumulative OpenF1 position array, prepare a verified pre-event ledger with one row per entrant using the example CSV format. Replace the paths in the following example. The file must contain exactly one session.

```powershell
python position_bridge.py local/positions.json local/ledger.csv --follow
```

The adapter watches a local file written by a separate authorized collector. No live API account is configured. It orders events by source time, accepts only complete unique rank permutations and withholds incomplete swaps. Files should be updated atomically. The ledger must include all drivers including retired entries for a complete order. An event with an unknown driver fails explicitly. Timing corrections in an archive are not necessarily known at the original publication time.

The calculator moves the selected driver to a chosen rank and shifts intervening cars. It uses 1,200 shared-randomness future paths to compare driver and team title probabilities. Each future order is sampled using a fixed strength proxy from pre-event points and current rank. Teams inherit the entered driver points. Tied title paths split probability mass. Sprints, transfers, constructor-specific deductions and official countback require a proper points ledger. A local feed offers updating order, not a verified live F1 service.

## 3D and engineering

The browser builds three-dimensional vertices, rotates them by yaw and elevation, projects with perspective and depth-sorts polygon faces into SVG. The original open-wheel car model has four wheels, suspension, chassis and front and rear variable flaps. The circuit is a synthetic elevated loop. Track markers are approximated from time gap divided by a fixed 87-second lap. Track parameter is not actual arc length. The projected geometry is a teaching aid. There is no GPS, licensed racing asset, photogrammetry or validated aerodynamic surface. The separate STL, SCAD and CFD plan remain in engineering/.

The wing panel uses assumed coefficients and physical equations for dynamic pressure, aerodynamic forces and power. The energy panel numerically replays the independent 80-second synthetic cycle from chapter 4. The default 60% braking share yields about 3.41 MJ stored and 2.93 MJ of assistance. Changing wing angle does not alter this independent speed trace.

## Reproduction and limitations

```powershell
python v3_models.py
python fingerprints.py
python -m unittest -v
node check_dashboard.cjs
node check_v3.cjs
```

Run the first two commands only to regenerate bundled synthetic artifacts. Node tests use a minimal DOM. They verify calculations and content, not pixel layout or interactive behavior in a graphical browser. Real data ingestion, real-world performance, native CAD, MATLAB and CFD require separate validation. No external API keys are included.
