# Audit agent, roles 23 and 24

Full text: [docs/AUDIT_V7.md](../docs/AUDIT_V7.md). Grades: `AGENT_REPORTS/gates/gates.json`.

## Second look, 26 December, state b28f043
- **Nothing found blocks the release.** A1 to A5, A7 to A10 and A12 to A14 are closed, checked by me. A6 has no fix upstream, A11 has no visible effect.
- New, all low: the circuit page knows a retirement up to a lap early (A15), "seven methods" are six (A16), no complete SETUP run of the last build has been seen to end with 0 (A17).
- Archive 5045048395c4: 498 checksums right, equal to Git, no private data, 693 tests pass in the installed environment.
- The change of the Ctrl+C test is honest.
- Grades: 20 GREEN, 8 YELLOW, 0 RED, 1 BLOCKED.

## Result of the first look
- **Every rebuilt score came back**: win log loss to seven digits, stop forecast exactly, title study -0.490 against -0.489, PPO +0.46 against +0.46.
- **High, A1: the strategy pages look ahead.** They take the leader's lap for the car's own. 51% of the car-laps use an unfinished lap, 333 name a tyre set too early.
- **Medium:** circuit page marks stops early (A2), three disqualified drivers have a place (A3), Monaco browser evidence is older than the build (A4), README and LIMITATIONS contradict version 7 (A5), LightGBM has an open advisory (A6).
- Eight low findings, A7 to A14.
- Endurance: 35 minutes, 26,656 requests, 1,533 replays, no fault, no leak.

## Grades of the first look
17 GREEN, 9 YELLOW, 2 RED (look-ahead, release archive), 1 BLOCKED (graphics card). Reinforcement learning, installation and archive are provisional.

## Before a release, as asked in the first look
1. A1. Then run `scripts/audit_v7_future.py` again and take the marks off `tests/test_audit_v7.py`.
2. A2 and A3, with a new store.
3. A4, A5 and A12.
4. Merge v7-twin, build the archive, call the audit again.

## Mistakes of mine on the way
- My first grid baseline for the simulator divided by the number of starts. That favours places 21 and 22, which hardly exist before 2026. Corrected before the comparison.
- My first check of the order against F1DB failed on "Sainz Jr" and accents. Corrected. What was left is A3.

## Changes outside my files
None. New: `scripts/audit_v7*.py`, `tests/test_audit_v7.py`.
