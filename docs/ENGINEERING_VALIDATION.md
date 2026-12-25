# Engineering checks, version 7

All results of the models are **simulated**. Numbers: `reports/engineering_v7.json`. Repeat them with
`python -m pitwall.engineering.study` (about five minutes) and `python -m pytest tests/test_engineering.py`.
The equations are in [PHYSICS.md](PHYSICS.md).

**In short:** the arithmetic is right, and the car is not. Energy, charge and limits hold over 44 to 150 laps. Against
real races the model is 4 to 8 % slower than the fastest lap at Monaco and 14 to 15 % slower at Melbourne. Use it to
learn how the parts act on each other, not to predict lap times.

## Audit of version 6

| Finding | Action |
|---|---|
| Equations and units of the lap model agree with their closed forms | none needed |
| The lap model lets the motor reach 60 % of braking power. Load transfer gives the rear axle about 40 % | the race model computes the share. The lap model is unchanged, so that its published numbers stay valid |
| Rear share of downforce (0.55) and front roll share (0.55) are marked assumed. The cited paper gives 1.9 / 3.4 = 0.56 and 0.50 | noted, values kept |
| The lap model drives the middle of the road and ignores cornering drag | the race model has an estimated line and slip losses |
| Monaco 2026 used the standard power curve | the lower curve "Rev 1" is now applied |

## Complete races at Monaco

One stop at half distance, 600 steps per lap.

| Rules | Laps | Race, s | Fuel at start, kg | Left, kg | Lowest and highest charge, MJ | Hottest front discs, C | CPU, s |
|---|---|---|---|---|---|---|---|
| 2025 | 44 | 3450.9 | 50.7 | 0.9 | 2.00 to 4.00 | 673 | 1.1 |
| 2025 | 78 | 6154.5 | 89.6 | 1.3 | 2.00 to 4.00 | 689 | 1.8 |
| 2025 | 90 | 7118.5 | 103.4 | 1.5 | 2.00 to 4.00 | 695 | 1.9 |
| 2025 | 100 | 7925.5 | 115.0 | 1.6 | 2.00 to 4.00 | 699 | 1.9 |
| 2025 | 150 | 12004.9 | 173.4 | 2.8 | 2.00 to 4.00 | 718 | 2.6 |
| 2026 | 44 | 3511.5 | 40.6 | 0.9 | 2.00 to 4.00 | 652 | 1.1 |
| 2026 | 78 | 6252.6 | 71.7 | 1.2 | 1.95 to 4.00 | 665 | 1.7 |
| 2026 | 90 | 7228.2 | 82.7 | 1.4 | 1.94 to 4.00 | 668 | 2.0 |
| 2026 | 100 | 8044.1 | 92.0 | 1.6 | 1.92 to 4.00 | 671 | 2.1 |
| 2026 | 150 | 12158.3 | 138.8 | 2.5 | 1.83 to 4.00 | 691 | 3.1 |

The long runs test the arithmetic. No real car carries 173 kg of fuel. Memory stayed below 90 MB.

- **Energy.** Each lap and each race closes to less than 0.001 J at the wheels and in the battery. This is weaker than it
  sounds: braking and engine work are derived from the change of speed, so the sum must close unless a term is forgotten.
  The independent checks are the limits below and the closed-form tests.
- **Limits.** Grip use stays under 1.004 and brake use under 1.002 of what the tyres allow. Engine and motor stay within
  100 W of their limits. Recharge and charge never leave the rules.
- **At Monaco the battery is never short.** It fills up on every lap, so recharging is refused, and the optimised plan
  gains nothing. Using the motor whenever possible is 0.01 s (2025) and 0.21 s (2026) quicker over the race.
- **No drift.** With weightless fuel and lasting tyres, lap 150 differs from lap 50 by less than 0.0000001 s.
- **Heat** settles within about five laps. 2025: tyres 77 to 112 C, front discs up to 689 C. 2026: rear discs only 150 to
  300 C, because the motor does much of their work. The values rest on assumed cooling.

## Step size

| Steps per lap | 2025 race, s | 2026 race, s | One 2025 lap, s |
|---|---|---|---|
| 600 | 6181.62 | 6302.87 | 77.269 |
| 1200 | 6187.61 | 6307.45 | 77.338 |
| 2400 | 6187.89 | 6307.32 | 77.337 |
| 4800 | - | - | 77.346 |

600 steps are 0.10 % (2025) and 0.07 % (2026) faster than 2400. **No order can be given for the race or the lap time**: the
changes do not shrink evenly, because the point where one limit takes over from another jumps with the grid. Two halvings
of the races look like order 4 to 5, which is chance and not accuracy. The step formula alone, on a straight with a
closed-form answer, has order 1.99 and 2.00. Fuel has order 2.0 to 2.2 and temperatures 0.7 to 2.1.

## What the result depends on

2026, 30 laps, each input up by 10 %, change of the mean lap (79.6 s). The report has all of them.

| Input | Seconds | Basis |
|---|---|---|
| Tyre grip | -3.96 | published, pre-2014 |
| Lengthways grip | -1.58 | published, pre-2014 |
| Mass | +1.31 | regulation and estimate |
| Wheelbase, place of the mass centre | +1.00, -0.93 | published |
| Downforce | -0.62 | assumed |
| Engine power | -0.17 | published |
| Drag | +0.16 | assumed |
| Any heat or wear constant | at most 0.16 | assumed |

**The line matters more than any of them.** Usable width of 0, 1.5, 3, 4 and 5 m each side gives 91.9, 83.5, 79.6, 76.2 and
74.1 s. Smoothing of 4, 8 and 12 m gives 82.3, 79.6 and 74.8 s.

## Against real races

Fastest and median laps from the local archive. 2025 and 2026 are used test seasons, and nothing was set from this table.

| Race | Fastest, s | Model | Error | Median, s | Model | Error | Speed trap, km/h | Model top |
|---|---|---|---|---|---|---|---|---|
| Monaco 2023 | 75.65 | 78.61 | +3.9 % | 79.38 | 79.17 | -0.3 % | 288 | 296 |
| Monaco 2024 | 74.17 | 78.61 | +6.0 % | 79.58 | 79.17 | -0.5 % | 289 | 296 |
| Monaco 2025 | 73.22 | 78.61 | +7.4 % | 77.68 | 79.17 | +1.9 % | 291 | 296 |
| Monaco 2026 | 73.48 | 79.61 | +8.3 % | 79.11 | 80.55 | +1.8 % | 287 | 288 |
| Melbourne 2024 | 79.81 | 91.92 | +15.2 % | 82.85 | 92.77 | +12.0 % | 326 | 311 |
| Melbourne 2026 | 82.09 | 93.15 | +13.5 % | 85.23 | 93.63 | +9.9 % | 321 | 335 |

**The close medians at Monaco are not a success.** Real drivers hold back in traffic there, while the model drives flat
out, and the assumed width moves the answer by more than this gap. Melbourne uses the same 3 m, although its road is
wider, and shows the true size of the error.

**Sideways acceleration.** In five minutes of Melbourne 2025, on a drying track with intermediate tyres, 99 % of 19,839
samples were below 3.80 g. The model with dry tyres on the same line gives 3.15 g. So the car has too little grip or
downforce even against a damp track. The aerodynamic values are from a car before 2014, which fits.

## FIA limits

Read on 24 December 2026 at fia.com through a tool that summarises the text. Drawings and strike-outs are not visible, so
check the original before relying on a value. Full table with links: `SOURCES` in `pitwall/engineering/energy.py`.

| Document | Issue, date | Articles used |
|---|---|---|
| 2026 F1 Regulations, Section C, Technical | Issue 21, 19 October 2026 | C3.10.10, C3.11.6, C4.1, C4.7, C5.2.3 to C5.2.21, C10.7.2, C11.3 |
| 2026 F1 Regulations, Section B, Sporting | Issue 09, 1 October 2026 | B2.5.2, B7.1, B7.2 |
| 2025 F1 Technical Regulations | Issue 03, 7 April 2025 | 4.1, 5.2.3 to 5.2.5, 5.3.2, 5.3.3, 5.5.3 |
| 2026 Monaco Grand Prix, Power Unit Information | Document 4, 3 June 2026 | recharge, power curve, zones |

**Changes during 2026:** reduced recharge fell from 8 to 7 MJ, full-throttle recharge rose from 250 to 350 kW, and a
250 kW race curve for chosen sectors came with Issue 17 (28 April).

**Not checked at the source:**

- 2025 store limits (4 MJ out, 2 MJ in, 4 MJ swing): they are in a drawing. The first two come from the engine maker Honda.
- Shape of the Monaco curve: a picture in the FIA paper. Corner points from
  [The Race](https://the-race.com/formula-1/new-f1-engine-mode-to-cap-top-speed-potential-in-monaco/), straight between them.
- Which Monaco session has 8.5 and which 9.0 MJ: the table lost its layout. The race run uses 8.5, and never needs more
  than 6.8.
- Lowest qualifying recharge: the text reads "5 4MJ". Not used.
- Nominal tyre mass: C4.7 gives no number. 46 kg is an FIA estimate from 2024.

## Tools

| Tool | Here | Status |
|---|---|---|
| SU2 8.1.0 | yes | run again, see [CFD_GUIDE.md](CFD_GUIDE.md) |
| Gmsh 5.0.0 | yes | run, meshes of the wing |
| CadQuery 2.8.0 | yes | run: wing solid valid, volume equals section area x span, unchanged after a STEP round trip |
| OpenFOAM | in the Ubuntu archive (1912), not installed | not run. The open choice for a wing in three dimensions |
| FreeCAD, Octave | not installed, FreeCAD is not on PyPI | not run. CadQuery and SciPy do these jobs here |
| SolidWorks, ANSYS Fluent, MATLAB, Simulink | commercial, no licence | **not run**. Open choices: CadQuery or FreeCAD, SU2 or OpenFOAM, Python or Octave |
