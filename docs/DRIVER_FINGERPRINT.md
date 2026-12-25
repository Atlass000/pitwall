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
