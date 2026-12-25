# Drivers agent (roles 09 and 10)

Plans were committed before any score (40c3817). Details: docs/DRIVER_FINGERPRINT.md, docs/CHAMPIONSHIP.md. 2004 to 2026 are used or development seasons, so scores there are development work.

## Driver fingerprint
- 18 inputs from lap and sector times, 1,736 rows, 31 drivers, 91 of 93 races. No telemetry in it.
- Chosen on 2023 and 2024: linear discriminant analysis on the difference to the team-mate. The Siamese network, the autoencoder and PCA did not beat it.
- Team-mate test on 2025 and 2026 (a coin gets 50%), interval over pairs of team-mates: unseen races 66.9% [58.0, 76.1], unseen circuits 66.4% [57.1, 75.7], unseen season 61.3% [52.9, 71.0], after a team change 60.3% [43.4, 79.3] with only eight pairs.
- **A signal beside the car: yes. That it belongs to the driver and moves with him: not shown.** Out of the whole field it names the right driver in 9%, chance 5%, knowing the team 13%.
- Of what repeats from race to race, the car holds 91% for race pace, 92% for qualifying, 97% for defending and 100% for passing. For ten of nineteen inputs the data cannot tell.
- No stable groups of drivers. 40 telemetry laps: laps of one car resemble each other, but driver, car, tyre and track cannot be separated there.

## Championship
- Points rules: all 1,683 drivers' totals since 1950 rebuilt exactly, 714 of 721 constructors' totals. The seven others are points taken away by decisions.
- Log loss of the title, simulation against the app's gap rule: drivers 1958 to 2003 (never scored before) 1.016 against 1.505, -0.489 [-0.743, -0.268]. Constructors 1963 to 2003 0.629 against 0.895, -0.266 [-0.451, -0.118]. Same direction in every later group.
- By the written rule the simulation is a **candidate for both titles**. The default was not changed. On Brier the drivers' titles of 2014 to 2022 stay a tie (+0.003).
- The gap rule is too sure: calibration slope 0.66 against 0.89 for the simulation.
- Fixed in season.py: races left came from the calendar as it was run, ties were settled by a coin, "can still win" ignored the fastest-lap point and would have counted cancelled sprints. Scores hardly move.

## Repeat
    export PITWALL_STORE=... PITWALL_THREADS=1
    python -m pitwall.fingerprint_study      # 23 min
    python -m pitwall.telemetry_look         # 10 s
    python -m pitwall.title_study            # 5 min
    python -m pytest -q tests/test_fingerprint.py tests/test_season.py

## For the orchestrator
- Wire `FingerprintView` from web/src/fingerprint.tsx. It fits the area "Drivers and tyres". I looked at it in Chromium at 1440 and 390 px in a temporary build: no console errors, no overflow. Then I took the wiring out.
- Sentences that are no longer true: in web/src/drivers.tsx "so there is no driver fingerprint yet" and "The constructors' simulation was not tested". In docs/LIMITATIONS.md "No driver fingerprint ... can be learned from it" is still right for telemetry.
- `reports/season_model.json` keeps the first scores of the old simulation. A new run of `python -m pitwall.season` would write slightly different ones.

## Changes outside my files
pitwall/api.py: one import name and one `include_router` line.

## What went wrong on the way
- The first title code mishandled seasons before 1958 and crashed. No score came out of it.
- Constructors' points were first taken from the place. Shared cars and Formula 2 cars made two seasons differ, so they now come from the driver's points.
- The first full title run counted shared favourites as fully right. That was fixed and the study was run again. Losses and Brier scores stayed the same.
- After the full fingerprint run one column ("repeats") was added to the variance table by running that function again. All other values were checked to be equal.
- One plan was unclear: constructors are scored from 1963, because the tables need five earlier seasons. Written into the plan before the scores.

## Open
Team change needs more pairs. Tyre, weather and caution records of 2023 and 2024 and whole-lap telemetry are missing, and the providers are blocked here. Calendars before 2020 are taken as run.
