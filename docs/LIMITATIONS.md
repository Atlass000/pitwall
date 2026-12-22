# Limitations

- **Replay, not live.** Snapshots are rebuilt from archived lap times. The archive does not record when each value first became public, so real live forecasts could be slightly worse.
- **Small sample.** 46 training races and 47 test races. One unusual race moves a season average.
- **Tyres, pits, weather and race control cover 2025 and 2026 only.** Forecast models therefore use none of them.
- **Telemetry is five minutes of one race.** No driver fingerprint, braking comparison or tyre temperature model can be learned from it.
- **Miami 2025, laps 2 to 24** come from Jolpica. Lap times are recorded, start times are reconstructed.
- **Sprint results are missing**, so championship totals sit below the official tables.
- **Lap simulation is not validated.** It runs about 5 to 6 s slower than real dry laps. Aerodynamic inputs are assumptions. No CFD was solved, and MATLAB scripts were not run.
- **Results after the flag** (disqualifications, penalties) cannot be forecast from timing.
- **Not tested:** GPU training, `SETUP.cmd` and `START.cmd` on Windows, Docker, screen readers, browsers other than Chromium.
