# Three neural predictors, one policy and a fair comparison

**Start with a decision.** At lap 14, ask (a) who wins, (b) how likely a rival is to pit within five laps, (c) which tyre is likely if they do, and (d) how much time you might save by reacting. These questions have different targets. Treating the most probable action as the optimal one can copy an opponent's error.

All experiments here used synthetic data. No real F1 telemetry, current team strategy or engineering secrets were used. The 2014–24 starter winners file is excluded from model training.

## Reproduce from the extracted folder

```powershell
python train_deep.py
python evaluate_deep.py
python policy_lab.py
python -m unittest -v
node check_dashboard.cjs
```

Use a Python environment with NumPy. The archived weights, charts and benchmarks are already generated. The commands rebuild them in place. If the original GRU checkpoint is missing, run `python build_demo.py` first. All new files are under `data/deep`. No GPU or new library is required. Cap BLAS worker threads at one for deterministic small-matrix benchmarks if applicable.

| File | What to inspect |
|---|---|
| deep_models.py | Time shifts, first-stop risk sets, attention and manual gradients |
| train_deep.py | 24 training epochs, calibration split, seeded minibatches |
| evaluate_deep.py | Frozen models, field log loss, pit scores, calibration and paired comparison |
| policy_lab.py | Optimal action values, imitation network and recursive evaluation |
| deep_view.js | Browser simulation, forecast comparison and case explorer |
| test_deep.py | Future truncation, roster permutation, analytic gradients, horizon and Bellman checks |
| data/deep/test_races.csv | One winner log loss per model and GP. Use rows as bootstrap units. |
| data/deep/policy_scenarios.csv | First actions, action costs and full policy losses for all 720 cases |

## 1. Causal temporal convolutions

The GRU in chapter 2 compresses earlier laps into a recurring hidden state. The temporal convolutional network (TCN) reads a bounded recent history. It projects 14 features into 16 channels. Each residual block reads the current activation and one lagged activation.

```text
h0(t) = tanh(x(t) W + b)
h_next(t) = h(t) + 0.55 tanh(h(t) A + h(t−d) B + c)
d = 1, 2, 4, 8
```

The four layers cover 1+1+2+4+8 = 16 observations, including the current lap. At early laps the absent contribution is zero. No right padding or centred filter is used. One test changes the first input and verifies that the time-only model and the attention variant are unaffected from tick 17 onwards, given unchanged later features. Engineered cumulative features such as stop count may still encode older history.

Temporal layers use the same matrices for every car. Input shape is [batch, time, car, channel]. The time-only variant mixes h with h². It has 3,050 trainable parameters. It can still see context from features like rank and gap.

## 2. What does the rest of the field tell us?

The second network adds single-head self-attention across entrants **at the same tick**. It computes Q=hWq, K=hWk, V=hWv, then A=softmax(QKᵀ/√8), with each row summing to one. The context A·V interacts elementwise with h before a shared output layer. A permutation of cars permutes predictions identically. Avoid inserting absolute roster indices as positional encodings.

This model has 3,562 parameters. It is not a full temporal Transformer. The two variants differ in parameter count and interaction mechanism, so the test does not isolate every causal effect of adding attention. An attention weight is not evidence that a car caused another driver's change in win probability. Compare with a pooled mean context or a matched-width network for a stricter ablation. For real fields add explicit eligibility, missing-data and padding masks. No retirements exist in the toy generator.

## 3. Joint training for three questions

Each car receives 10 logits. One participates in the field-wide winner softmax. Five sigmoid hazards describe first-stop timing over the next five laps. Four conditional tyre logits represent soft, medium, hard or intermediate. The simulator never uses full wets. Add a verified wet and an unknown-set category before training on real data.

For offset k, a stop is a positive at k. Earlier offsets are zero. Later offsets are masked. A missing or unobservable next lap censors the remaining horizon. The simulator can finish before five laps elapse. Predict exactly the supported horizon by multiplying hazards by the survival to each offset. The leftover mass means no stop before the cutoff. Never call this a probability of avoiding all future stops unless the horizon reaches the finish.

Training minimizes mean winner negative log likelihood + 4 × mean at-risk binary cross entropy + 0.35 × categorical cross entropy on observed first-stop compounds. The constants are educational choices, not tuned production loss weights. No future stop, tyre or finish value enters the feature tensor. The classifier estimates P(compound | first stop within window, present information). It does not select an optimal compound or estimate a different distribution at every offset. To do that, train a joint hazard and cause-specific head for each lap.

Training uses 72 seeded GPs, batches of six, Adam, gradient clipping and 24 epochs. Winner temperatures are selected on the same 14 validation races used by the original GRU. TCN uses 0.70 and attention 0.75. The pit and compound heads have no post-hoc calibration. Their displayed percentages need reliability analysis, particularly for rare events. The simple ensemble is a fixed arithmetic mean of three win vectors and three one-lap stop probabilities. It has no fitted stacking weights. Race control still shows the original GRU. Deep learning shows the new predictions.

## 4. Results from a separate 60-race test

Test seeds 1200–1259 have no overlap with training, calibration, the first 20-race test or replay seed 900. Each simulated race has 43 pre-finish prediction ticks. That is 2,580 snapshots but only 60 independent simulated GPs. All models in this table see the same test races. Historical performance is unknown.

| Predictor | Winner log loss ↓ | Field Brier ↓ | Winner top-1 | Pit next Brier ↓ | Pit ≤5 Brier ↓ | Conditional compound accuracy |
|---|---:|---:|---:|---:|---:|---:|
| Order + constant priors | 1.4424 | .6254 | 58.95% | .04442 | .18800 | 52.16% |
| GRU | .9484 | .4619 | 67.79% | .03655 | — | — |
| TCN | .8636 | .4350 | 69.65% | .03708 | .10511 | 87.50% |
| TCN + attention | .8752 | .4390 | 68.64% | .03754 | .10534 | 88.75% |
| Equal average | .8577 | .4332 | 69.73% | .03646 | — | — |

The order-only slope is selected on validation data. The other priors are empirical frequencies from training. Five-lap scoring uses only ticks with five future laps available. About 25.10% of these car-ticks contain a first stop. The strongest compound accuracy is assisted by scripted tyre selection. A simple rules baseline on the same simulation would also be competitive. Never market this as team strategy accuracy.

A paired bootstrap resamples whole races 4,000 times. Negative differences favour the candidate over the GRU.

| Candidate | Mean loss difference | 95% percentile interval | GPs with lower loss |
|---|---:|---:|---:|
| TCN | −.0848 | [−.1935, +.0116] | 36/60 |
| Attention | −.0732 | [−.1740, +.0235] | 33/60 |
| Average | −.0906 | [−.1723, −.0211] | 35/60 |

**Interpretation.** The average reduced simulated winner log loss by about 9.6% relative to the GRU on this sample. Its improvement over the TCN alone is small. The individual network intervals versus the GRU include zero. The GRU was better on one-lap stops than either new model individually. The average is a sensible candidate for the next trial. The experiments do not show it will outperform a simpler model on real weekends. The intervals reflect test-race variation for fixed checkpoints only. Repeated training seeds, alternative rules and independent datasets are still needed. Do not compare directly with the .636 GRU loss in chapter 2. Those were different test races.

## 5. From prediction to strategy

**Strategy test.** Pick two different cars. Choose wait duration, assumed pit loss and traffic uncertainty. At each lap, the browser runs 2,500 paired paths over at most five future laps. It draws the rival's first stop from the TCN forecast. Within a pair, the rival, wear, service shock, warm-up and lap-specific traffic draws are shared. Waiting until the horizon means no stop inside it. Compare the probability of being ahead and the distribution of alternate elapsed time minus immediate-stop time. Positive differences favour stopping now.

The model uses gap and current recent pace as the starting point, then applies the change in tyre cost relative to the current compound and age. A 35% traffic event adds a uniform delay up to the slider value. Dry changes always select soft, wet changes intermediate. No feedback from the rival, track blocking, tyre inventory, future obligations or realistic transition dynamics is modeled. A short horizon can make staying out look attractive simply because the future stop is excluded. Set the same car in both fields to see an abstention.

**Decision lab.** A separate educational problem makes the optimal action computable. A driver on medium tyres has 1–18 laps left and one optional stop. The choice is wait, fit soft or fit hard. The flag follows a two-state Markov chain. Expected green and neutral costs differ. After changing tyres there is no further pit choice. The exact optimizer works backwards.

```text
Q_wait = current medium running cost + E[V(laps−1, age+1, next flag)]
Q_soft = pit loss + expected cost of a new soft stint to the end
Q_hard = pit loss + expected cost of a new hard stint to the end
V = min(Q_wait, Q_soft, Q_hard)
V(0, ...) = 0
```

The network uses eight state variables including wear rate and flag probabilities, two hidden layers of 32 and 16 units, and three output scores. It imitates soft targets softmax(−Q/0.4 s) from 16,000 solved states. This is supervised policy distillation from a known model. There is no online exploration or deep reinforcement learning here. If the exact solver is cheap, it remains the better decision maker. Learning its policy is useful as a controlled experiment before trying a much larger state space.

Evaluation uses 720 new simulated starting states. After waiting, each method makes its own next decision. Full policy regret means expected extra seconds relative to the exact optimizer. The fixed rule stops once age reaches 20 with at least five laps remaining and chooses hard above 11 remaining laps, otherwise soft. Neither strategy has access to future random flags.

| Method | First choice matches | Mean regret | Worst regret |
|---|---:|---:|---:|
| Neural policy | 708/720 | 0.0075 s | 1.0721 s |
| Fixed age rule | 583/720 | 1.1131 s | 16.5981 s |

**Inspect failure #325 first.** Two laps remain, the driver has 28-lap-old mediums, green conditions and 22.24 s pit loss. The optimizer expects 20.321 s of incremental cost for waiting and 21.393 s for softs. The learner chooses softs and loses 1.072 s. The dashboard opens this case first. The optimizer chooses wait in 487 scenarios, soft in 191 and hard in 42. Inspect failures by class. The test distributions are simple, inputs are known exactly, and long waits can push age outside the learner's initial training range. Performance can degrade sharply with different degradation curves.

## 6. Suggested reading

These are unverified reading links from prior knowledge. Network access was unavailable during preparation.

- [Bai, Kolter & Koltun, empirical evaluation of temporal convolutional networks](https://arxiv.org/abs/1803.01271) for the receptive field and sequence baseline.
- [Vaswani et al., Attention Is All You Need](https://arxiv.org/abs/1706.03762) for scaled dot-product attention.
- [Lee et al., Set Transformer](https://proceedings.mlr.press/v97/lee19d.html) for permutation-aware set interactions.
- [Rusu et al., Policy Distillation](https://arxiv.org/abs/1511.06295) for learning from a teacher.
- [Lakshminarayanan et al., Deep Ensembles](https://arxiv.org/abs/1612.01474) for prediction diversity and uncertainty. Our blend uses distinct architectures and no learned uncertainty model.
