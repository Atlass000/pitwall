# Championship: points rules and title forecasts

The plan below was written and committed before the scores.

## Plan

**Points rules first.** For every season since 1950 `pitwall/points.py` holds the points scale, the number of results that count, and for constructors whether one or both cars score. Each season is worked out again from the race results and compared with the official table in the archive. A season is used for the forecasts only if every driver of the final top ten agrees within 0.01 points. Seasons that do not agree are listed with the reason, never adjusted.

**Forecasts.** After every round except the last, from what was known then. Drivers' title 1958 to 2026, constructors' title 1958 to 2026 (that title began in 1958, and by then eight seasons exist to learn from).

| Method | What it does |
|---|---|
| Even | every driver or team still in reach has the same chance |
| Leader | the leader keeps it as often as leaders did at that stage in all earlier seasons, the rest is shared evenly |
| Gap table | how often a gap of this size, measured in points still available, was closed in all earlier seasons, by stage |
| Gap rule | the rule the app shows for drivers, with its frozen steepness of 25 |
| Simulation | the app's simulation with its frozen settings (0.3 and 0.6), extended by the counting rules of each season |

The strength model of the simulation learns from the eight seasons before the one asked. The two table methods learn from all earlier seasons, at least five.

**Scores.** Log loss of the champion's chance is the main measure, Brier beside it. Every method is mixed with 0.5% of an even forecast first, so that one sure and wrong forecast costs much but not infinitely much. The unit is the season: rounds of one season are averaged, and intervals resample seasons. Four stages: rounds in the first, second, third and last quarter. Calibration: ten bins of the chance given, and the slope of outcome on log-odds.

*Added when the code was written, before the scores:* the constructors' title is scored from 1963, because the two tables need five earlier seasons. All methods are scored on the same seasons.

**Which seasons are clean?** The settings were chosen on 2004 to 2013 and scored on 2014 to 2026. 1958 to 2003 have never been scored, although the settings come from later years. The groups are reported apart.

**Rule.** A method is a *candidate* against the rule the app uses if the 95% interval of the difference excludes zero on 1958 to 2003 and the mean has the same sign on 2004 to 2026. The default does not change here.

**Known weak spots.** The calendar is taken as run except for 2020, 2021, 2023 and 2026, where the changes are recorded. In early seasons entry lists changed from race to race. Exclusions decided in the middle of a season (McLaren 2007) are not foreseen. They stay in the scores.

---

# Results

Everything here comes from `reports/championship_v7.json`. Repeat with `python -m pitwall.title_study`. The scores were computed once and then a second time, after a fix to how shared favourites are counted. Losses, Brier scores and intervals did not change.

## Points rules

| | Entrants checked | Rebuilt exactly | Champion rebuilt |
|---|---|---|---|
| Drivers, 1950 to 2026 | 1,683 | **1,683** | 77 of 77 seasons |
| Constructors, 1958 to 2026 | 721 | 714 | 68 of 69 |

All seven differences are points or places taken away by a decision, which results cannot show: Benetton and Williams 1995, McLaren 2000, McLaren 2007 (excluded, so 218 points became none and Ferrari won), Force India 2018 (two entries of one team) and Racing Point 2020.

What the rebuild covers: the scales of 1950, 1960, 1961, 1991, 2003 and 2010, best results only (1950 to 1990, in two halves from 1967 to 1980), one car per constructor until 1978, the constructors' 8 points for a win in 1961, the fastest lap until 1959 and from 2019 to 2024, half points, double points in the last race of 2014, and sprints since 2021. Dropped results changed totals in 26 drivers' seasons. In 1988 Prost scored more points than Senna and lost the title.

Ties: 209 neighbours in the drivers' tables had equal points. Counting places gives the archive's order in 205 of them. The other four are far from the title (1955, 1998 and 1999).

The rules were written from general knowledge and not from a rule book. The agreement above is the evidence for them.

## Title forecasts

Log loss of the champion's chance, mean over seasons. Lower is better. The difference is against the points-gap rule the app uses, with a 95% interval over seasons.

**Drivers**

| Seasons | n | Leader | Gap table | Gap rule | Simulation | Simulation minus gap rule | Better in |
|---|---|---|---|---|---|---|---|
| 1958 to 2003, never scored before | 46 | 1.763 | 1.407 | 1.505 | **1.016** | -0.489 [-0.743, -0.268] | 38 |
| 2004 to 2013, used to choose the settings | 10 | 1.432 | 1.064 | 1.470 | **0.889** | -0.581 [-1.170, -0.105] | 9 |
| 2014 to 2022, used test | 9 | 1.384 | 0.739 | 0.683 | **0.599** | -0.085 [-0.185, +0.010] | 7 |
| 2023 to 2026, seen | 4 | 1.008 | 0.534 | 0.659 | **0.438** | -0.222 [-0.498, +0.055] | 3 |

**Constructors**

| Seasons | n | Leader | Gap table | Gap rule | Simulation | Simulation minus gap rule | Better in |
|---|---|---|---|---|---|---|---|
| 1963 to 2003, never scored before | 41 | 1.068 | 0.860 | 0.895 | **0.629** | -0.266 [-0.451, -0.118] | 32 |
| 2004 to 2013 | 10 | 0.924 | 0.850 | 0.858 | **0.623** | -0.236 [-0.547, -0.025] | 8 |
| 2014 to 2022 | 9 | 0.575 | 0.356 | 0.322 | **0.230** | -0.093 [-0.148, -0.026] | 8 |
| 2023 to 2026 | 4 | 0.814 | 0.606 | 0.625 | **0.511** | -0.114 [-0.151, -0.078] | 4 |

**By the written rule the simulation is a candidate for both titles.** On Brier it is also better on 1958 to 2003 (drivers -0.080 [-0.128, -0.034], constructors -0.058 [-0.111, -0.010]), but for drivers it is level on 2014 to 2022 (+0.003 [-0.080, +0.089]). That tie is why version 6 kept the gap rule. **The default was not changed.**

Why the two measures disagree: naming the favourite is not where the methods differ. All of them name the points leader in most rounds, right in about 68% of the drivers' rounds. The gap rule is too sure. It gives almost nothing to drivers who later win, and log loss punishes that. The biggest differences are late comebacks: 1964, 1976, 1986, 1999, 2007 and 2010.

### By stage of the season

Drivers, log loss, simulation minus gap rule.

| Rounds in the | 1958 to 2003 | 2004 to 2026 |
|---|---|---|
| first quarter | -0.64 [-0.86, -0.38] | -0.55 [-0.73, -0.37] |
| second quarter | -0.22 [-0.44, -0.02] | -0.11 [-0.27, +0.00] |
| third quarter | -0.42 [-0.79, -0.09] | -0.33 [-0.75, +0.01] |
| last quarter | -0.71 [-1.21, -0.28] | -0.36 [-1.00, +0.09] |

Constructors: the simulation is better in every quarter of both periods on average. The interval excludes zero in the first quarter of both periods and in the third and last quarter of 1958 to 2003. In the last quarter of 2004 to 2026 the plain leader rule was best (0.29 against 0.38).

### Calibration

A slope of 1 is right, below 1 means too sure. Interval over seasons.

| | Gap rule | Gap table | Simulation |
|---|---|---|---|
| Drivers 1958 to 2003 | 0.66 [0.55, 0.83] | 0.79 [0.68, 0.97] | 0.89 [0.73, 1.13] |
| Drivers 2004 to 2026 | 0.79 [0.62, 1.18] | 1.01 [0.85, 1.27] | 0.95 [0.78, 1.21] |
| Constructors 1958 to 2003 | 0.74 [0.61, 0.94] | 0.97 [0.81, 1.20] | 1.05 [0.88, 1.34] |
| Constructors 2004 to 2026 | 0.86 [0.59, 1.86] | 0.93 [0.67, 1.47] | 0.88 [0.64, 1.61] |

When the gap rule said more than 90% for a driver (1958 to 2003, 311 forecasts), it happened in 81%. When the simulation said so (164 forecasts), it happened in 94%.

### Where the simulation fails

Its worst drivers' seasons are 1976, 1964, 1982 and 2007, its worst constructors' seasons 2007 (the exclusion) and 1964. After round 1 it can be far off: 1982, 2014 and 2026.

## Limits

- The settings were chosen on 2004 to 2013. So 1958 to 2003 is unused, but the forecasts there use two numbers from the future. The strength model itself only learns from earlier seasons.
- The gap rule counts every remaining point as available. Until 1990 only the best results counted, which makes that number too large there and may hurt the rule. The result after 2003 does not depend on this.
- Calendars before 2020 are taken as run. Sprints are always taken as run.
- One forecast per round, 1,000 draws. The error from drawing is up to about 0.016 for a chance of one half.
- Chances of the simulation assume that every present driver runs all remaining races.

## Fixed in `pitwall/season.py`

This older simulation reads the lap archive and counts Grand Prix points only. The Championship page uses `forecast.py`.

| Error | Now |
|---|---|
| Races left were counted from the season as it was run, which looks ahead in 2023 and 2026 | The calendar known at that round |
| Equal points were settled by a coin | By wins, then second and third places, for both titles |
| "Can still win" ignored the point for the fastest lap in 2023 and 2024 | 26 points per race until 2024 |
| A cancelled sprint would have counted as points to win | Left out. No sprint of 2023 to 2026 was cancelled, so nothing changes today |

The scores of that simulation hardly move: Brier 0.086 to 0.084 (2024), 0.704 to 0.708 (2025), 0.230 to 0.225 (2026). `reports/season_model.json` still holds the first scores.
