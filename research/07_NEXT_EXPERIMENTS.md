# What to build after the simulation lab

The biggest limitation is the number of independent real races. Thousands of samples from one GP reveal a great deal about driving patterns and very little about how well a new winner model generalizes. Use abundant telemetry for representation learning, then fine-tune a small forecasting model with dated event splits.

## Priority 1 • Telemetry fingerprints without manual labels

**Hypothesis.** Practice and qualifying traces can improve early race pace estimates before live race laps are plentiful.

- Build a permitted archive for three contrasting circuits before expanding. Retain raw timestamps, source, sensor type, session, track layout, tyre state, flags and a quality mask. Match laps against official times. Use separate splits by weekend and by unseen track. If steering, brake pressure, tyre temperature or battery signals are unavailable, leave them absent.
- Start with interpretable features from chapter 3. Sample at 128 normalized distance bins per sector or a coarser grid supported by observed samples. Preserve missing masks. Fit scaling on past weekends. Avoid reusing driver codes, team names, colors and source-specific row ordering as shortcuts.
- Pretrain a small 1-D convolutional encoder with 32, 48 and 64 channels, kernel width 5, on training-period telemetry only. Mask contiguous 5–15% blocks at random and reconstruct observed speed and throttle with Huber loss, brake with binary cross entropy and gear with a categorical loss. Train on naturally available values only. Do not reward filling gaps where the sensor never measured.
- For a second trial use contrastive learning with two mildly perturbed views of the same corner. Small sensor noise and dropout are plausible. Time reversal, shuffled corners and arbitrary speed scaling can destroy the driving physics. Compare against a simple PCA embedding and handcrafted features.
- Pool clean earlier laps into a driver-session embedding. Append it to grid and team priors. Predict relative race pace over the first five clean laps. Compare MAE and winner log loss with and without the embedding. Freeze the encoder before fine-tuning. Test whether the learned representation merely recognizes a car or circuit by evaluating teammate swaps and held-out layouts.
- A bidirectional reconstruction model may encode a fully completed practice lap before the race. It cannot see the future part of a live lap. Use causal convolutions or prefix-only windows for live sector forecasts.

**Output.** A driver comparison with entry speed, brake onset band, apex deficit, throttle recovery, gear profile, sample count and confidence by corner. The embedding is a similarity measure. It does not prove innate driving style.

## Priority 2 • Model the battle around each car

Try a graph neural network once reliable interval and position events exist. At each cut, make entrants nodes and connect immediate track neighbors, teammates and likely post-stop rivals. Edge features include gap seconds, lap debt, tyre offset, relative pace, pit status and estimated rejoin conflict. Exclude stale edges. Use an explicit missing flag for last-known information. Keep teammates connected even when far apart.

A two-layer gated message-passing network can pool edge-conditioned neighbor features and pass them to a shared GRU. Predict a stable pass within two green laps, probability of being ahead after the pit cycle and the winner distribution. Do not label a pit-induced order change as an overtake. Compare against the same-cut attention network and an interval-only logistic classifier. Measure performance on adjacent pairs separately, especially after restarts. Keep the graph model only if it improves held-out precision and calibration enough to justify complexity.

## Priority 3 • Predict distributions, retirements and the whole order

- **Pace uncertainty.** Produce 10th, 50th and 90th percentiles using pinball loss. Ensure ordered outputs using positive increments. Evaluate coverage and width on rolling events. Watch undercoverage in rain.
- **Reliability.** Fit a competing-risk head for continue, mechanical stop, crash, penalty-related exclusion and pit. Combine sparse categories if necessary. Censor uncertain downtime. A missing signal should not force retirement.
- **Order.** Replace independent podium predictions with a Plackett–Luce likelihood or a simulation of joint pace, stoppages and cautions. Derive P(win), P(top 3), P(points), expected points and pairwise finishes from the same draws. Verify top-three probabilities sum to three when at least three classifications are eligible.
- **Season.** Carry shared team-strength and reliability uncertainty across events. Forecast upgrades only from news known at each cut and record provenance. Validate how title probabilities change if two leading teams improve together. Check the championship ledger before training a season network.

## Priority 4 • Causal Transformer as a challenger

A larger temporal Transformer is a research candidate after the data audit. Use two pre-normalized blocks, a 32-dimensional hidden representation, four heads, relative lap-distance or elapsed-time inputs, dropout around .1 and a strict lower triangular attention mask. Keep entrant attention separate from temporal attention. Use a start-of-session token carrying practice or qualifying priors. Handle missing laps explicitly. Include a cold-start test for new drivers and teams. Compare compute cost, memory, log loss by race phase and calibration against the GRU and TCN.

A Transformer is especially worth testing when the forecast depends on evidence outside the TCN's 16-lap receptive field. First try a fifth dilated block or an explicit previous-stint summary to test that hypothesis more cheaply. Use the same training years, validation protocol and tuning budget. Never select on a final locked season and report that season as independent afterwards.

## Priority 5 • A strategy agent with measurable failure modes

1. Extend the exact small decision lab to two stops, set inventory, teammate service time and legal constraints. Maintain deterministic tests with an analytically obvious decision.
2. Build a simulator with out-of-sample residuals, flag transitions, passing friction, traffic and correlated weather. Validate the distribution of lap times, positions, stint lengths, rejoin order and finish rates before training a policy.
3. Compare an enumerated short-horizon planner with Monte Carlo tree search. Share random draws between actions. Evaluate mean finish, expected points, risk of very poor finishes and violations.
4. Only then try a simulation-trained Double DQN for discrete actions or masked PPO. Include wait and eligible compounds. Apply the action mask in sampling and target construction. Use terminal points plus a pit legality constraint. Avoid artificial rewards that pay the agent repeatedly for the same position. Track exploit cases where the policy benefits from impossible pit behavior.
5. Introduce one learned opponent policy at a time. Replay unseen rain, long stoppages, double stacks and pace shifts. Keep a baseline that ignores the neural policy. Evaluate multiple independent training seeds, tail risk and a reject option when scenario quality is poor.

Offline historical data records one realized action for each driver and hides team information. A retrospective model predicting a team's choice is not evidence that any alternative is causally better. Record where treatment overlap fails. Avoid real-world reinforcement-learning claims based only on imitation or estimated simulated gains.

## Other valuable additions

| Addition | First practical implementation | Success test |
|---|---|---|
| Forecast movement log | Save before/after probabilities around each confirmed stop, pass, penalty or flag | Correct event timestamps, reversible corrections, association labels |
| Confidence monitoring | Display rolling reliability, model spread and provider age | Stale input suppresses new forecasts |
| Strategy explanations | Compare action costs under three traffic and tyre-wear settings | Changes reproduce numerically from logged assumptions |
| Team pit dashboard | Adjust service distributions for venue, crew and stop type | Full transit never ranked against stationary service |
| Natural-language race engineer | Answer from typed event records with cut times and source IDs | No invented radio, no unsupported team intention |
| Multi-screen broadcast companion | Synchronized timing, simulator, map and driver comparisons | One clock, independent user video offset, no media redistribution |
| Engineering sensitivity | Vary generic drag, downforce and deployment assumptions independently | No attribution to actual teams without justified evidence |

## Experiment log required for each proposed model

Record a hypothesis, permitted data snapshot, target, availability time, feature version, training years, embargo, validation years, locked test years, seeds, hardware, parameter count, latency, baseline, per-race scores, calibration, paired intervals, worst cases, errors and keep/reject decision. Store data and model cards together. Use the included templates.

### Further reading leads

- [TS2Vec](https://arxiv.org/abs/2106.10466) and [masked autoencoders](https://arxiv.org/abs/2111.06377) for representation learning. The latter is a vision reference whose masking idea would require adaptation.
- [Graph Attention Networks](https://arxiv.org/abs/1710.10903) for neighbor interaction.
- [Double DQN](https://arxiv.org/abs/1509.06461) and [PPO](https://arxiv.org/abs/1707.06347) for later simulation policy studies.
- [Model Cards for Model Reporting](https://arxiv.org/abs/1810.03993) for transparent model release.

These are reading suggestions, not sources retrieved during this offline build.
