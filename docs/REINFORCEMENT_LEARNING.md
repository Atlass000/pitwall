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
