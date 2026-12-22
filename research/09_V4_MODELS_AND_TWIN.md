# V4 • Graphs, temporal attention, Double DQN and race simulation

## What changed

Extract the entire project and open Dashboard.html. All V3 screens are preserved. Use **Network lab**, **Double DQN**, **Race twin** and **Historical test** for the new work. The first three run offline on generated data. The last tab initially has no historical score. A provider connection was unavailable during this build. No synthetic result establishes Formula 1 accuracy.

### A five-minute experiment

1. Choose two drivers on the timing tower and move to lap 14. In Network lab, compare the GRU, graph and Transformer predictions. Step to the safety car and inspect the change. Look at the same car over several ticks.
2. Go to Double DQN and compare its action estimates with the stop forecast on Deep learning. One estimates future reward in a simulator. The other estimates what an opponent might do.
3. In Race twin select **Replay** and **Hold**, with retirements off. The fork begins after the current completed lap. Compare Rule and DDQN with the same seed. Switch to **Custom**, set a later stop and compound, and examine time lost, service queues and tyre age.
4. Select Grid, Shower and a safety-car setting to run a separate 44-lap GP. With Grid the slider changes the inspected lap, while the classification always shows the simulated finish. With Replay it changes the starting state. Hold on the grid means dry. The simulated shower is laps 26–33. Caution windows begin on lap 15 or 30 and last three laps.
5. Read the historical workflow below before importing. You can run the offline tests with NumPy and Node without network access.

## Evidence from simulated GPs

All networks saw training seeds 0–71 and winner temperature calibration seeds 72–85. New comparisons use 60 synthetic races, seeds 2000–2059. The first 43 cuts are scored in each race. The final frame is an outcome and excluded from forecasting. The original neural blend is a fixed equal average of GRU, TCN and same-tick attention. The order baseline fits a slope on the calibration races. Prior models and the two new networks are evaluated on identical inputs. The original V1 and V2 benchmark scores use different races.

| Model | Winner log loss ↓ | Field Brier ↓ | Top-1 over cuts ↑ | GPs with lower log loss than GRU |
|---|---:|---:|---:|---:|
| Rank | 1.2663 | .5757 | 65.81% | 15 |
| GRU | .8974 | .4297 | 69.88% | — |
| TCN | .8786 | .4091 | 71.47% | 31 |
| Same-tick attention | .8778 | .4110 | 71.00% | 27 |
| Three-way blend | .8473 | .4096 | 70.43% | 29 |
| Graph | .8179 | .4082 | 70.39% | 19 |
| Transformer | .8157 | .4005 | 71.55% | 29 |

The gap between the Transformer and graph network is about .0021 in average log loss. The graph model improves heavily on some difficult races and loses to the GRU in 41 of 60. Do not assume consistent dominance. A paired 4,000-resample race bootstrap gives Graph minus GRU −.07955 [−.19466, +.02626] and Transformer minus GRU −.08167 [−.17279, −.00067]. The latter upper bound is close to zero. These are descriptive intervals from one generator and training seed. They omit tuning uncertainty, multiple comparisons and domain shift. No production model has been selected from them. Per-race values, phase summaries and original checkpoints are in `data/v4`.

### Dynamic graph

For each tick, a car is a node with the same 14 features as the GRU. For each observer i create separate directed edges to the car immediately ahead and the one behind. Let d be absolute difference in their observed gaps to the leader in seconds. Each edge weight is .15 + .85 exp(−d/3). An absent neighbor contributes zero.

```text
H0 = tanh(X W + b)
M = concatenate(H, A_front H, A_rear H)
H_next = H + .8 tanh(M W_message + b_message)
p = softmax_over_field(H_final W_score / temperature)
```

There are two message passes and 1,824 trainable weights including biases. Two passes permit interaction up to two links away. Graph edges are rebuilt from the current ordering, never the final classification. This network is instantaneous apart from rolling and cumulative input features. It has no hidden state across laps. Swapping entrant rows with their feature histories must swap predicted probabilities without changing values. The model does not use true track distance, teammate edges or lapped-car logic. A real graph needs a distinct physical-neighbor relation and time-gap relation.

### Causal Transformer

The second model is a compact encoder with two heads of dimension eight, a residual path, layer normalization without learned scale or shift and a 16 → 32 → 16 feed-forward block. Its 2,352 parameters are optimized directly. Each car attends only to its own current and earlier ticks. Normalized progress is the position feature. A lower-triangular mask sets every future attention score to a large negative value before softmax. The output is normalized over entrants at each cut. The network can attend beyond the TCN's 16-lap history.

Both new networks minimize winner negative log likelihood. They use 20 epochs of six-race batches, Adam and global gradient clipping. Temperatures are .95 for Graph and .90 for Transformer. Gradients are implemented in NumPy and checked numerically. Unlike the older multi-task networks, the V4 models do not have a pit head. This comparison changes training objectives as well as architecture. An objective-matched GRU and repeated initialization seeds are needed for a controlled study.

### Deep reinforcement learning

The V2 imitation experiment remains available in Decision lab. The new policy learns from simulated actions and delayed rewards via Double DQN. It never reads the optimizer's preferred action.

- State consists of remaining fraction, set age, four tyre indicators, rain, neutralization, wear factor, weather mismatch and excess over a nominal life threshold.
- Actions are stay out, fit S, M, H or I. Reward is negative incremental lap cost divided by 20. Cost includes tyre effect, mismatched conditions, service and warm-up. Discount .995. No reward is given for predicting the next stop correctly.
- The online network selects the best next action. A slowly updated target network evaluates it. The target is reward + .995 × nonterminal × Q_target(next, argmax Q_online(next)). Terminal rows never bootstrap.
- Network widths are 11, 48, 32 and 5 with ReLU hidden layers. Learning uses 90 groups of 64 episodes, 44 steps each, 253,440 transitions, a 60,000-entry replay buffer, minibatches of 192, clipped Huber gradients and epsilon-greedy exploration. The delayed network moves 2% towards the online weights at each optimization step.
- Reference policy responds to rain, otherwise uses age thresholds and remaining laps. Both strategies get identical exogenous rain, caution, wear and service shocks. A positive time difference is worse for the learned agent.

| Evaluation | GPs | Mean DDQN minus rule | Faster | Mean stops, DDQN / rule |
|---|---:|---:|---:|---:|
| Overall | 512 | +4.74 s | 28.71% | 2.03 / 1.63 |
| Rain occurred | 224 | +3.31 s | 57.59% | 2.70 / 2.44 |
| Dry | 288 | +5.85 s | 6.25% | 1.52 / 1.00 |

**Keep the rule as default.** The agent pits more often on average. It can win more than half the wet cases and still have a worse mean because some losses are large. Review tail failures in `policy_test.csv` before changing the reward. Do not tune against this same test set and present it as fresh. Track performance under unseen tyre costs, caution lengths and weather patterns. There is no real-world training or authority to call actual pit stops.

## The scope of the race twin

The twin is a full-distance, lap-stepped **reduced-order educational prototype**. It can start from a generated grid, synchronize once to the selected replay cut or branch from local historical records. It is not continuously synchronized to a real car or calibrated to team instrumentation.

1. Each entry tracks time, order, lap, tyre, stops, fuel, stored energy and operational status. At each step generate indexed shocks from seed, lap and car index so compared actions use the same random inputs. Weather and safety car transitions are scenario choices.
2. Decide using current conditions. A selected focus policy competes against rule-driven rivals. A custom request schedules a single discretionary stop, with weather changes overriding ordinary waiting and the baseline rule returning after that lap. No set legality or mandatory-compound check is applied.
3. Cars sharing a pit box enter a serial first-come queue. Service demand adds wait, service, lane, warm-up and merge costs. Earlier stops alter subsequent order. The queue uses the previous cut's time gaps as arrival proxies.
4. Sector costs combine baseline pace, fuel mass correction, tyre wear, wet mismatch, traffic, illustrative drag and corner load effects. Each sector stores bounded energy then draws from the battery. Charge is constrained to 0.48–3.68 MJ out of 4 MJ. Fuel decreases more slowly under caution. Caution reduces gaps, and a simplified pass test can hold a chasing car behind a rival.
5. A low-probability synthetic retirement process can remove cars from later laps. Active cars are classified by time, retired cars by completed laps and time. All active entrants step through equal lap numbers. No independent continuous clock, lapping, red flags, penalties or full sporting rules are implemented.
6. The simulator repeats the branch with the fixed rule under the same seed. Its time difference is a **single scenario**, not a confidence interval or causal estimate. Changing the seed tests sensitivity. The DDQN did not train with the other cars or the energy model. Its single-car test score and the full-field comparison answer different questions.

For a higher-fidelity twin use an event-driven timing engine, separate track location from classification, fit sector residuals and wear using prior races, assimilate sector crossings at receipt time, estimate hidden state distributions and validate trajectory errors at one, three and ten laps. Match official lap-time and energy measurements where legally available.

## Historical validation workflow

No external GP files were retrieved during this build. `examples/chronological.csv` contains a **candidate schedule**, not data. Its 18 training, eight validation and 12 test GP entries are a selected subset of 2022–2024. Audit nominal laps, rescheduling, event identity, coverage and data permissions first. Record all exclusions. A complete, predeclared season test is preferable to a subset. The four-race `data/smoke_plan.csv` is a contract check only.

Run in a fresh environment with the optional packages installed from requirements.txt. Start with the small smoke plan. Cached FastF1 files can be large. Check the first weekend before increasing the scope.

```powershell
python real_weekends.py data/smoke_plan.csv
python backtest_v4.py data/smoke_plan.csv --epochs 1
```

Then, after checking the plan and observed data, use the expanded schedule.

```powershell
python real_weekends.py examples/chronological.csv
python backtest_v4.py examples/chronological.csv --epochs 12
```

The same plan must be used for collection and evaluation. The first command calls FastF1 directly. No synthetic fallback exists. The local cache, content-addressed source extracts and race-state exports are under `local/real_v4`. Recollection requires `--refresh`. The second command initializes each model from scratch with 24 inputs. It writes a run-specific directory under `local/real_v4/reports`. Retain the data hashes, package versions, model files, settings, per-event results and prediction arrays. Run identity depends on the manifest, epochs and feature list. Archive code revisions separately before reusing the same directory.

**View results.** On Historical test load the generated `report.json`. For a simulated finish also choose a generated `YEAR_ROUND.anchors.json` from the collection directory. The report and state are independent. Only the report provides measured backtest scores. The UI validates structure but cannot authenticate an edited JSON file.

### Data contract and safeguards

- Roster and grid come from the historical session result record. The eventual winner is a label. Retired drivers are not retroactively removed from early forecasts. A final archive can still encode corrections. Check grid penalties, DNS and official classification before publication.
- Each feature cut is five seconds after the first recorded crossing on lap k. Only completed laps ending by the cut supply features. Fuel, private ERS state and future race events are not observed. Lap completion times are reconstructed event times. They are **not actual feed receipt timestamps**. Live performance cannot be inferred from this replay alone.
- Start with original timing features plus unknown tyre age, lap deficit, measurement age, rain missing, telemetry missing, mean speed, peak speed, full throttle fraction, brake fraction and mean gear. Aggregate raw car samples without interpolating edges. Speed is normalized by 300/350 km/h, gear by eight. The sample means are not distance-weighted. Reject irregular samples and mark unavailable data. Wet and intermediate share the existing wet feature. Full wet is omitted from the auxiliary four-class next compound label.
- FastF1 lap-level TrackStatus compresses several possible events. The current adapter uses the leader's completed lap as a proxy for caution conditions. Timing gaps are last common crossing deficits. Missing measurements, stale entrants, stopped clocks and inferred status remain potential errors. The test lacks a production-grade active-car mask.
- Chronological ordering, nonempty folds, exact event identity, nominal distance and minimum 50% snapshot telemetry coverage are checked. A low-quality event stops the evaluation instead of being dropped silently. The threshold is a data-quality guard, not evidence of sufficiency. Review provider errors and missingness by driver before accepting any report.
- Older multi-task networks train on winner and observable auxiliary stop/compound labels. The pit label is a future numbered-lap event and may be affected by recent unseen timing. New networks train on winner loss. Fit temperatures on validation only. Report macro-averaged GP log loss, Brier, snapshot top-1, phase breakdown, per-GP results and paired intervals against calibrated rank. Include starting grid, gap, and engineered pace baselines before claiming real predictive value.
- Imported forks keep up to 44 remaining laps, reconstruct observed order and approximate time gaps, omit entries with unsupported compounds or stale state, and assume held weather, baseline pace corrections, fixed battery estimates and no new retirements or cautions. Missing or lapped cars limit interpretation. No future lap record enters the scenario. Comparison with actual race results requires a separate held-out forecast study.

### Verification and further reading

```powershell
python -m unittest -v
node check_dashboard.cjs
node check_v3.cjs
node check_v4.cjs
```

To rebuild synthetic checkpoints run `python train_v4.py` and `python double_dqn.py`. Earlier synthetic weights must remain in place. Tests cover gradient calculations, dynamic graph order, prefix invariance, synthetic checkpoint parity, artificial historical sessions with changing field size, timeline isolation and JS/Python Q-value parity. Programmatic dashboard tests do not replace a graphical browser check.

Reading leads, not newly retrieved sources: [Message Passing Neural Networks](https://proceedings.mlr.press/v70/gilmer17a.html), [Attention Is All You Need](https://arxiv.org/abs/1706.03762), [Double Q-learning with neural networks](https://arxiv.org/abs/1509.06461), [FastF1 core documentation](https://docs.fastf1.dev/core.html).
