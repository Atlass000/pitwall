# Lap simulation physics

Code: `pitwall/engineering/track.py`, `vehicle.py`. Energy model: [ENERGY_SYSTEMS.md](ENERGY_SYSTEMS.md).
SI units. Drag and downforce of the car are input numbers. The solved flow in
[CFD_GUIDE.md](CFD_GUIDE.md) is a single wing in two dimensions and does not feed this model.

## Status

There are two models. The **lap model** below is a point mass and serves the page for one lap. The **race model**, at the
end of this page, is newer and carries fuel, wear, heat and charge through a whole race. Checks and errors of both are in
[ENGINEERING_VALIDATION.md](ENGINEERING_VALIDATION.md).

The lap model is checked against closed-form results and conservation laws. It is **not validated** against a real lap:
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

Helpers not used by the lap model: magic-formula lateral force `F = D sin(C atan(Bx - E(Bx - atan Bx)))`, and a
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

## Not modelled by the lap model

Racing line, transients, gears, engine torque curve, tyre temperature and wear, wind, gradient, banking, kerbs,
suspension, DRS and 2026 active aerodynamics.

## The race model

Code: `pitwall/engineering/race.py`, limits in `vehicle.envelope`. Endpoint: `GET /api/v1/engineering/race`. Everything
is **simulated on an estimated line**.

**Line.** The public outline from `circuits.json`, smoothed with 8 m, then the line of least squared curvature within 3 m
each side. Moving a point by n changes curvature by about `n'' + k^2 n`, so this is a least-squares problem with bounds.
The 3 m are assumed: a 10 m street, minus a 2 m car, minus a margin of 1 m each side.

**Four wheels.** With wheel loads `Fz` and friction `mu(Fz) = mu0 [1 - s (Fz - 4000)]`:

- Sideways: load `roll * m ay h / track` moves to the outer wheel. An axle then grips
  `mu0 [(1 + 4000 s) N - s (N^2/2 + 2 dN^2)]`. Both axles must carry their share of `m ay`, and the weaker one decides.
- Lengthways: load `m ax h / L` moves forward when braking and back when driving. Drive is on the rear axle only.
- Both together: `(Fx/Fx_max)^2 + (Fy/Fy_max)^2 <= 1`.
- Slip: the magic formula turned round, `slip/slip_peak = tan(asin(use)/C) / tan(pi/(2C))`, C = 1.9, peaks at 8.5 degrees
  and 0.105 (published). Slip times force is friction heat. It also slows the car, so the energy balance stays closed.

**States**, all carried from lap to lap:

| State | Equation | Basis |
|---|---|---|
| Fuel, kg | burn = engine work / (efficiency x 43 MJ/kg) | efficiency 0.48 (2026) and 0.46 (2025) from the FIA fuel flow and published power, assumed equal at part load |
| Tyre wear | grip x [1 - 0.063 (1 - exp(-W / 70 MJ))], W = sliding work of the axle | two constants set to the measured wear curve in TYRES.md |
| Tyre temperature | C dT/dt = 0.5 x friction + flexing - hA (T - air) | assumed |
| Tyre grip against heat | 3 % lost 40 K from 100 C, growing with the square | assumed |
| Disc temperature | m c dT/dt = brake power - air cooling - radiation | size from FIA limits, the rest assumed |
| Battery charge | 0.97 each way, swing 0 to 4 MJ, recharge limit per lap | limits: ENERGY_SYSTEMS.md |
| Battery temperature | C dT/dt = losses - UA (T - 35 C) | assumed |

**Braking split.** The front and rear shares follow the wheel loads, about 60 to 40. The electric motor takes what it may
from the rear axle, and the discs take the rest. The lap model instead assumes that 60 % of braking power is within reach
of the motor. With load transfer the share is nearer 40 %, so the lap model recovers too much energy under braking.

**Active aerodynamics, 2026.** Two states: corner, and straight with drag x 0.65 (FIA's -55 %) and downforce x 0.5
(assumed). They change at once, and the wings close when the driver lifts. Straights of 3 s or more are assumed to be the
zones, because the FIA zones are not in this project. Monaco 2026 had none, so the wings stay shut there.

**Steps.** 600 per lap, about 5.5 m at Monaco. Grip and mass are refreshed once per lap, at the point furthest from any
braking. Temperatures use the exact solution over each step.

**Left out:** traffic, height, wind, banking, gears and torque limits, the ramp rates of C5.12, ride height, transients.
Ride height matters, but the only evidence here is a single wing in two dimensions, which does not describe a car.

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
