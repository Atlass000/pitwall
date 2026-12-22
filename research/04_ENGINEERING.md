# Engineering lab • two independent experiments

A race predictor can be developed without team CAD, CFD or battery data. Treat physics as a separate, reproducible study with its own uncertainty. Before using an engineering feature in race predictions, demonstrate that it can be estimated at the cut, has a defensible link to the actual car, and improves out-of-time validation. Generic wing coefficients cannot identify team setup.

## A. Variable front and rear wings

**Delivered geometry.** From the project root run `python engineering/wings.py`. Open `engineering/wings.scad` in OpenSCAD, change the four angles at the top and render. The three STL assemblies are generated directly by the same Python parameterization. STL is unitless. Set import units to **metres**. The OpenSCAD geometry and SOLIDWORKS curve files are in **millimetres**. Check front span is 1.78 m before meshing. Main elements and flaps are individual closed solids. This simplified design omits endplates, mounts, actuators, wheels, floor and chassis. It is an academic model, with no claim of FIA compliance.

| Element | Chord m | Span m | LE origin (x,z) m | Camber / thickness ratio | Angle straight / balanced / corner |
|---|---:|---:|---|---|---|
| Front main | .300 | 1.780 | (0,.180) | .03 / .12 | 3 / 3 / 3° |
| Front flap | .140 | 1.620 | (.315,.245) | .04 / .11 | 5 / 13 / 22° |
| Rear main | .320 | 1.010 | (3.600,.770) | .04 / .13 | 5 / 5 / 5° |
| Rear flap | .155 | .970 | (3.940,.870) | .04 / .12 | 8 / 17 / 28° |

Coordinates are x downstream, y across the car, z up. Raising the trailing edge corresponds to positive geometric rotation in the x–z plane. For normalized chord u, the section uses parabolic camber −4mc·u(1−u) plus/minus the closed trailing edge NACA-style thickness polynomial in `wings.py`. This is a custom section, not the exact NACA four-digit construction. Chord stations are cosine spaced. Rotations pivot around the leading edge. Check slot throat, overlap, ground clearance and hinge sweep after any parameter change. A larger flap angle can separate flow and reduce downforce. Do not assume the mode name predicts its measured performance.

### Build a native SOLIDWORKS version

1. Create an MMGS part for each element. Import its *_curve_mm.txt using Curve Through XYZ Points. Coordinates describe a local profile in the XZ plane. If closed-point import fails, remove the repeated final point and close the converted sketch with coincident endpoints. Check units and spline curvature before extrusion.
2. Convert the curve into a closed sketch on the profile plane. Mid-plane extrude along y to the specified span. Add a reference axis through the leading edge parallel to the span. Set named dimensions for chord scale, span, hinge offset and angle. If using external points, regenerate them after changing the chord.
3. Bring all four parts into an assembly. Place the hinge axes using the listed x,z origins. Constrain translation and use an angle mate per element. Create configurations Straight, Balanced, Corner via a design table. Run interference and clearance checks at every intermediate position.
4. Export individual neutral STEP solids with stable part names and one reference assembly. Use each native part to assign separate solver wall zones. The package contains source curves and parametric CAD code. No native SLDPRT/SLDASM, STEP, solved Fluent case or certified F1 part was produced.

### Governing equations and force accounting

For incompressible flow, ∇·u=0 and ρ(∂u/∂t + u·∇u)=−∇p+μ∇²u+modeled turbulent stresses. A RANS closure models unresolved turbulence. Use a steady k–ω SST baseline and check unsteady behavior for separated cases. Force is the surface integral of pressure and viscous traction with a consistent outward normal. In incompressible OpenFOAM versions pressure can be kinematic (m²/s²). Confirm whether to multiply by density. Avoid double conversion.

```text
q = ½ ρ V²                         Pa
Re = ρ V c / μ                    dimensionless
Cp = (p − p∞) / q
CD = F_parallel / (q Sref)
Cdown = −Fz / (q Sref)            positive for downforce
efficiency = Cdown / CD
front balance = Fdown_front / (Fdown_front + Fdown_rear)
drag power = F_parallel V
```

At ρ=1.20 kg/m³ and V=60 m/s, q=2160 Pa. For an illustrative Sref=1.5 m², CD=.30 and Cdown=1.20 the algebra gives 972 N drag, 3888 N downforce and 58.32 kW drag power. These coefficients are hypothetical. With a 0.30 m chord and μ=1.8×10⁻⁵ Pa·s, Re≈1.2 million. Mach at 80 m/s is around .23 for 343 m/s sound speed. Check local acceleration before assuming negligible compressibility. At yaw, project force onto the freestream direction, and record side force as well. Use the same area and moment origin for every run.

### Reproducible CFD plan

`engineering/cfd_plan.csv` contains 54 unsolved cases. There are 3 configurations × 3 speeds × 2 yaw settings × 3 mesh grades. Start with a single isolated section or wing and a published airfoil validation case before the paired assembly. Separate geometry and numerical sensitivity.

1. **Domain.** Start roughly 10 reference chords upstream, 20 downstream of the rearmost trailing edge and 10 to the sides and top, then enlarge and compare. Check blockage and wake recovery. Ground plane z=0 moving with road velocity in vehicle coordinates. Use full span for yaw. Symmetry is valid only for symmetric zero-yaw cases. Use no slip on the wings, defined freestream velocity and turbulence inputs, pressure outlet and compatible far-field conditions. At yaw distinguish crosswind from vehicle velocity.
2. **Grid.** Refine leading edge, slots, trailing edge, ground gap and wake. For wall-resolved SST target y+ near 1 with prism layers and a smooth transition. Estimate first cell center y = y+·ν/uτ, uτ≈V√(Cf/2). For ν=1.5×10⁻⁵, V=60 and Cf=.004, y≈5.6 μm. First layer thickness is about 2y for a centered cell. Measure actual y+ across all surfaces and adjust. Do not combine this target blindly with wall functions. Record cell count, growth, skew, nonorthogonality and layer coverage.
3. **OpenFOAM.** Pick one distribution and version. Copy an installed matching external-aero tutorial as a baseline. Replace surfaces, units, boundary files, cell refinement, wall names and reference quantities. Typical sequence is surfaceCheck, blockMesh, feature extraction appropriate to release, snappyHexMesh, checkMesh and a steady solver such as simpleFoam or the corresponding foamRun module. Use forces and forceCoeffs function objects. Set dragDir along flow, liftDir along +z, pitchAxis along y, CofR, magUInf, Aref, lRef and rho consistently. Extract front and rear separately. Inspect residuals, surface Cp, vector slices, streamlines, separation and wake velocity in ParaView.
4. **Ansys Fluent.** Repair CAD, create an enclosure, subtract solids and label walls. Generate boundary layers, inspect quality and check scale. Use pressure-based, double precision, SST and consistent turbulence/road inputs. Establish stable flow, refine discretization to second order and monitor drag, lift and pitch moment separately. Export surface pressures and plane velocity fields with units. Match freestream and references to OpenFOAM. Agreement of two solvers is a cross-check, not experimental validation.
5. **Convergence.** Example study gates are mass imbalance below .1% of inlet flow, force drift below .5% over the last suitable window, acceptable residual trends and medium/fine force changes below 2%. Set tolerances to the actual design question. If forces oscillate, switch to transient analysis, demonstrate time-step independence and average over multiple flow-through times. For three systematically refined grids with ratio r>1 and monotone convergence, p≈ln| (f_coarse−f_medium)/(f_medium−f_fine) |/ln r. Fine-grid GCI≈1.25·|(f_fine−f_medium)/f_fine|/(r^p−1). Flag near-zero or oscillating cases where this formula is unreliable.
6. **Optimization.** First measure front and rear independently. Vary flap angles, slot gap, ride height, yaw and speed with a designed experiment. Fit a surrogate with withheld configurations. Minimize estimated lap time or drag power subject to required downforce, balance window, stall margin, legal modes and actuator limits. Report a Pareto curve. Verify the selected point and nearby perturbations with independent higher-resolution solves. A wing-only steady calculation cannot predict a full car through transient corners.

**Simplified link to lap time.** For a constant-radius corner with constant friction μ_t, m v²/R ≤ μ_t(mg+½ρS Cdown v²). Solve v² ≤ μ_t mg/(m/R−½μ_tρS Cdown) only when the denominator is positive. This surrogate ignores tyre load sensitivity, combined slip, suspension motion and power limits. A nonpositive denominator signals breakdown of the assumptions. For a straight integrate m dv/dt=F_drive−F_drag−F_rolling. Impose a verified legal wing-mode schedule and power constraints. Do not infer 2026 active wing status from a legacy DRS code.

## B. GER 315 • regenerative braking and battery state

**Run** `python engineering/energy.py` and open `engineering/battery.svg`. The CSV logs every 0.1 s. Run `engineering/verify_energy.m` in MATLAB for a separate numerical reconstruction. The Python simulation and SVG were executed locally. MATLAB execution remains unverified.

The pedagogical lap is a prescribed speed trace, 4,360.2 m in 80 s, beginning and ending at 42 m/s. It assumes 800 kg, air density 1.20 kg/m³, CD·A=1.0 m², Crr=.015, capacity 4 MJ, SoC bounds 12–92%, initial 60%, 60% recoverable braking share before caps, 200 kW mechanical regeneration, 220 kW mechanical assist, and charge/discharge efficiencies .86/.91. These are illustrative design choices, not current F1 limits. Check FIA technical rules before any regulatory simulation.

```text
ΔK = ½m(v_next²−v²)
W_road = (½ρ CD A v_mid² + Crr m g) Δs
W_wheel = ΔK + W_road                     add mg Δheight for a gradient
B = max(0, −W_wheel)
harvest = min(0.6 B, P_regen Δt, (E_max−E)/η_charge)
assist = min(f max(0,W_wheel), P_assist Δt, (E−E_min)η_discharge)
E_next = E + η_charge harvest − assist/η_discharge
friction braking = B − harvest
```

For braking from 80 to 40 m/s an 800 kg mass loses 1.92 MJ of kinetic energy. Air and rolling losses use part of that energy before the generator. With two seconds and a 200 kW mechanical recovery cap, at most .40 MJ reaches the generator and at most .344 MJ enters the battery under this efficiency assumption. A nearly full battery could accept less.

**Computed experiment.** A sweep of 101 constant deployment fractions maximizes mechanical assist with terminal SoC at least initial SoC. The best tested fraction is .14. The lap has 11.100 MJ brake demand, 7.131 MJ friction braking, 3.413 MJ stored, 3.216 MJ withdrawn and 2.927 MJ mechanical assistance. The battery ends at 64.922%. Net stored energy change ≈.197 MJ, consistent with 4 MJ × .04922. The optimum depends on discretization. It is not a minimum-time strategy. At prescribed speed the speed trace is identical for all candidates.

**Next engineering study.** Use ω_motor=gear ratio·wheel speed/radius, torque T=P/ω with a low-speed torque cap and efficiency surfaces η(ω,T). Limit driven-axle regeneration by load transfer, tyre grip and brake balance. Add internal resistance, open-circuit voltage V_oc(SoC,T), I²R heating, charge acceptance and cooling. Solve P_terminal=V_oc I−I²R with sign and feasibility checks. Add motor torque and inverter limits, thermal derating, event-specific legal energy constraints and terminal charge target. For optimal control discretize distance and state (speed, stored energy, component temperature). Minimize ΣΔs/v plus terminal penalties using dynamic programming or direct collocation. Simulate multiple laps to expose strategies that borrow energy from the next lap. Validate with logged battery measurements only when legally available. Estimated SoC is a modeled scenario and must be labeled accordingly.
