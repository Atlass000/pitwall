# Hybrid energy model

Code: `pitwall/engineering/energy.py`. The table below is generated from `energy.SOURCES`.

## Regulation limits

Read on 2026-12-23. Issue 21 (2026-10-19) was the newest Section C listed by the
[FIA](https://www.fia.com/regulation/category/110). The PDFs were read through a web-fetch tool that summarises
extracted text; strike-outs and diagrams are not visible, so check the originals before relying on a limit. "Verified" means that the linked document states it.

### 2026

| Limit | Value | Article | Status | Note |
|---|---|---|---|---|
| ERS-K DC power | 350 kW | [C5.2.7, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified |  |
| Propulsion taper, normal | 1800-5v below 340; 6900-20v to 345; then 0 (kW, km/h) | [C5.2.8 i, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified | 350 kW up to 290 km/h follows from the formula |
| Propulsion taper, overtake | 7100-20v below 355; then 0 (kW, km/h) | [C5.2.8 ii, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified |  |
| Race/Sprint, FIA-specified sectors | 250 kW below 310; then the normal taper | [C5.2.8 iii, in Issue 17, absent in the Issue 16 text read](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_17_-_2026-04-28.pdf) | verified | Not applied by default: the sector list for Melbourne is not known |
| Store swing on track | 4 MJ | [C5.2.9, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified |  |
| Recharge per lap | 8.5 MJ, +0.5 MJ under B7.2 | [C5.2.10, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified |  |
| Recharge where little can be harvested | 8 MJ, changed to 7 MJ | [C5.2.10 i, Issue 16 and Issue 19](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_19_-_2026-06-25.pdf) | verified | 8 MJ in Issue 16: https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_16_-_2026-02-27.pdf ; 7 MJ explained in https://fia.com/news/refinements-2026-fia-formula-1-regulations-agreed-all-stakeholders |
| Lowest qualifying recharge | 5 MJ in Issue 19; Issues 20 and 21 read as 4 MJ | [C5.2.10 ii](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | unverified | The extracted text prints '5 4MJ', probably 5 struck out. Not used in the model |
| Melbourne recharge | 7 qualifying, 8 race, 8.5 practice (MJ) | [FIA PU information, 2026-03-05](https://www.fia.com/system/files/decision-document/2026_australian_grand_prix_-_power_unit_information.pdf) | verified | The FIA table lists the values; which session is which comes from https://www.autosport.com/f1/news/f1-melbourne-fia-cuts-recoverable-energy-in-qualifying-to-stop-extreme-tactics/10802294/. Set before the April changes |
| Monaco propulsion curve, Rev 1 | 350 kW to 200 km/h, 0 at 300; overtake 150 kW at 300, 0 at 310 | [FIA PU information, document 4, 2026-06-03](https://www.fia.com/system/files/decision-document/2026_monaco_grand_prix_-_power_unit_information.pdf) | verified (press) | The FIA document names the curve and shows it as a picture that could not be read. The corner points come from https://the-race.com/formula-1/new-f1-engine-mode-to-cap-top-speed-potential-in-monaco/. The straight lines between them are assumed |
| Monaco recharge | 8.5 once and 9.0 four times (MJ) | [FIA PU information, document 4, 2026-06-03](https://www.fia.com/system/files/decision-document/2026_monaco_grand_prix_-_power_unit_information.pdf) | verified | The table layout was lost in the text. The model takes 8.5 for the race without overtake, which matches C5.2.10 and its extra 0.5 MJ. That reading is an inference |
| Monaco active aerodynamics | no activation zone, so corner mode all lap | [press report on the FIA decision](https://the-race.com/formula-1/new-f1-engine-mode-to-cap-top-speed-potential-in-monaco/) | verified (press) |  |
| Active aerodynamics | two modes, change within 400 ms, straight mode only in activation zones | [C3.10.10, C3.11.6, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified | Drag and downforce of each mode are not regulated |
| Minimum mass without fuel | 726 kg qualifying, 724 kg race, each plus the nominal tyre mass | [C4.1, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified | C4.7 gives no number for the tyre mass |
| MGU-K torque | 500 Nm at crankshaft speed | [C5.2.11, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified | Not simulated: no gears |
| MGU-K at the start | only above 50 km/h, with exceptions | [C5.2.12, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified |  |
| Brake discs | 34 mm thick; 325-345 mm front, 260-280 mm rear | [C11.3.2-3, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified |  |
| Race distance | fewest laps above 305 km, Monaco 260 km | [B2.5.2, Section B Issue 09 (2026-10-01)](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_b_sporting_-_iss_09_-_2026-10-01.pdf) | verified |  |
| Full-throttle recharge (superclip) power | 250 kW, raised to 350 kW | [FIA news, April 2026](https://fia.com/news/refinements-2026-fia-formula-1-regulations-agreed-all-stakeholders) | verified |  |
| DC to shaft correction | 0.97 | [C5.2.21, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified | A fixed policing factor; the model uses it as the MGU-K efficiency (assumption) |
| Fuel energy flow | 3000 MJ/h | [C5.2.3, Issue 21](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf) | verified | The race run compares the fuel power of its engine with this |
| MGU-H | none | [F1 / FIA summary](https://www.formula1.com/en/latest/article/the-inside-scoop-on-the-2026-power-unit-regulations.68izKQ2tn1voQPWvgLVMXN) | verified |  |

### 2014-2025 (checked against the 2025 rules)

| Limit | Value | Article | Status | Note |
|---|---|---|---|---|
| Minimum mass without fuel | 800 kg | [4.1, Issue 03](https://www.fia.com/sites/default/files/documents/fia_2025_formula_1_technical_regulations_-_issue_03_-_2025-04-07.pdf) | verified |  |
| Fuel flow | 100 kg/h; below 10,500 rpm 0.009 rpm + 5.5 | [5.2.3-4, Issue 03](https://www.fia.com/sites/default/files/documents/fia_2025_formula_1_technical_regulations_-_issue_03_-_2025-04-07.pdf) | verified |  |
| MGU-K torque | 200 Nm at crankshaft speed | [5.3.3, Issue 03](https://www.fia.com/sites/default/files/documents/fia_2025_formula_1_technical_regulations_-_issue_03_-_2025-04-07.pdf) | verified | Not simulated: no gears |
| Energy store mass | 20 to 25 kg | [5.5.3, Issue 03](https://www.fia.com/sites/default/files/documents/fia_2025_formula_1_technical_regulations_-_issue_03_-_2025-04-07.pdf) | verified |  |
| MGU-K power | 120 kW | [5.3.3, Issue 03](https://www.fia.com/sites/default/files/documents/fia_2025_formula_1_technical_regulations_-_issue_03_-_2025-04-07.pdf) | verified |  |
| Power monitoring correction | 0.95 | [5.3.2, Issue 03](https://www.fia.com/sites/default/files/documents/fia_2025_formula_1_technical_regulations_-_issue_03_-_2025-04-07.pdf) | verified | Used as the MGU-K efficiency (assumption) |
| Store to MGU-K | 4 MJ per lap | [energy flow diagram referenced by 5.3.2](https://global.honda/en/tech/motorsports/Formula-1/Powertrain_MGU-H_MGU-K/) | verified (manufacturer) | The FIA diagram is an image that could not be read. FIA's 2014 leaflet shows 4 and 2 MJ per lap: https://www.fia.com/sites/default/files/news/files/FIA-leaflet-2014-A5-light.pdf |
| MGU-K to store | 2 MJ per lap | [energy flow diagram referenced by 5.3.2](https://global.honda/en/tech/motorsports/Formula-1/Powertrain_ESS/) | verified (manufacturer) |  |
| Store swing on track | 4 MJ | [energy flow diagram referenced by 5.3.2](https://www.fia.com/sites/default/files/documents/fia_2025_formula_1_technical_regulations_-_issue_03_-_2025-04-07.pdf) | unverified |  |
| MGU-H energy flow | unlimited | [FIA 2014 leaflet](https://www.fia.com/sites/default/files/news/files/FIA-leaflet-2014-A5-light.pdf) | verified | The 60 kW used in the model is assumed |

**Changes during 2026.** The rules did change. In April the FIA announced a lower reduced recharge figure (8 to 7 MJ),
stronger full-throttle recharge (250 to 350 kW) and 250 kW race deployment outside key acceleration zones. Article
C5.2.8 iii with the 250 kW curve appears in Issue 17 (2026-04-28).

## Model

- Deployment, DC: `P(v) = min(350, 1800 - 5v)` kW, then `6900 - 20v` from 340 to 345 km/h. 2025: 120 kW at the shaft.
- Losses: MGU-K 0.97 (2026) or 0.95 (2025); store 0.97 each way (assumed).
- Recharge from braking (60 % of braking power within MGU-K reach, assumed), from spare engine power at part load, and
  for 2026 from the engine at full throttle (superclipping). All count towards the lap limit. The first two cost no
  lap time in this model, but part-load recharge burns fuel, which is not limited here.
- 2025 only: 60 kW from the MGU-H at full engine power (**assumed**). With 0 kW the optimal lap is 86.5 s.
- Each lap is charge-neutral: the store ends where it starts. A qualifying lap that drains the store would be faster.

## Deployment strategies

- `none`: engine only. `greedy`: full power whenever the store has charge.
- `optimal`: minimises lap time with an energy price (co-state). The adjoint of the lap gives the seconds saved per
  joule added at each point: high at slow corner exits, falling along the straight, zero once a braking point sets the
  speed. The car deploys where that value exceeds the price and superclips where it is well below. Bisection finds the
  price that balances the store; ten sweeps update the value, and the best lap is kept.

This finds a good local solution, not a proven global optimum. A 12,000-step random search over deployment plans, with
energy charged at the final price, lowered the priced time by 0.002 s (2025) and 0.08 s (2026 qualifying).

## Results, Albert Park

| MJ per lap, optimal | 2025 | 2026 qualifying | 2026 race |
|---|---|---|---|
| Deployed (DC) | 4.87 | 6.59 | 7.53 |
| Recharge: braking / part load / superclip | 0.83 / 1.17 / 0 | 4.31 / 2.69 / 0 | 4.65 / 2.71 / 0.64 |
| Recharge limit | 2.0 | 7.0 | 8.0 |
| MGU-H (assumed 60 kW) | 3.02 | - | - |
| Store swing (limit 4) | 1.20 | 2.28 | 2.67 |
| Gain over greedy | 0.21 s | 0.51 s | 0.66 s |

Lap times and sensitivities are in [PHYSICS.md](PHYSICS.md).

Checks in `tests/test_engineering.py`: work at the wheels balances within 0.1 % of engine energy; the store balance
closes within 1 J; drift over the lap is at most 3 kJ; charge stays inside 0 to 4 MJ (tolerance 100 J); recharge and power limits hold
(power within 1.5 kW, because the taper is read while the step converges).

For 2026, sensitivities hold the value profile fixed and re-solve the price. Full re-optimisation gave the same signs
and values within about 5 %.

## Not modelled

Overtake mode in the lap (the curve is available in `deploy_limit_kw`), the 250 kW race sectors (Melbourne list not
known), power ramp-rate limits (Art. C5.12), the 500 Nm torque limit, fuel flow, store temperature and ageing, and
2014-2025 tricks that route extra energy through the MGU-H.
