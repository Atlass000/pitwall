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
