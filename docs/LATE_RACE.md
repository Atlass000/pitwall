# Late-race correction: one last candidate

## Plan, written before the first score

The network is too careful near the flag. Version 7 tried three corrections with fitted numbers and none passed ([comparison](MODEL_COMPARISON_REPORT.md)). Trying form after form on the same 24 races would find one that passes by luck, so only one more is tried here, and it has nothing to fit.

**Candidate.** Over the last five planned laps the car in the lead gets extra chance: `win = (1 - w) * win + w * leader`, with `w = 0.85 / (1 + laps left)^2`. Every other lap stays as it is. The form and the number 0.85 come from the owner's Codex branch, where it was tried on a logistic model. Codex had looked at 2025 and 2026 before, so those seasons cannot confirm it.

**Data.** The 24 races of 2024, forecast by networks trained on earlier races only, with temperatures from earlier blocks, as in `pitwall/publish.py`. Win log loss per race, difference to the network without the correction, 10,000 draws of races.

**Rule.** The correction becomes the default only if both hold on these 24 races:
1. the interval of the difference over all laps lies below zero, and
2. the interval over the last five laps lies below zero.

2025 and 2026 are scored once afterwards for information and cannot change the decision.

## Result

**The rule is passed, so the correction is in use since version 7.1.**

| Races | Laps | Races scored | With correction | Network | Difference (95%) | Races better |
|---|---|---|---|---|---|---|
| 2024 folds | all laps | 24 | 0.960 | 0.962 | -0.0017 (-0.0033 to -0.0001) | 23 |
| 2024 folds | last five laps | 24 | 0.314 | 0.336 | -0.0224 (-0.0429 to -0.0048) | 23 |
| 2024 folds | last forecast | 23 | 0.215 | 0.272 | -0.0563 (-0.1168 to -0.0077) | 22 |
| 2025, used season | all laps | 24 | 0.556 | 0.558 | -0.0020 (-0.0029 to -0.0012) | 23 |
| 2025, used season | last five laps | 24 | 0.255 | 0.278 | -0.0228 (-0.0334 to -0.0136) | 23 |
| 2025, used season | last forecast | 22 | 0.186 | 0.248 | -0.0619 (-0.0858 to -0.0400) | 22 |
| 2026, used season | all laps | 23 | 0.941 | 0.945 | -0.0031 (-0.0039 to -0.0023) | 23 |
| 2026, used season | last five laps | 23 | 0.386 | 0.421 | -0.0349 (-0.0427 to -0.0271) | 23 |
| 2026, used season | last forecast | 21 | 0.296 | 0.402 | -0.1054 (-0.1392 to -0.0770) | 21 |

- The gain over a whole race is tiny. It sits where the fault was, in the last laps.
- It closes about half of the distance to position and gap on the last forecast. The network is still the more careful one there.
- 2024 is the season in which the fault was first measured, and the candidate was written by somebody who had seen 2025 and 2026. A clean test needs 2027.
- A first run used another floor for very small chances than the rest of the project. It was corrected before the numbers were read, and the script was run again.
- Podium and top-ten chances only change where they would fall below the win chance. The expected place is untouched.
