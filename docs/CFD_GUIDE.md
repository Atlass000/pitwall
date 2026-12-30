# Wing and airflow study

Code: `pitwall/cfd/`. Results: `engineering/cfd/results.json`. Every number here is **simulated**, from solved runs of SU2 8.1.0. The V4 wing files in `engineering/` are geometry only and were never solved.

## Method

- Steady compressible flow at Mach 0.15 with the Spalart-Allmaras turbulence model (RANS).
- **Known case:** NACA 0012 at Reynolds number 6 million, on three nested structured grids, compared with [NASA's Turbulence Modeling Resource](https://tmbwg.github.io/turbmodels/naca0012_val_sa.html).
- **Wing:** an upside-down NACA 4412 at 4° and Reynolds number 1 million, over a road that moves with the air, at eight heights and in free air, on two meshes.

**A run counts as converged only if** the density residual falls by four orders of magnitude and lift and drag move by less than 0.1% over the last 200 iterations. The rule was set before the study. All 27 runs passed it.

## Does it get a known case right?

The NASA range is the lowest and highest of seven codes on an 897 by 257 grid, four times as many points as our finest.

| Angle | Cells | Lift | NASA range | Drag | NASA range |
|---|---|---|---|---|---|
| 0° | 3,584 | 0.0000 | 0 | 0.01142 | 0.00812 to 0.00830 |
| 0° | 14,336 | 0.0000 | 0 | 0.01116 | 0.00812 to 0.00830 |
| 0° | 57,344 | 0.0000 | 0 | 0.00935 | 0.00812 to 0.00830 |
| 10° | 3,584 | 1.0840 | 1.0891 to 1.1000 | 0.02419 | 0.01225 to 0.01245 |
| 10° | 14,336 | 1.0929 | 1.0891 to 1.1000 | 0.01643 | 0.01225 to 0.01245 |
| 10° | 57,344 | 1.0985 | 1.0891 to 1.1000 | 0.01365 | 0.01225 to 0.01245 |
| 15° | 3,584 | 1.4760 | 1.5446 to 1.5642 | 0.05102 | 0.02073 to 0.02159 |
| 15° | 14,336 | 1.5030 | 1.5446 to 1.5642 | 0.03035 | 0.02073 to 0.02159 |
| 15° | 57,344 | 1.5425 | 1.5446 to 1.5642 | 0.02335 | 0.02073 to 0.02159 |

**Lift: yes.** On the finest grid it is inside the range at 10° and 0.1% below it at 15°. **Drag: not yet.** It is 8 to 13% above the range and still falling with each grid, so drag in this project is too high.

## The ground effect

| Height, chords | Downforce, coarse | Downforce, fine | Change | Drag, fine |
|---|---|---|---|---|
| 0.06 | 1.393 | 1.197 | -14.1% | 0.0718 |
| 0.08 | 1.400 | 1.244 | -11.1% | 0.0655 |
| 0.1 | 1.456 | 1.298 | -10.9% | 0.0595 |
| 0.15 | 1.583 | 1.460 | -7.8% | 0.0458 |
| 0.2 | 1.550 | 1.463 | -5.6% | 0.0353 |
| 0.3 | 1.336 | 1.317 | -1.5% | 0.0255 |
| 0.5 | 1.115 | 1.108 | -0.6% | 0.0202 |
| 1.0 | 0.963 | 0.959 | -0.4% | 0.0173 |
| free air | 0.860 | 0.858 | -0.2% | 0.0157 |

Bringing the wing down from free air to 0.2 chords raises downforce by about 70%. Lower still, it falls again. This rise and fall is the known behaviour of wings near the ground.

**How far to trust it.** Above 0.3 chords the two meshes agree within 2%. At 0.2 they differ by 6%, and below that by up to 14%, so the exact values and the exact height of the peak are not settled: the coarse mesh puts it at 0.15 and the fine mesh at 0.15 to 0.2. A steady method is also least reliable there, where the flow separates.

### Version 7: a third mesh close to the road

About 55,000 cells, every size 1.4 times smaller again. Same method and same rule. Stored in `engineering/cfd/refinement.json`.

| Height, chords | Coarse | Fine | Finest | Last change | Drag, fine | Drag, finest |
|---|---|---|---|---|---|---|
| 0.06 | 1.393 | 1.197 | 1.133 | -5.3% | 0.0718 | 0.0674 |
| 0.1 | 1.456 | 1.298 | 1.261 | -2.9% | 0.0595 | 0.0547 |

- The mesh error shrinks, from 14% to 5% and from 11% to 3%. It is not gone. The values still fall, so read the downforce
  of the fine mesh below 0.15 chords as **too high by at least 3 to 5%**.
- The finest mesh keeps the shape: less downforce at 0.06 than at 0.1. It was not run at 0.15 and 0.2, so the place of the peak
  is still open.
- The run at 0.06 was cut by a restart of the machine after 3,088 iterations. It had met the rule, though barely: the residual
  had fallen by 4.002 orders where 4 are needed. 600 more iterations from its solution moved downforce by 0.03%.
- **Repeat:** the coarse case at 0.06 was solved again from nothing, with the same solver file. Lift and drag agree with the stored
  values to all ten digits, so the stored study can be reproduced on this machine.

## What it is not

Two-dimensional, one element, no end plates, wheels or car. It shows why ride height matters. It does not describe any real front wing, and no other model in Pitwall uses these numbers.

## Run it

Install [SU2](https://github.com/su2code/SU2/releases), set `SU2_RUN` to the folder that holds `SU2_CFD`, then:

```
pip install -e ".[cfd]"
python -m pitwall.cfd.study 2
```

Finished cases are skipped, so it can stop and resume. The full study took 4.6 hours of solver time on a busy two-core machine. Without SU2 it stops with a message and writes nothing.

**Other tools.** Gmsh makes the meshes. CadQuery 2.8.0 built the same wing as a solid with a span of 1.8 m: valid, with a volume equal to section
area times span. OpenFOAM (free) is the next step for a wing in three dimensions and was **not run**. ANSYS Fluent and SolidWorks
need a licence and were **not run**.
