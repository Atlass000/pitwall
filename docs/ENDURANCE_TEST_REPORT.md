# Endurance: every distance, real and synthetic

## Real races

All 93 archived races from 2023 to 2026 run to their own flag, with one row per lap, one forecast per lap before the flag, and no illegal step in the race state (`test_every_race_in_the_archive_runs_to_its_flag`). The shortest is 44 laps (Spa), the longest 78 (Monaco).

Six races were shorter than planned:

| Race | Planned | Known at the start | Completed | Why |
|---|---|---|---|---|
| Italy 2023 | 53 | 53 | 51 | No race control messages in the archive |
| São Paulo 2024 | 71 | 71 | 69 | No race control messages in the archive |
| Australia 2025 | 58 | 57 | 57 | One aborted start |
| Austria 2025 | 71 | 70 | 70 | One aborted start |
| Canada 2026 | 70 | 68 | 68 | Two extra formation laps |
| Bahrain in Malaysia 2026 | 56 | 56 | 55 | Not explained by the messages, so the page learns it at the flag |

Each aborted start and each extra formation lap before lights out takes one lap off. This rule fits all three races that have such messages, and no race where the message came after a restart. Until the flag, the page shows the distance known at that moment and never the final one.

## Synthetic races

SYNTHETIC: random numbers from `scripts/make_synthetic.py`, in their own database. They test the software and say nothing about Formula 1. They pass through the feature builder, the network, the simulator, the strategy planner, every endpoint and the browser.

| Case | Laps run | Laps seen in the browser | Play time | Result |
|---|---|---|---|---|
| 51of78 | 51 | 51 | 33.1 s | passed |
| 90 | 90 | 90 | 59.7 s | passed |
| 100 | 100 | 100 | 65.3 s | passed |
| 150 | 150 | 150 | 98.2 s | passed |

They also cover 20, 22 and 26 cars, a red flag with a restart (100 laps), five retirements (150 laps) and a race stopped after 51 of 78 laps.

One lookup by circuit name failed on the first synthetic run and was fixed.

## How to repeat

```
python scripts/make_synthetic.py <empty folder>
python -m pytest tests/test_endurance.py
```

Memory, latency and long sessions: [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md).
