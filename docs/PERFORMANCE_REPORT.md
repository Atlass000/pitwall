# Performance report

## Server

Measured on 2026-12-25 with `python scripts/load_test.py --publish`. Raw numbers: [performance_v7.json](../reports/performance_v7.json).

**117 of 118 limits held.** Not held: simulator p50 (2.495 against 2.0).

- Machine: Intel(R) Xeon(R) Processor @ 2.30GHz, 2 threads, 8.4 GB, linux, Python 3.13.18. Other programs used it at the same time: load 0.8 before and 1.2 after. A laptop of today is faster.
- 5000 measured requests from 6 readers at a time, after 2500 to warm up. 2500 more followed to watch the memory. Seeds 1, 2 and 3. 63 requests a second.
- Start to first answer: 1.1 s. Memory: 250 MB at the start, 695 at the peak, 654 after the measurement and 654 at the end.
- The six readers never pause, so this is the server at its limit and not a normal evening. Simulations and lap models share one lane on two cores, so one of 1 to 2 seconds waits for those of the others. The time budget per address is switched off for the test.
- Failed requests: 0. Answers by status: 200: 7487, 422: 13. Status 422 is a correct answer, for example when no legal plan fits any more.
- 20 WebSocket replays at the same time: messages came 1 ms late in the middle and 2 ms at P95.

Warm: the same server under the full mix. Cold: the first question to a server that has just started.

| Request | Asked | P50 | P95 | P99 | Limits for P50, P95, P99 | Cold | Limit for cold |
|---|---|---|---|---|---|---|---|
| simulator | 85 | 2.50 s **over** | 3.97 s | 4.98 s | 2.00 s, 5.00 s, 10.00 s | 548 ms | 10.00 s |
| lap model | 45 | 1.94 s | 3.39 s | 3.91 s | 2.00 s, 5.00 s, 10.00 s | 124 ms | 10.00 s |
| explain | 690 | 135 ms | 399 ms | 570 ms | 250 ms, 1.00 s, 2.00 s | 382 ms | 5.00 s |
| title | 104 | 18 ms | 340 ms | 484 ms | 2.00 s, 5.00 s, 10.00 s | 3.01 s | 10.00 s |
| strategy | 160 | 51 ms | 221 ms | 293 ms | 2.00 s, 5.00 s, 10.00 s | 798 ms | 10.00 s |
| tyres | 48 | 5 ms | 143 ms | 266 ms | 2.00 s, 5.00 s, 10.00 s | 525 ms | 10.00 s |
| drivers | 55 | 4 ms | 99 ms | 347 ms | 2.00 s, 5.00 s, 10.00 s | 1.21 s | 10.00 s |
| lap file | 57 | 34 ms | 63 ms | 118 ms | 100 ms, 500 ms, 1.00 s | 29 ms | 2.00 s |
| page files | 206 | 12 ms | 52 ms | 93 ms | 100 ms, 500 ms, 1.00 s | 31 ms | 2.00 s |
| laps | 425 | 21 ms | 45 ms | 67 ms | 100 ms, 500 ms, 1.00 s | 15 ms | 2.00 s |
| circuit cars | 255 | 3 ms | 45 ms | 65 ms | 100 ms, 500 ms, 1.00 s | 337 ms | 2.00 s |
| telemetry list | 50 | 22 ms | 44 ms | 92 ms | 100 ms, 500 ms, 1.00 s | 32 ms | 2.00 s |
| health | 105 | 8 ms | 34 ms | 60 ms | 100 ms, 500 ms, 1.00 s | 3 ms | 2.00 s |
| result | 247 | 3 ms | 27 ms | 59 ms | 100 ms, 500 ms, 1.00 s | 275 ms | 2.00 s |
| races | 255 | 10 ms | 27 ms | 43 ms | 100 ms, 500 ms, 1.00 s | 50 ms | 2.00 s |
| models | 55 | 6 ms | 25 ms | 30 ms | 100 ms, 500 ms, 1.00 s | 26 ms | 2.00 s |
| before | 265 | 3 ms | 19 ms | 32 ms | 100 ms, 500 ms, 1.00 s | 144 ms | 2.00 s |
| history race | 208 | 6 ms | 19 ms | 34 ms | 100 ms, 500 ms, 1.00 s | 136 ms | 2.00 s |
| history season | 206 | 3 ms | 17 ms | 29 ms | 100 ms, 500 ms, 1.00 s | 143 ms | 2.00 s |
| wing study | 60 | 2 ms | 13 ms | 17 ms | 100 ms, 500 ms, 1.00 s | 6 ms | 2.00 s |
| tyres by age | 38 | 2 ms | 13 ms | 14 ms | 100 ms, 500 ms, 1.00 s | 3 ms | 2.00 s |
| data status | 49 | 2 ms | 12 ms | 24 ms | 100 ms, 500 ms, 1.00 s | 40 ms | 2.00 s |
| race | 779 | 4 ms | 12 ms | 25 ms | 100 ms, 500 ms, 1.00 s | 266 ms | 2.00 s |
| history seasons | 80 | 2 ms | 11 ms | 28 ms | 100 ms, 500 ms, 1.00 s | 91 ms | 2.00 s |
| statistics | 49 | 3 ms | 11 ms | 18 ms | 100 ms, 500 ms, 1.00 s | 7 ms | 2.00 s |
| history drivers | 161 | 4 ms | 10 ms | 22 ms | 100 ms, 500 ms, 1.00 s | 163 ms | 2.00 s |
| circuit shape | 109 | 2 ms | 9 ms | 15 ms | 100 ms, 500 ms, 1.00 s | 9 ms | 2.00 s |
| research | 154 | 3 ms | 9 ms | 20 ms | 100 ms, 500 ms, 1.00 s | 7 ms | 2.00 s |

**Earlier full runs.** The limits were written before the first one and never changed.

| Run | Load of the machine | Limits held | What happened |
|---|---|---|---|
| 2026-12-24 20:28 UTC | 4.4 before, 8.4 after | 113 of 118 | Not usable. The time budget refused 1,601 of 7,500 requests with status 429. The budget was raised from 120 to 300 s for readers and is off in this test since then |
| 2026-12-24 20:59 UTC | up to 11 during the run | 101 of 118 | One simulation was refused after waiting 30 s. Tests of the same project ran at the same time |
| 2026-12-25 07:39 UTC | 0.5 before, 8.8 after | 107 of 118 | Other work ran at the same time. Half of the simulations took longer than 9.7 s |

## Pages

Measured on 2026-12-25 with `python tests/browser_workstation.py <folder> endurance` in Chromium 159.0.8154.112, on two processor cores without a graphics card. The limits stand in the file and were written before the first run. 9 of 9 steps passed. A first run on the busy machine missed one limit: a lap took 76 ms to paint instead of 50.

| Step | Median | P95 | Longest | Growth in memory, page elements, listeners |
|---|---|---|---|---|
| time to paint a lap | 18.5 ms | 22.2 ms | 22.9 ms |  |
| frames of the replay page at 2 laps/s | 16.7 ms | 16.7 ms | 16.8 ms |  |
| 10 full replays of 78 laps leave nothing behind |  |  |  | 0.52 MB, 0, 0 |
| 200 driver changes leave nothing behind |  |  |  | 0.54 MB, 6, 0 |
| 80 page changes leave nothing behind |  |  |  | 0.38 MB, 0, 0 |
| frames of circuit, camera all | 16.7 ms | 16.8 ms | 16.8 ms |  |
| frames of circuit, camera car | 16.7 ms | 16.7 ms | 16.8 ms |  |
| frames of multi, camera all | 16.7 ms | 16.8 ms | 16.8 ms |  |
| frames of multi, camera car | 16.7 ms | 16.7 ms | 16.8 ms |  |
