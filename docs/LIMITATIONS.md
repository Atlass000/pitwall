# Limitations

- **Replay, not live.** Snapshots are rebuilt from archived lap times. The archive does not record when each value first became public, so real live forecasts could be slightly worse.
- **Small sample for the live forecast.** 46 training races and 47 test races. One unusual race moves a season average. The forecasts before the start use history back to 1996 and do not have this problem.
- **Tyre compounds, pit records, weather and race control cover 2025 and 2026 only.** Forecast models therefore use none of them. Tyre age is known for all seasons.
- **Telemetry is five minutes of one race.** No driver fingerprint, braking comparison or tyre temperature model can be learned from it.
- **Miami 2025, laps 2 to 24** come from Jolpica. Lap times are recorded, start times are reconstructed.
- **Sprint results are missing from the lap archive.** The championship and history pages use F1DB, which includes them.
- **The race simulator is no better than a simple baseline at naming the winner.** Rivals do not react to a stop, and one wear rate serves every tyre and circuit. The trained pit agent lost to a fixed stop.
- **Title chances** use the number of races planned at each date, but sprints as they were finally run. The simple points-gap rule is the default because the simulation did not beat it.
- **The winner forecast has an easy baseline.** Grid position alone is weak. Against grid and form the gain is a third as large.
- **CFD is two-dimensional and drag is 8 to 13% too high.** Values below 0.2 chords depend on the mesh.
- **Lap simulation is not validated.** It runs about 5 to 6 s slower than real dry laps. Aerodynamic inputs are assumptions and do not come from the CFD study. MATLAB scripts were not run.
- **Results after the flag** (disqualifications, penalties) cannot be forecast from timing.
- **Not tested:** GPU training, `SETUP.cmd` and `START.cmd` on Windows, screen readers, browsers other than Chromium. GitHub runs the tests on Windows and builds the Docker image.
