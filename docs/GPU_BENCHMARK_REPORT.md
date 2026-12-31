# Training hardware report

Measured on the owner's computer on 31 December 2026: NVIDIA GeForce RTX 4060 Laptop, 8 GB, driver 621.40, Intel i7-13620H, Windows 11, Python 3.13.15, PyTorch 2.16.0+cu132. All numbers are **measured** and stand in `reports/gpu_v7.json`.

**In short:** the card works, trains and agrees with the processor. For this small network it is 3.6 times as fast with four races per step, which is the normal setting, and slower with one race or lap by lap. The dashboard forecasts on the processor.

## Training speed

Random numbers in the shape of 78 laps and 22 cars, network of width 32. The first step of each setting is not timed, then three passes. One run on a laptop in use, so differences of a third are noise. A first run on the same day gave 8.5 ms instead of 3.3 ms for the card with four races.

| Races per step | Processor, ms per race | Card, ms per race | Card is faster by |
|---|---|---|---|
| 1 | 23.4 | 33.8 | 0.7 |
| 4 | 11.7 | 3.3 | 3.6 |
| 16 | 8.5 | 1.4 | 5.9 |

## Forecast speed

| Forecast with one network | Processor, ms | Card, ms |
|---|---|---|
| One lap, median | 0.4 | 1.2 |
| One lap, 95th percentile | 0.5 | 1.4 |
| Whole race lap by lap | 32 | 157 |
| Whole race at once | 3.5 | 1.2 |

With three networks and the chances of every car, one lap takes 3.2 ms on the processor. The largest difference between card and processor for the same weights was 0.0004.

## Race length and memory

| Laps | Processor, ms per step | Card, ms per step | Video memory, MB |
|---|---|---|---|
| 78 | 24 | 11 | 10 |
| 90 | 23 | 11 | 11 |
| 100 | 26 | 14 | 11 |
| 150 | 37 | 14 | 14 |
| 300 | 69 | 18 | 28 |
| 600 | 168 | 16 | 55 |
| 1200 | 304 | 30 | 111 |
| 2400 | 788 | 25 | 223 |

## A real training on the card

`TRAIN_MODELS.cmd --fresh --device cuda --name gpu2`: 38 races to learn from and 8 later ones, all of 2024, to decide when to stop. Three networks took 14 seconds. Win log loss on those 8 races: 0.580. **This is not a test score**, because the same races chose the moment to stop. The dashboard keeps its own model.

## What `pitwall/train.py` does

| Part | State |
|---|---|
| Finds the processor, memory, card, driver and CUDA build | run on Linux and on the owner's Windows computer |
| Processor path when no card answers | tested |
| Resume: equal to an uninterrupted run, bit for bit, also after a stop in the middle of a pass | tested |
| Races split over several passes give the gradient of the whole batch | tested |
| Memory runs out: batch halved, step repeated | tested with a pretended shortage |
| Early stopping on the last eight races of 2024, gradient limit, logs of time and memory | tested |
| Checkpoints hold plain values and cannot run code | tested |
| Mixed precision on the card, video memory log, agreement with the processor | run on the RTX 4060. The first steps overflowed and were left out. Since 7.1.3 they are repeated |

The inputs of all 93 races are about 10 MB, so loading them is not the slow part.
