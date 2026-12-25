# Engineering agent, roles 12, 13 and 14

## Done
- **Race model** (`pitwall/engineering/race.py`): one car, 1 to 200 laps, on 26 public outlines. Four-wheel load transfer, friction ellipse, magic-formula slip, fuel, wear, tyre, disc and battery heat, charge, 2025 and 2026 limits, two-state active aerodynamics.
- **Estimated racing line** (`track.racing_line`): least squared curvature inside an assumed width.
- **Endpoint** `/api/v1/engineering/race`, with `/options` and `/study`. One run at a time, 32 answers cached, 2 to 10 s each.
- **Page part** `StintView` in `web/src/stint.tsx`, no props.
- **FIA limits** read again at fia.com. The Monaco 2026 power curve and recharge are new.
- **CFD:** one case repeated, two finer meshes near the road.

## Repeat
```
python -m pitwall.engineering.study          # 5 minutes, writes reports/engineering_v7.json
python -m pytest tests/test_engineering.py tests/test_cfd.py
```

## Results (simulated)
| | |
|---|---|
| Monaco, 78 laps, one stop | 6154.5 s with 2025 rules, 6252.6 s with 2026 rules |
| 44, 78, 90, 100, 150 laps, both rules | all 10 runs pass every check |
| Energy per lap, drift over 100 laps | closes below 0.001 J, below 0.0000001 s |
| 600 against 2400 steps | 0.10 % and 0.07 % of race time |
| Error against real fastest laps | Monaco +3.9 to +8.3 %, Melbourne +13.5 and +15.2 % |
| Sideways acceleration, Melbourne sample | 3.15 g in the model, 3.80 g measured on a drying track (99th percentile) |
| Wing, third mesh | downforce -5.3 % at 0.06 chords, -2.9 % at 0.1. Before: -14.1 and -10.9 % |
| Repeat of a stored CFD case | the same to all ten digits |

## What failed or stays weak
- **Not validated.** Median laps at Monaco agree within 2 %, but by chance: the assumed width moves the lap by 18 s between 0 and 5 m.
- The energy sum closes by construction. The independent evidence is the limits and the closed-form tests.
- No convergence order can be given for lap or race time. The changes with the step are not even.
- The optimised electric plan is 0.01 to 0.21 s slower over a Monaco race than using the motor whenever possible, because the battery is always full there.
- Temperatures and wear rest on assumed constants. The two wear constants were set to TYRES.md, so their agreement is no evidence.
- The older lap model gives the motor 60 % of braking power, where load transfer supports about 40 %. Left as it is, to keep its published numbers.
- While building, the tests caught a rounding fault in the lateral limit with almost no load transfer. Fixed.

## Open
OpenFOAM in 3D, ride height, track height, gears and torque limits, ramp rates of C5.12, wing at 0.15 and 0.2 chords on the third mesh. FIA values not checked at the source are listed in docs/ENGINEERING_VALIDATION.md.

## Changes outside my files
`pitwall/api.py`: import and one `include_router` line for `routes_physics`. docs/ENERGY_SYSTEMS.md is said to be generated from `energy.SOURCES`, which has 13 new rows. It needs a refresh by its owner.
