# Late-race correction: one last candidate

## Plan, written before the first score

The network is too careful near the flag. Version 7 tried three corrections with fitted numbers and none passed ([comparison](MODEL_COMPARISON_REPORT.md)). Trying form after form on the same 24 races would find one that passes by luck, so only one more is tried here, and it has nothing to fit.

**Candidate.** Over the last five planned laps the car in the lead gets extra chance: `win = (1 - w) * win + w * leader`, with `w = 0.85 / (1 + laps left)^2`. Every other lap stays as it is. The form and the number 0.85 come from the owner's Codex branch, where it was tried on a logistic model. Codex had looked at 2025 and 2026 before, so those seasons cannot confirm it.

**Data.** The 24 races of 2024, forecast by networks trained on earlier races only, with temperatures from earlier blocks, as in `pitwall/publish.py`. Win log loss per race, difference to the network without the correction, 10,000 draws of races.

**Rule.** The correction becomes the default only if both hold on these 24 races:
1. the interval of the difference over all laps lies below zero, and
2. the interval over the last five laps lies below zero.

2025 and 2026 are scored once afterwards for information and cannot change the decision.
