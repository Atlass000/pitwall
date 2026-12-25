# Simulator and reinforcement learning agent, roles 11 and 15

Branch `v7-twin`. Details: `docs/SIMULATOR.md` (second part) and `docs/REINFORCEMENT_LEARNING.md`. Numbers: `reports/twin_v7.json`, `reports/rl_v7.json`. Both test plans were committed before their first scores (fc01179 and the commit "pit-stop environment with legal masks").

## Built

| File | Purpose |
|---|---|
| `pitwall/sim/facts.py` | What each archived race shows: pace, stops, cautions, passes |
| `pitwall/sim/full.py` | Whole race from the grid, any distance and grid size, parameters with labels |
| `pitwall/sim/full_study.py`, `title.py` | Scores, sensitivity, speed, lengths, title chances |
| `pitwall/sim/env.py`, `rl.py` | Pit-stop environment, six learners, seven comparators |
| `pitwall/routes_sim.py` | `/api/v1/simulator/whole/{season}/{round}` and `/whole/report` |
| `web/src/twin.tsx` | `TwinView`, same props as `SimulatorView`. Not wired |

The older simulator and its answers from any lap are unchanged.

## Results

- **Forecast value: not proven.** Win log loss against grid only: 2025 -0.063 (-0.313 to +0.166), 2026 +0.064 (-0.209 to +0.283). The finishing order is worse than grid and form, by 0.14 and 0.20 places.
- **Lengths:** 1,000 races at each of 11 distances from 44 to 150 laps, none ended early. Stopped races and the two-hour limit end where they should.
- **Speed:** 10,000 races of 78 laps and 22 cars in 5 to 7 s on one core, 385 MB.
- **Learning: dynamic programming wins.** PPO +0.46 places (+0.39 to +0.54), Q-learning about +0.85, imitation +1.77, offline +3.74, on 41 races. When the simulated wear levels off, PPO and dynamic programming are level.

## Failed

- Overtakes: 45 simulated against 29 real in 2025. At Monaco 31 to 44 against 3 to 18.
- Winning margin about 4 s too large in every season. 2025: 0.4 stops per car too many. 2026: 1.2 retirements and 2.4 slow laps too few.
- The simulator puts real team plans 1.7 places behind a computed plan. It does not know why teams stop, so it flatters plans.
- Longer training did not help Double DQN (8.94 to 9.42 places on training grids).

## Two things to know

- **One repair after a score:** a stop under caution now always replaces the next planned one. Both sets of numbers are in the report, the settings were not chosen again.
- Both chosen settings lie at the edge of the range that the plan allowed.

## Repeat

```
export PITWALL_STORE=... PITWALL_THREADS=1
python -m pitwall.sim.full_study          # about 15 minutes
python -m pitwall.sim.rl                  # two to three hours
python -m pytest -q tests/test_full_race.py tests/test_pit_env.py tests/test_rl.py
```

The parts were run one by one. Full suite: 796 passed, 2 skipped, 10 minutes. Ruff, `npm run check`, `npm test` and a Vite build passed.

## Changes outside my files

- `pitwall/season.py`: optional argument `gains` of `simulate`. Without it nothing changes.
- `pitwall/config.py`: one line in the list of allowed model classes.
- `pyproject.toml`: optional extra `rl` with gymnasium. No new runtime dependency.
- `models/`: `full_race.pkl`, its checksum and registry entry.

## Open

- Wire `TwinView`. I looked at it once at 1300 and 390 pixels in a temporary build, without errors. There is no automated browser test.
- Rain costs, reactions to rain and the table of reduced points are assumed or from memory.
- The title chances after a race were not scored against history and have no endpoint.
- Several learning agents were not tried, with the reason in the document.
