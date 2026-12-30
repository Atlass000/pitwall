# Model comparison, version 7

Plan and rules, committed before the runs: [PROTOCOL_V7_MODELS.md](PROTOCOL_V7_MODELS.md). Numbers: `reports/model_comparison_v7.json`, `reports/phases_v7.json`, `reports/memory_v7.json`. All forecasts are **predicted**.

**2025 and 2026 (marked \*) are used test seasons. Their columns are development work and chose nothing.** The next clean test is 2027. Log loss: lower is better. Each race counts once and intervals resample races.

## Result

- **V6 is reproduced.** The stored models give the reported scores exactly: 2025 0.788 (position and gap), 0.664 (linear), 0.558 (network); 2026 1.066, 0.907, 0.945. Training all six models again from the tables gives every number of `reports/race_model.json` within 7.2e-07.
- **No new model passes the rule.** The V6 network stays the default and no option is added. The closest, the network with two extra tasks, is 0.005 better with a widened interval from -0.095 to +0.085.
- **The network is too careful at the end of a race.** One lap from the flag it is worse than position and gap: by 0.110 in 2025 and 0.231 in 2026, both intervals above zero.
- The cause is the single temperature. Before it, the favourite got 90% over the last ten forecasts and won 89% (2024 folds). After it, 78%.

## All models, same races and same cuts

| Model | 2024 folds | Against V6 network, widened 95% interval | Best of three settings | Brier | Favourite right | Top three | Calibration error | Place error | Rank corr. | 2025* | 2026* | Learned numbers | Fit, s | One lap, ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| More tasks | 0.956 | -0.005 (-0.095 to +0.085) | 0.945 | 0.394 | 76.7% | 94.0% | 0.007 | 1.85 | 0.86 | 0.545 | 0.949 | 35373 | 113 | 10 |
| **V6 GRU** | 0.962 | +0.000 | 0.962 | 0.392 | 76.8% | 94.3% | 0.007 | 1.84 | 0.86 | 0.558 | 0.945 | 35031 | – | 7 |
| V6 Blend | 0.965 | +0.003 | – | 0.400 | 75.6% | 92.9% | 0.008 | 1.91 | 0.85 | 0.616 | 0.901 | – | – | – |
| Deep ensemble | 0.991 | +0.029 (-0.101 to +0.159) | 0.962 | 0.399 | 76.2% | 93.6% | 0.009 | 1.88 | 0.86 | 0.531 | 0.938 | 33410 | 246 | 16 |
| Graph attention | 1.003 | +0.041 (-0.088 to +0.171) | 0.968 | 0.400 | 76.8% | 93.8% | 0.010 | 1.89 | 0.86 | 0.526 | 0.903 | 10419 | 87 | 11 |
| TCN | 1.005 | +0.043 (-0.093 to +0.180) | 0.964 | 0.405 | 75.7% | 93.5% | 0.010 | 1.85 | 0.86 | 0.540 | 0.926 | 65943 | 47 | 72 |
| GRU | 1.007 | +0.046 (-0.051 to +0.143) | 0.962 | 0.406 | 76.1% | 94.5% | 0.010 | 1.88 | 0.86 | 0.558 | 0.945 | 35031 | 77 | 7 |
| Transformer | 1.017 | +0.056 (-0.088 to +0.199) | 0.932 | 0.409 | 76.5% | 94.6% | 0.011 | 1.85 | 0.86 | 0.584 | 0.954 | 257079 | 75 | 157 |
| V6 CLogit | 1.019 | +0.058 | 1.019 | 0.427 | 75.7% | 92.2% | 0.011 | 2.28 | 0.79 | 0.664 | 0.907 | 24 | – | 7 |
| LSTM | 1.021 | +0.059 (-0.081 to +0.199) | 0.990 | 0.406 | 75.9% | 93.6% | 0.009 | 1.89 | 0.86 | 0.553 | 0.980 | 11655 | 38 | 7 |
| V6 RankGap | 1.057 | +0.095 | 1.057 | 0.457 | 73.8% | 94.5% | 0.010 | 1.92 | 0.85 | 0.788 | 1.066 | 7 | – | 11 |
| Logistic regression | 1.084 | +0.122 (-0.381 to +0.626) | 1.032 | 0.453 | 75.8% | 92.2% | 0.013 | 1.89 | 0.86 | 0.641 | 0.875 | 96 | 1 | 1 |
| V6 Leader | 1.092 | +0.131 | 1.092 | 0.481 | 73.8% | 94.5% | 0.017 | 2.32 | 0.77 | 0.804 | 1.199 | 30 | – | 0 |
| One task | 1.117 | +0.155 (-0.057 to +0.368) | 1.090 | 0.420 | 75.2% | 91.2% | 0.010 | 2.70 | 0.78 | 0.562 | 1.032 | 10023 | 92 | 12 |
| XGBoost | 1.139 | +0.178 (-0.230 to +0.585) | 1.139 | 0.447 | 72.7% | 88.0% | 0.010 | 1.91 | 0.86 | 0.713 | 0.902 | 8346 | 7 | 1 |
| LightGBM | 1.153 | +0.192 (-0.254 to +0.637) | 1.153 | 0.450 | 73.3% | 87.4% | 0.011 | 1.92 | 0.86 | 0.710 | 0.924 | 5600 | 7 | 1 |
| V6 GBM | 1.153 | +0.192 | 1.153 | 0.450 | 73.3% | 87.4% | 0.011 | 1.92 | 0.86 | 0.710 | 0.924 | 5600 | – | 1 |
| CatBoost | 1.182 | +0.220 (-0.337 to +0.777) | 1.102 | 0.464 | 73.7% | 88.6% | 0.015 | 1.91 | 0.86 | 0.776 | 0.954 | 11200 | 14 | 7 |
| Random forest | 1.223 | +0.261 (-0.312 to +0.834) | 1.186 | 0.468 | 73.6% | 86.5% | 0.016 | 1.91 | 0.86 | 0.748 | 1.059 | 76956 | 236 | 171 |
| Extra trees | 1.270 | +0.308 (-0.194 to +0.811) | 1.146 | 0.506 | 72.7% | 88.2% | 0.022 | 1.94 | 0.86 | 0.640 | 0.854 | 100905 | 74 | 226 |
| V6 Grid | 1.907 | +0.946 | 1.907 | 0.738 | 51.1% | 83.3% | 0.012 | 3.50 | 0.51 | 1.256 | 1.489 | 30 | – | 0 |

"Learned numbers" counts all networks of an ensemble and all trees. Fit is for 46 races. Fit and lap times were taken on one shared, busy processor core, so they show the order of size only. The TCN and the Transformer read the whole race again for each lap, because a running state was written for the recurrent networks only.

How to read it:
- Each block of races used the setting that was best on earlier blocks. "Best of three" picks the setting on the scored races, so it is optimistic. By that column the Transformer (0.932) looks best, but its setting could not have been known in advance.
- Graph attention scored better than V6 in both used seasons (-0.032 (-0.062 to -0.006) and -0.041 (-0.080 to -0.004)) and worse on the folds. Picking it now would select on test data. It is a hypothesis for 2027.
- Extra trees and logistic regression are best on 2026 and far behind on the folds. The order of models changes from season to season. 24 races cannot separate models this close.
- Learning only the winner is worse on the folds (+0.155 (+0.065 to +0.256)), so the other tasks help.

Left out, with reasons in the plan: Temporal Fusion Transformer, learning from unlabelled telemetry, Bayesian search.

## By kind of race

| Races of 2025 and 2026* | Number | V6 network | Baseline | V6 logit | Graph attention | Network against baseline |
|---|---|---|---|---|---|---|
| dry | 41 | 0.718 | 0.936 | 0.770 | 0.684 | -0.218 (-0.301 to -0.140) |
| wet tyres used | 6 | 0.947 | 0.842 | 0.870 | 0.891 | +0.104 (-0.240 to +0.493) |
| permanent circuit | 31 | 0.843 | 0.995 | 0.860 | 0.809 | -0.152 (-0.264 to -0.030) |
| street circuit | 16 | 0.561 | 0.786 | 0.634 | 0.519 | -0.225 (-0.364 to -0.103) |
| 2025, old rules | 24 | 0.558 | 0.788 | 0.664 | 0.526 | -0.230 (-0.361 to -0.087) |
| 2026, new rules | 23 | 0.945 | 1.066 | 0.907 | 0.903 | -0.121 (-0.229 to -0.013) |

Wet races are only six, so that row says little. Tyre records start in 2025.

## What the network relies on (2024 folds, all inputs: 0.962)

| Inputs removed | Log loss | Change |
|---|---|---|
| without track position and gaps | 1.122 | +0.161 (+0.030 to +0.294) |
| without grid | 0.951 | -0.010 (-0.024 to +0.001) |
| without recent form | 0.937 | -0.025 (-0.164 to +0.111) |
| without pace | 0.946 | -0.016 (-0.032 to -0.001) |
| without stops and tyre age | 0.994 | +0.032 (+0.011 to +0.058) |
| without race stage | 0.965 | +0.003 (-0.010 to +0.016) |

Only position and gaps, and stops and tyre age, clearly earn their place. Removing the pace inputs made the score slightly better. Six groups were tried, so this may be luck.

## Scores by stage

Log loss of the network and of the position-and-gap baseline. Before the start: the V6 pre-race blend and its grid table. The snapshot at the flag is never scored. Brier, top one, top three, place error, rank correlation and calibration error with intervals are in the report file and on the page part `web/src/phases.tsx`.

| Stage | 2024: races | network / baseline | difference | 2025*: races | network / baseline | difference | 2026*: races | network / baseline | difference |
|---|---|---|---|---|---|---|---|---|---|
| Before the start | 24 | 1.51 / 1.74 | -0.230 (-0.837 to +0.167) | 24 | 1.06 / 1.11 | -0.042 (-0.237 to +0.117) | 23 | 1.08 / 1.51 | -0.426 (-1.140 to +0.028) |
| Lap 1 | 24 | 1.42 / 1.44 | -0.022 (-0.338 to +0.358) | 24 | 0.99 / 1.17 | -0.180 (-0.315 to -0.037) | 23 | 1.46 / 1.57 | -0.109 (-0.374 to +0.105) |
| Lap 5 | 24 | 1.36 / 1.29 | +0.074 (-0.274 to +0.519) | 24 | 0.85 / 1.03 | -0.178 (-0.310 to -0.031) | 23 | 1.41 / 1.54 | -0.130 (-0.392 to +0.102) |
| Lap 10 | 24 | 1.28 / 1.20 | +0.079 (-0.308 to +0.536) | 24 | 0.66 / 0.90 | -0.242 (-0.376 to -0.106) | 23 | 1.38 / 1.39 | -0.009 (-0.197 to +0.209) |
| Lap 20 | 24 | 1.23 / 1.56 | -0.337 (-0.974 to +0.268) | 24 | 0.66 / 0.95 | -0.299 (-0.659 to +0.018) | 23 | 1.21 / 1.45 | -0.241 (-0.631 to +0.123) |
| Lap 30 | 24 | 0.96 / 1.20 | -0.241 (-0.796 to +0.231) | 24 | 0.48 / 0.62 | -0.133 (-0.373 to +0.091) | 23 | 0.97 / 1.38 | -0.410 (-0.724 to -0.112) |
| Lap 40 | 24 | 0.64 / 0.53 | +0.114 (-0.122 to +0.387) | 24 | 0.45 / 0.75 | -0.297 (-0.636 to -0.026) | 23 | 0.70 / 0.79 | -0.092 (-0.362 to +0.149) |
| Lap 50 | 21 | 0.48 / 0.64 | -0.163 (-0.577 to +0.130) | 21 | 0.32 / 0.35 | -0.028 (-0.243 to +0.153) | 21 | 0.55 / 0.68 | -0.124 (-0.464 to +0.159) |
| Lap 60 | 10 | 0.91 / 1.18 | -0.267 (-0.770 to +0.057) | 10 | 0.33 / 0.40 | -0.065 (-0.430 to +0.222) | 9 | 0.34 / 0.15 | +0.192 (+0.113 to +0.272) |
| Lap 70 | 4 | 0.32 / 0.05 | +0.264 (+0.073 to +0.590) | 4 | 0.23 / 0.61 | -0.374 (-1.030 to +0.080) | 5 | 0.41 / 0.23 | +0.180 (-0.000 to +0.309) |
| 10 laps to go | 24 | 0.61 / 0.75 | -0.136 (-0.504 to +0.168) | 24 | 0.37 / 0.47 | -0.097 (-0.370 to +0.106) | 23 | 0.53 / 0.49 | +0.036 (-0.147 to +0.191) |
| 5 laps to go | 24 | 0.42 / 0.42 | -0.004 (-0.313 to +0.288) | 24 | 0.30 / 0.26 | +0.037 (-0.137 to +0.191) | 23 | 0.45 / 0.32 | +0.136 (+0.041 to +0.225) |
| Last forecast, 1 lap to go | 24 | 0.27 / 0.17 | +0.095 (-0.114 to +0.290) | 24 | 0.25 / 0.14 | +0.110 (+0.042 to +0.182) | 23 | 0.39 / 0.16 | +0.231 (+0.165 to +0.306) |

Laps 60 and 70 exist in 10 and 4 or 5 races only.

## Late-race calibration

| Form, 2024 folds, one race left out | Log loss | Against C0 | Earlier blocks only | Last ten laps | Favourite: said / won, last ten |
|---|---|---|---|---|---|
| C0, one temperature (V6) | 0.929 | +0.000 (+0.000 to +0.000) | 1.172 | 0.483 | 78% / 89% |
| C1, temperature by stage | 0.930 | +0.001 (-0.023 to +0.028) | 1.260 | 0.451 | 84% / 89% |
| C2, mix with the baseline | 0.885 | -0.045 (-0.116 to +0.024) | 1.175 | 0.376 | 86% / 91% |
| C3, mix by stage | 0.895 | -0.035 (-0.107 to +0.035) | 1.277 | 0.386 | 88% / 90% |

C2 was chosen by the rule and is **not offered**, because its interval includes zero and the check on earlier blocks shows no gain. Scored once, as planned: 2025\* 0.574 against 0.558, 2026\* 0.915 against 0.945. Over the last ten laps it is better in both (-0.066 (-0.134 to -0.003) and -0.125 (-0.171 to -0.079)). So the weakness is real, and a repair needs a fresh season to be proven.

## Which cars still count as running

The option `rule="v7"` in `features.dataset` passed its rule. On the 2024 folds, 30 of 476 starters had chance zero after lap 1 under the V6 rule and four finishers in the top ten had chance zero in laps 1 to 3. Under the new rule nobody has. Win log loss: 0.959 against 0.962, and with new weights 0.960. In 2026\* the count of such top-ten finishers falls from 3 to 0. The gain in the top-ten score itself is small and its interval includes zero. V6 stays the default.

Counting laps to go from the distance known at lights out (`at_start=True`) changes three races and moves their log loss by less than 0.002.

## Memory over a long race

- **Same answer lap by lap.** `sequence.Stream` equals the full pass in all four Monaco races and in synthetic races of 90, 100 and 150 laps with 20, 22 and 26 cars. On this computer no digit differed. The tests allow 1e-5, because other processors may round differently. Expected places may differ by 0.01, since they come from 400 random orders.
- **No blow-up.** The state has a length of 2.0 to 2.9 after lap 10, up to lap 150. Its limit is 5.66.
- **Fading is real and moderate.** The pull of an earlier lap on the last forecast halves after 6 to 15 laps back, median 9. Swapping the first ten laps between cars moves the win chances by 0.76 one lap later, 0.05 after 20 laps and 0.01 after 40.
- **Gradients stay finite** and do not grow between 77 and 447 laps. The limit of 1 acts in 85% of steps. Without it the folds score 0.966 against 0.962, interval -0.107 to +0.082. No problem found, so the limit stays.
- Inputs are cut at five standard deviations. With more than 122 laps to go that limit is reached, so the first 28 laps of a 150-lap race look alike in this one input. The archive ends at 78 laps, so accuracy beyond that is unknown.

## Length limits in the repository

| File | Model | Limit | Evidence | Action |
|---|---|---|---|---|
| pitwall/predict.py | GRU | none | 150 laps, 26 cars, and 447 laps in tests | none |
| pitwall/predict.py | Grid and Leader tables | 30 places, a longer grid crashed | test with 40 cars | fixed, later places share the last cell |
| pitwall/features.py | inputs | a lap missing for every car ends the snapshots | loop stops there. No such race in the archive | documented. The networks accept lost laps |
| pitwall/pits.py | pit table | tyre age grouped from 40 laps on | code | a grouping, not a limit |
| pitwall/sequence.py | TCN | sees 256 laps | test | by design |
| pitwall/sim/agent.py | pit agent | episode ends at the race distance | code | none |
| model.py | V4 GRU | none | run on 43 to 149 cuts, 20 to 26 cars | none |
| deep_models.py | V4 TCN and attention | see the last 16 laps only | input changes further back have no effect | documented. A change would void the stored weights |
| v4_networks.py | V4 graph | sees one lap | same probe | by design |
| v4_networks.py | V4 Transformer | none, no position table | same probe, 148 laps back | none |
| double_dqn.py | V4 tyre agent | episode of 44 laps, laps left divided by 44 | at 77 laps the input is 1.75, trained up to 1 | documented, do not use beyond 44 |
| policy_lab.py | V4 policy | 18 laps ahead, tyre age 48 | constants | documented |
| simulate.py, deep_view.js, twin_v4.js, dashboard.js | V4 demo | 44 laps, 20 cars | constants | documented, one fictional race |
| real_weekends.py, v4_views.js | V4 import | at most 150 laps, replays start in the last 44 | checks in code | documented |
| fingerprints.py | V4 encoder | 128 points per lap, no race length | code | none |

## Repeat

`python -m pitwall.compare report`, `python -m pitwall.phases report`, `python -m pitwall.memory`. Fits are kept in `local/compare`.
