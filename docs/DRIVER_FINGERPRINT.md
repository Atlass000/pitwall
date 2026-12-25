# Driver fingerprint

**Question.** Can a driver be told from the way a race was driven, or do the numbers only show the car?

This part was written and committed before any identification score was computed. Only the size and the spread of the inputs had been looked at.

## What the data can carry

- Lap times, sector times and three speed traps for 93 races, 2023 to 2026. Everything below uses these.
- Tyres, weather and race control for the 47 races of 2025 and 2026 only.
- Car telemetry for 40 whole laps of one race. It cannot show how anybody drives. It is looked at separately, marked exploratory, and never enters the fingerprint.

So this is a fingerprint of **lap and sector times**. It says nothing about braking points or throttle.

## Which laps count (written first)

A lap is left out when one of these holds, checked in this order: it has no time, it is lap 1, it enters or leaves the pits, the field was more than 10% slower than on its quick laps or a safety car, virtual safety car or red flag touched the lap, it was driven on intermediates or full wets, or it is more than 4% slower or 5% faster than the driver's own median. A lap needs five clean cars on the same lap number to be compared with. A driver needs 15 such laps, otherwise the race has no row for that driver. The caution windows come from race control and exist for 2025 and 2026. In 2023 and 2024 only the slow field gives a caution away.

Wet laps are a table of their own. They need eight laps per driver, within 7% of the other cars on wet tyres.

## Inputs

18 numbers per car and race, in `pitwall/fingerprint.py`. Pace: `pace peak quali sector1 sector2 sector3`. Style: `quali_vs_race spread mistakes fade start close_share traffic_cost pass_rate hold_rate`. Car: `trap speed1 speed2`. All are relative to the cars on the same lap, so circuit, weather, fuel and rule era cancel to a first order. A pass counts only when the car behind started a green lap within 1.5 s, neither car stopped, and the car ahead was not slowed by trouble of its own. Places won through stops are never passes. Places gained on lap 1 are compared with what that grid slot gave in earlier races. `tyre_slope` exists for 2025 and 2026 and is only shown, never used to identify.

Three views of the same row: against the **field**, against the **team-mate** (the car cancels), and the mean of the two cars (what a **team** shares). A new name is not a new team: AlphaTauri, RB and Racing Bulls are one, and so are Alfa Romeo, Sauber and Audi.

## The tests

A race is held out. The program gets the rows of its cars without names and compares each with the mean fingerprint of every driver from the other races (at least three races each).

1. **Team-mate test, the main one.** Two cars of one team, two names: which is which? The car is the same, so the car cannot help. Chance is 50%.
2. **Top 1.** Pick the driver among everyone in the race. Chance is about 5%. Someone who only knows the team gets 50%. The rule *Team only* is the same nearest-mean method, but it sees only the mean of the two cars and knows which team each driver used to drive for.

| Test | Known races | Asked races |
|---|---|---|
| Unseen races | the other nine tenths of the races | one tenth, in turn |
| Unseen circuits | all races at other circuits | all races at the circuit |
| Unseen season | all earlier seasons | 2025, then 2026 |
| Team change | all earlier seasons | drivers of 2025 and 2026 who are in a team they had not driven for |

Scaling, filling of gaps, PCA and networks are fitted on the known races only. The first two tests use races from before and after the one asked, so they are about recognition and not forecasts.

**Methods.** Nearest mean on standardised inputs is the base. Then PCA (3, 5 or 8 parts), linear discriminant analysis, an autoencoder and a contrastive (Siamese) network, each on the field view and on the team-mate view. **The method is chosen on 2023 and 2024 only**, by the team-mate test, mean of unseen races and unseen circuits inside those two seasons. All methods are published. 2025 and 2026 are used seasons, so every score on them is development work.

**Intervals.** 95%, by resampling races. The same two drivers meet in up to 24 races, and those meetings are not independent. A second interval resamples **pairs of team-mates**. That one decides.

## What may be claimed (written first)

- *There is a driver signal beside the car*: the chosen method is above 50% in the team-mate test on unseen races and on unseen circuits, with the lower end of the pair interval above 50%.
- *The fingerprint belongs to the driver*: also above 50% in the unseen season and after a team change, by the same rule.
- If only the first holds, the page says that the pattern belongs to a driver in a car, and that it cannot be carried to another car.
- *It is mostly the car*: the share of the repeatable variation that team-mates have in common is above one half. It is worked out for each input from the pair means and pair differences.

Clusters and pictures are shown for reading only and are never evidence. UMAP and HDBSCAN were left out: a picture of about 20 drivers needs neither, and PCA shows the same distances without a random seed.

---

# Results

From `reports/fingerprint_v7.json`, made by `python -m pitwall.fingerprint_study` (23 minutes on the shared machine). Everything on 2025 and 2026 is development work.

**In one sentence:** two drivers of one team can be told apart better than by chance, but that this pattern moves with a driver to another car is **not shown**.

## The laps

104,686 stored race laps: 86,242 clean, 7,524 under caution or with a slow field, 6,684 pit laps, 1,804 first laps, 1,392 outliers, 722 on wet tyres, 318 without a time. 85,581 clean laps had five cars to compare with, in rows of at least 15 laps. That gives 1,736 rows, 31 drivers and 91 of 93 races. Melbourne and Silverstone 2025 had too few dry laps.

## The choice, on 2023 and 2024 only

Team-mate test, mean of unseen races and circuits. LDA on the team-mate view won with 73.3%, LDA on the field view had 73.0%, the Siamese network 71.6% and 67.6%, the plain nearest mean 71.4% and 70.2%. PCA had 64 to 70%, the autoencoder 64%. The networks did not beat the linear method.

## The chosen method on 2025 and 2026

| Test | Right team-mate | Interval over races | **Interval over pairs** | Pairs, meetings | Right driver of all | Chance | Team only |
|---|---|---|---|---|---|---|---|
| Unseen races | 66.9% | 63.2 to 70.6 | **58.0 to 76.1** | 18, 417 | 9.4% | 5.1% | 12.9% |
| Unseen circuits | 66.4% | 62.8 to 70.1 | **57.1 to 75.7** | 18, 417 | 10.4% | 5.1% | 13.2% |
| Unseen season | 61.3% | 57.5 to 65.4 | **52.9 to 71.0** | 12, 331 | 8.9% | 5.7% | 8.4% |
| Team change | 60.3% | 53.3 to 66.9 | **43.4 to 79.3** | 8, 131 | 7.3% | 5.9% | 9.3% |

By the rules written first:

- **There is a driver signal beside the car: yes.** Both lower ends are above 50%.
- **The fingerprint belongs to the driver: not shown.** The unseen season holds. The team change does not, because eight pairs are too few. The interval over races alone would have said yes, which is why the plan let the pairs decide.
- **Out of the whole field it is not better than knowing the team.** The difference in right names is -3.6 points on unseen races [-8.4, +2.1 over drivers] and between -2.8 and +0.6 in the other tests.

LDA on the field view reached 72.5% after a team change, with 55.3 to 87.4 over pairs. It was not the chosen method, so this is a lead for the next study and no result.

**Which inputs carry it?** Pace alone 64.3% on unseen races, style alone 61.4%, the speed traps 52.5%, which is chance. The style inputs kept 67.9% [52.3, 83.0] after a team change. This is also a lead only.

**Who can be told apart?** Pairs with a clear difference in speed: Verstappen and Tsunoda 100% of 19, Alonso and Stroll 89% of 35. Even pairs are a coin: Albon and Sainz 40% of 40, Bortoleto and Hülkenberg 46% of 37. A large part of the signal is therefore "who is quicker", not a manner of driving.

## Car or driver?

The same nearest mean on the same rows names the **team** in 31.5% of cases (chance 9.6%) and the **driver** in 18.0% (chance 5.1%). Both are about three times chance.

Share of the repeatable variation that team-mates have in common, 44 pairs of a season:

| Input | Car share | Interval | Comes back from race to race |
|---|---|---|---|
| Race pace | 91% | 79 to 95 | 86% |
| Qualifying | 92% | 72 to 96 | 64% |
| Qualifying against race | 83% | 62 to 95 | 36% |
| Speed trap and splits | 92 to 93% | from 62 to 70 upward | 31 to 36% |
| Defending | 97% | 73 to 100 | 16% |
| Passing | 100% | 97 to 100 | 10% |
| Tyre wear (2025 and 2026, 21 pairs) | 100% | 63 to 100 | 4% |

**So these are mostly the car.** Passing and defending do not separate team-mates at all in this data. For best laps, the three sectors, scatter, slow laps, first lap, late against early, laps in traffic and loss in traffic the interval is too wide or almost nothing comes back. A page must not praise a driver for these.

**From one season to the next.** Race pace against the field correlates at 0.80 [0.72, 0.87] for drivers who stay (46 cases) and at 0.65 [0.53, 0.77] between a driver and *another* driver in the same team a year later (78). For drivers in a new team it is 0.35 with an interval from -0.31 to 0.94. Those are seven cases, so nothing follows.

**Development during a season.** 45 of 484 slopes against the team-mate have an interval without zero, where 24 are expected by chance. Team-mates mirror each other, so the 45 are not independent either. No single slope should be called progress.

**Wet laps.** 51 rows from three races. They are listed in the report and nothing is concluded from them.

**Groups.** The best splits of each season have a silhouette of 0.16 to 0.25, and agree with themselves by only 0.13 to 0.39 when races are drawn again. There are no stable types of driver here. The first two PCA parts hold 25 to 27% of the variation, so a flat picture would mislead. The page shows the distance table instead.

## The 40 laps of telemetry (exploratory)

`python -m pitwall.telemetry_look`, `reports/telemetry_look_v7.json`. Melbourne 2025: 17 cars, laps 11 (17 cars), 12 (17) and 13 (6). 36 laps on intermediates, 4 on mediums. Laps are laid over each other by distance and stretched to one length. Seven slow points cost at least 30 km/h. At each: where the brake came on, where full throttle came back, the slowest speed, the lowest gear and engine speed. The control shuffles the names within a lap number.

- 23 of 34 measures repeat within a car more than shuffled names do (false discovery rate 5%). Example: slowest speed at the first slow point, 125 km/h, eight of ten laps between 119 and 131, scatter within one car 1.6 km/h (40 laps, 17 cars).
- After sliding the traces against each other (dynamic time warping), two laps of the same car differ by 3.4 km/h (29 pairs), team-mates by 5.0 (39 pairs), other cars by 4.9 (712 pairs). For 40% of the laps the nearest lap is by the same car, against 5% by chance.
- **This does not show a driving style.** The laps follow each other directly, so driver, car, tyre, traffic and drying track are one. Samples are about 20 m apart on a straight, so a brake point is known to 10 or 20 m at best.

## Not done

Racing lines, engine use over a season, corner exits by driver, practice and qualifying telemetry: there are no data. Sessions other than the race enter only through one qualifying time.

## Next clean test

2027, with LDA on the team-mate view as it is, and LDA on the field view as a second candidate named in advance. Whole-lap telemetry of several races would be needed before braking or throttle can be studied. `DOWNLOAD_TELEMETRY.cmd` can fetch it on a computer that reaches the provider.
