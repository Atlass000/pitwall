# Reinforcement learning for pit stops (V7)

Code: `pitwall/sim/env.py` (the environment), `pitwall/sim/rl.py` (methods and comparison). Results: `reports/rl_v7.json`. Everything here is **simulated**. A policy that wins in the simulator has shown nothing about real races. No policy of this page is used in the app.

## Test plan, written before any training run

**Task.** One car, from the start to the flag. Once per lap: stay out, or fit soft, medium, hard, intermediate or full wet at the end of the lap. Rivals follow the stop laps of real races. The car wants the best finishing place.

**Races to train on.** Grids, distances and circuits of 2023 and 2024. Tyre wear and compound offsets are drawn at random for each race, because those seasons have no compound records. The simulator is fitted on the same two seasons.

**Races to compare on.** All races of 2025 and 2026 that ran on dry tyres only, with the tyre costs known before each race. For each: three cars, from the front, the middle and the back of the grid, 300 simulated races each. No setting is chosen on them. They are used seasons, but here the question is only how well a policy plays the simulator. The circuits partly appear in training, the grids and tyre costs do not.

**Methods.** DQN, Double DQN, Dueling DQN, PPO, imitation of real teams (2023 and 2024 laps), and one offline method (conservative Q-learning on the same real laps, rewarded with real places). Two layers of 64 units, one processor core. Five seeds each. The settings are fixed in the code before the first comparison. Settings may be repaired on training races only.

**Compared with.** One stop at half distance, the stops the real team made in that race, the usual habits of teams, a hand-written rule, the best fixed plan and the reacting plan of dynamic programming (`planner.py`), and Monte Carlo search: the best of many plans in 300 imagined races with other luck.

**Score.** Average finishing place, lower is better. All policies meet the same random events. One number per race, then `predict.paired` with intervals that resample races. For learned methods the number of a race is the mean over the five seeds. The spread between seeds is reported apart. The reference is the reacting plan of dynamic programming.

**A learned policy counts as better** only if the whole interval of its difference from dynamic programming lies below zero.

**Checks for cheating.** The sum of the training rewards must equal the places gained, in every episode. Stops per race, stops under caution, stints under five laps, stops in the last five laps and repeated use of free red flag changes are counted for every policy. The comparison is repeated in a changed simulator: passing half as easy, stops 5 s dearer, and tyre wear that levels off. A policy whose lead disappears there has learned the simulator, not racing.

The plan above was committed before the first training run. One pilot on training races only came between the plan and the comparison: 300 against 900 training groups, one seed, scored on 24 other draws of the training grids. Rule for it, written before the second half was known: each family (Q-learning, PPO) keeps the length with the better average place.

Before that pilot there was a first trial with 100 groups, also on training grids, to see that the code learns. After it the planned 400 groups became 300, only to save time.

Everything below came after the scores.

## Result

**No learned policy beats dynamic programming, and none comes close to it.** 41 dry races of 2025 and 2026, 123 cars, 300 simulated races each. Average finishing place, lower is better:

| Policy | Place | Against dynamic programming (95% CI) | Stops |
|---|---|---|---|
| Dynamic programming that reacts to cautions | 8.65 | | 1.05 |
| Dynamic programming, plan fixed at the start | 8.81 | +0.15 (+0.13 to +0.18) | 1.01 |
| Monte Carlo search for a plan | 8.90 | +0.24 (+0.19 to +0.30) | 0.98 |
| Rule by hand | 8.92 | +0.27 (+0.19 to +0.36) | 0.99 |
| **PPO** | 9.12 | +0.46 (+0.39 to +0.54) | 0.99 |
| One stop at half distance | 9.13 | +0.47 (+0.31 to +0.73) | 1.00 |
| **Dueling DQN** | 9.48 | +0.83 (+0.72 to +0.96) | 2.10 |
| **DQN** | 9.49 | +0.84 (+0.76 to +0.92) | 1.80 |
| **Double DQN** | 9.53 | +0.87 (+0.78 to +0.99) | 2.01 |
| Usual habits of teams | 10.15 | +1.50 (+1.38 to +1.61) | 1.68 |
| What the team did in that race | 10.34 | +1.68 (+1.33 to +2.10) | 1.69 |
| **Imitation of real teams** | 10.43 | +1.77 (+1.68 to +1.88) | 1.87 |
| **Offline, conservative Q-learning** | 12.40 | +3.74 (+3.45 to +4.04) | 0.93 |

- **The best learner, PPO, is as good as one stop at half distance and worse than a rule of three lines.** Its five seeds lie between +0.34 and +0.76.
- The Q-learners stop too often: about two times, and in 0.7 to 0.8 cases per race on tyres under four laps old. Their seeds range from +0.63 to +1.13. Differences between the three kinds are smaller than that.
- The comparison favours dynamic programming in one way: it is given the averages of the simulator (wear, stop cost, caution rates). The learners see wear and stop cost too, but have to find out the caution rates and the value of waiting.

## This says nothing about real races

"What the team did" finishes 1.7 places behind the plan. That is a fault of the simulator, not a discovery. Real teams stop because of damage, traffic, rivals and wear that they measure on the car. The simulator knows none of it, so their reasons look like mistakes. Rivals in the simulator do not react either. A tidy plan always looks better here than it would on a track. The backtest on real lap times in `docs/STRATEGY_V7.md` is the fairer view: about 4 s gained per race, and not proven better than one stop at half distance.

## The environment

- **Decision:** once per lap, when the lap has begun. Its caution and weather are known, its lap times are not.
- **What the agent sees:** 33 numbers, `OBS` in the code. All could be known on a pit wall. A test changes the hidden plans of rivals, the true wear and all later luck, and the view stays the same.
- **Legal actions:** no stop on the last lap, two dry compounds, three sets or a longest life where an event asks for it (`planner.rules_for`), wet tyres only in rain. A car that owes a stop can always still make it. An illegal action raises an error.
- **Service times** are drawn from real stops, slow ones included. Under a caution a stop costs less, under a red flag nothing.
- **Reward:** places gained since the last decision, after charging every car the stops it still owes. The rewards of an episode always add up to the projected place at the start minus the final place. In training a retirement counts zero, because it is luck.
- **The end:** flag, retirement and a race stopped for good are `terminated`. Only an artificial step limit is `truncated`. If both fall together, the race has terminated.
- **Gymnasium** is an optional extra: `pip install "pitwall[rl]"`. Training plays 64 races side by side without it.

## Looking for cheating

| Suspicion | Found |
|---|---|
| Reward without places | No. The sum matches in every tested episode |
| Free tyre changes under a red flag, again and again | No. 0.04 per race, the same for planners and learners |
| Stops at the very end | Not in PPO or the Q-learners (0.03 to 0.13). The offline policy waits until it is forced: 0.74 of its races have a stop in the last five laps |
| Many cheap stops under caution | Yes, the Q-learners make 0.46 to 0.49 stops there against 0.17. It costs them 21 to 24 s and does not pay, so it is a mistake and not a trick |
| Luck of one simulator | See the next table |

One race per event with one car, 150 draws, in a simulator that was changed without telling any policy. Extra places against dynamic programming:

| Policy | Passing half as easy | Stops 5 s dearer | Wear levels off |
|---|---|---|---|
| Dynamic programming, fixed | +0.20 (+0.15 to +0.26) | +0.20 (+0.16 to +0.25) | +0.21 (+0.17 to +0.26) |
| Rule by hand | +0.21 (+0.11 to +0.32) | +0.22 (+0.12 to +0.34) | +0.07 (-0.02 to +0.17) |
| PPO | +0.45 (+0.35 to +0.55) | +0.45 (+0.35 to +0.56) | -0.01 (-0.11 to +0.09) |
| One stop at half distance | +0.55 (+0.35 to +0.85) | +0.55 (+0.35 to +0.86) | +0.49 (+0.32 to +0.76) |
| Dueling DQN | +0.85 (+0.72 to +1.00) | +0.97 (+0.82 to +1.15) | +0.54 (+0.42 to +0.67) |
| DQN | +0.86 (+0.75 to +0.98) | +0.90 (+0.79 to +1.02) | +0.32 (+0.23 to +0.42) |
| Double DQN | +0.94 (+0.82 to +1.07) | +1.06 (+0.93 to +1.21) | +0.58 (+0.46 to +0.70) |
| Imitation | +2.33 (+2.20 to +2.48) | +2.54 (+2.40 to +2.69) | +2.33 (+2.21 to +2.45) |
| Offline | +4.38 (+4.04 to +4.71) | +4.32 (+3.99 to +4.64) | +1.77 (+1.58 to +1.97) |

- **When wear levels off, which is what `docs/TYRES.md` measures, PPO and dynamic programming finish level.** The planner believes in a straight line, so this is probably a weakness of the planner's cost model and not a discovery by PPO, which was told and trained on the same straight line. The hand-written rule is nearly level too.
- Harder passing and dearer stops change little. No learned policy lives from one of these three settings: none is ahead in the main comparison, and none falls far back.

## Audit of the older learners

**The pit agent of version 6** (`agent.py`). Right: final places as reward, the two-compound rule, the same luck for all strategies, a published defeat. Wrong:

- It learned the value of "stay out" from races in which it later stopped at random, about once in 50 laps. So the value of staying contains the cost of bad later stops. In the simulator it makes 2.6 stops, while a single stop at mid-race finishes better.
- 13% of its stops fall in the last six laps. The rule forced it in only three laps before the end, which is the worst moment to pay for a stop.
- It knew neither tyre wear, the cost of a stop nor how many rivals had stopped, and its rivals stopped at random moments.

**The Double DQN of version 4** (`double_dqn.py`). Right: the choice by one network and the value by the other, no value after the last lap, the present weather only. Wrong:

- No tyre rule: 79 of its 288 dry test races use a single compound, which would mean disqualification.
- It sees the exact wear of the day, which nobody knows in a real race.
- One car alone against the clock, 44 laps fixed in the code, one training seed, and no uncertainty in the comparison. Nothing stops it from pitting on the last lap, though it never did so in 512 test races.

## Offline learning and several agents

**Offline.** 46 real races give enough laps but few decisions: about 4 in 100 laps end with a stop, and none shows what another choice would have brought. The method prices choices that teams rarely made. So it learned that stopping is rare and puts it off. More laps of the same kind would not repair this.

**Several learning agents: not done.** With one learner still far behind a plan that can be computed exactly, 20 learners would only add noise. It would become useful once passing and defending are modelled well enough that the answer of a rival matters, and today overtakes are one of the failed checks in `docs/SIMULATOR.md`.

## Limits

- Dry races only. Rain is possible in the environment but was neither trained nor compared, because its costs are assumed.
- Small networks, 19,200 training races for Q-learning and 57,600 for PPO. The pilot on training grids gave Double DQN 8.94 with 300 groups and 9.42 with 900, PPO 8.65 and 8.62, and dynamic programming 8.08. Longer training was not the missing part. A better tuned learner may do better.
- The final policies are not in the project. `train` rebuilds them into `local/rl`.

## Run it again

`python -m pitwall.sim.rl` with the parts audit, train (about 60 minutes), compare (45 to 80 minutes) and stress (30 minutes), one core of the shared machine.
