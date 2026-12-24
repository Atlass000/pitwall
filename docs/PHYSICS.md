# Lap simulation physics

Code: `pitwall/engineering/track.py`, `vehicle.py`. Energy model: [ENERGY_SYSTEMS.md](ENERGY_SYSTEMS.md).
SI units. Drag and downforce of the car are input numbers. The solved flow in
[CFD_GUIDE.md](CFD_GUIDE.md) is a single wing in two dimensions and does not feed this model.

## Status

The model is checked against closed-form results and conservation laws. It is **not validated** against a real lap:
its lap times are 5 to 6 s slower than the fastest comparable dry race laps. No parameter was tuned to close that gap.

## Track geometry

Source: OpenF1 positions, session 9693 (2025 Australian GP race), five minutes from 04:40 UTC.

- The track was green (all clear at 04:35, DRS enabled at 04:42) but drying after rain, on intermediate tyres. Laps
  took 91 to 96 s. Speeds from this window are not dry pace, so only the geometry is used.
- 39 complete laps from 17 cars, 14,275 points. Lateral scatter between cars is about 0.02 m, far below real driving
  differences, so the feed looks snapped to one reference line. It is not a racing line and gives no track width.
- Laps are aligned by distance, reduced to a median point every 4 m, joined with a periodic cubic spline and smoothed
  with a Gaussian of 8 m. Curvature is `k = (x'y'' - y'x'') / (x'^2 + y'^2)^1.5`, from spectral derivatives.

| Check | Result |
|---|---|
| Length | 5231.8 m against the official [5278 m](https://www.formula1.com/en/racing/2025/Australia/Circuit.html): -0.88 % |
| Distance from integrated car speed (independent) | 5236.1 m |
| Total turning | -1.000 turn (closed, clockwise) |
| Smallest radius | 25.6 m |

The length was not rescaled. Rebuild: `python -m pitwall.engineering.track <session folder>`.

## Vehicle model

Quasi-steady point mass, 600 equal steps:

- Vertical load `N = m g + 0.5 rho ClA v^2`; drag `D = 0.5 rho CdA v^2`; rolling loss `Crr N`.
- Tyre: `mu(Fz) = mu0 [1 - s (Fz - 4000 N)]`, Fz per wheel.
- Corner speed: `m v^2 |k| = mu(N/4) N`, a quadratic in `v^2` solved exactly.
- Friction ellipse: `(Fx/Fx_max)^2 + (Fy/Fy_max)^2 <= 1`. Braking uses all four wheels. Traction uses the rear axle
  with longitudinal load transfer.
- Power: `Fx v <= driveline * (P_engine + P_electric(v))`.
- Kinetic energy is integrated backwards for braking and forwards for traction. Both passes start at the slowest
  apex, where speed is known, so the lap closes without iteration.

Helpers not used by the lap solver: magic-formula lateral force `F = D sin(C atan(Bx - E(Bx - atan Bx)))`, and a
steady bicycle model with lateral load transfer (wheel loads, slip angles, steer, understeer). The point mass ignores
lateral transfer, so it overstates cornering grip.

## Parameters

| Parameter | 2025 | 2026 | Kind |
|---|---|---|---|
| Mass, kg | 805 | 777 | Regulation minimum + assumed 5 kg fuel; 2026 also uses FIA's 46 kg tyre estimate |
| CdA, m2 | 1.35 | 0.945 | Published for a pre-2014 car [1]; 2026 assumed 0.70 x |
| ClA, m2 | 4.5 | 3.15 | Published for a pre-2014 car [1]; 2026 assumed 0.70 x, from FIA's -30 % [2] |
| mu at 4000 N | 1.625 | 1.625 | Published [1] |
| Engine, kW | 555 | 400 | Published [3] |
| Driveline efficiency / Crr | 0.97 / 0.015 | same | Assumed |

FIA also states 55 % less drag for 2026 [2], without the wing mode. Full lists with sources: `Car.table()` or
`lap()["provenance"]`.

## Results, Albert Park

| Lap time, s | 2025 | 2026 qualifying (7 MJ) | 2026 race (8 MJ) |
|---|---|---|---|
| Engine only | 87.74 | 91.95 | 91.95 |
| Greedy deployment | 85.61 | 88.01 | 87.84 |
| Optimal deployment | 85.41 | 87.50 | 87.18 |

| Sensitivity, optimal, qualifying | 2025 | 2026 |
|---|---|---|
| Mass | +0.026 s/kg | +0.030 s/kg |
| CdA | +5.3 s/m2 | +4.7 s/m2 |
| ClA | -2.2 s/m2 | -3.4 s/m2 |
| mu | -22 s per unit | -25 s per unit |
| Engine power | -0.018 s/kW | -0.018 s/kW |

**Comparison with real laps.** The 2025 race never gave a representative dry lap (rain, mixed tyres; best 82.167 s).
Fastest dry race laps in the local OpenF1 data: 79.813 s in 2024 (session 9488) and 82.091 s in 2026 (session 11234).
The 2025 model is 5.6 s slower than the first; the 2026 race model is 5.1 s slower than the second. Fuel, tyres and
energy use of those laps are unknown, so this is a rough comparison, not validation. Likely causes: old aerodynamic
data and a reference line that is tighter than the driven racing line.

## Numerical and input uncertainty

- Grid: 600 points gives 85.41 s (2025, optimal); 2400 points gives 85.25 s.
- **Curvature smoothing dominates.** Engine-only 2025 lap: 89.6 s with 4 m smoothing, 87.7 s with 8 m, 86.5 s with
  12 m. Trust differences between set-ups more than absolute times.
- 2026 CdA from 0.61 (FIA's -55 %) to 1.35 m2 moves the lap from 85.9 to 89.8 s.

## Not modelled

Racing line, transients, gears, engine torque curve, tyre temperature and wear, wind, gradient, banking, kerbs,
suspension, DRS and 2026 active aerodynamics.

## Sources

1. Perantoni and Limebeer, vehicle and tyre data appendix:
   https://scispace.com/pdf/optimal-control-for-a-formula-one-car-with-variable-1apsj33a09.pdf ; also Limebeer,
   Perantoni and Rao (tyre peaks, axle positions):
   https://ora.ox.ac.uk/objects/uuid:db0437cc-0b4f-495d-96d5-524ea4bfda5e/files/m0745125c68504d40553beb40568db35a
2. FIA, 2026 rules presentation: https://fia.com/node/51855
3. Formula 1, 2026 power unit article:
   https://www.formula1.com/en/latest/article/the-inside-scoop-on-the-2026-power-unit-regulations.68izKQ2tn1voQPWvgLVMXN
4. Minimum mass: FIA 2025 Technical Regulations Issue 03, Art. 4.1; FIA 2026 Section C Issue 21, Art. C4.1 (links in
   ENERGY_SYSTEMS.md).
