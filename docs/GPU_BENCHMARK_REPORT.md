# Training hardware report

**The graphics card part is BLOCKED.** This report was made on a Linux computer without an NVIDIA card. No number for a card is given, because none was measured.

| Evidence | Value |
|---|---|
| `torch.cuda.is_available()` | False |
| CUDA version of the PyTorch build | 13.2 |
| `nvidia-smi` | not found |

**To resume** on the owner's PC (i7-12620H, RTX 4060 Laptop, 8 GB, 16 GB RAM), in the project folder:

1. `.venv\Scripts\python.exe -m pitwall.train --check`
2. If it says that PyTorch was built without CUDA, choose the CUDA build for Windows on pytorch.org/get-started/locally and run its command with the same python.exe. This is likely: `SETUP.cmd` installs PyTorch from PyPI, whose Windows build normally has no CUDA. Not checked on Windows here.
3. `.venv\Scripts\python.exe -m pitwall.train --benchmark` writes the measured values to `reports/gpu_v7.json`.
4. `.venv\Scripts\python.exe -m pytest tests/test_train.py` then also runs the test that trains on the card and compares it with the processor.

## Processor, measured

Intel(R) Xeon(R) Processor @ 2.10GHz, one thread, PyTorch 2.16.0+cu132. Random numbers in the shape of 78 laps and 22 cars, network of width 32. Other programs were running (load 8 to 10 on two cores), so an idle computer is faster.

| Races per step | ms per race | Seconds for 46 races |
|---|---|---|
| 1 | 80 | 3.7 |
| 4 | 33 | 1.5 |
| 16 | 25 | 1.2 |

| Forecast | Median | 95th percentile |
|---|---|---|
| One lap, one network | 0.4 ms | 4.6 ms |
| One lap, three networks and all chances | 7.2 ms | 11.5 ms |

A whole 78-lap race takes 0.54 s lap by lap with three networks. Highest memory use while training: 963 MB, most of it PyTorch itself.

| Laps | Forward, backward, update | Seconds | Highest memory so far, MB |
|---|---|---|---|
| 78 | ok | 0.07 | 964 |
| 90 | ok | 0.07 | 964 |
| 100 | ok | 0.06 | 964 |
| 150 | ok | 0.09 | 964 |
| 300 | ok | 0.17 | 964 |
| 600 | ok | 0.36 | 964 |
| 1200 | ok | 0.86 | 964 |
| 2400 | ok | 2.33 | 1107 |

The longest race tried was 2400 laps.

## What `pitwall/train.py` does

| Part | State |
|---|---|
| Finds the processor, memory, card, driver and CUDA build | run here on Linux. The Windows branch is written and **not run** |
| Processor path when no card answers | tested |
| Resume: equal to an uninterrupted run, bit for bit, also after a stop in the middle of a pass | tested |
| Races split over several passes give the gradient of the whole batch | tested |
| Memory runs out: batch halved, step repeated | tested with a pretended shortage |
| Early stopping on the last eight races of 2024, gradient limit, logs of time and memory | tested |
| Checkpoints hold plain values and cannot run code | tested |
| Mixed precision on the card, video memory log, agreement with the processor | written, **not run** |

There is no data loader with pinned memory: the inputs of all 93 races are about 10 MB, so loading is not the slow part. This network is small. A card may not be faster than the processor for it.
