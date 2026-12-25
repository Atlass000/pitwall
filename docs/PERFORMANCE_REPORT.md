# Performance report

## Server

Measured on 2026-12-25 with `python scripts/load_test.py --publish`. Raw numbers: [performance_v7.json](../reports/performance_v7.json).

**107 of 118 limits held.** Not held: explain p50 (0.329 against 0.25), explain p95 (1.153 against 1.0), lap file p50 (0.267 against 0.1), lap file p95 (0.651 against 0.5), lap model p50 (9.926 against 2.0), lap model p95 (18.279 against 5.0), lap model p99 (21.51 against 10.0), laps p50 (0.159 against 0.1), simulator p50 (9.689 against 2.0), simulator p95 (18.984 against 5.0), simulator p99 (22.464 against 10.0).

- Machine: Intel(R) Xeon(R) Processor @ 2.30GHz, 2 threads, 8.4 GB, linux, Python 3.13.18. Other programs used it at the same time: load 0.5 before and 8.8 after. A laptop of today is faster.
- 5000 measured requests from 6 readers at a time, after 2500 to warm up. 2500 more followed to watch the memory. Seeds 1, 2 and 3. 14 requests a second.
- Start to first answer: 7.5 s. Memory: 210 MB at the start, 684 at the peak, 649 after the measurement and 671 at the end.
- The six readers never pause, so this is the server at its limit and not a normal evening. Simulations and lap models share one lane on two cores, so one of 1 to 2 seconds waits for those of the others. The time budget per address is switched off for the test.
- Failed requests: 0. Answers by status: 200: 7483, 422: 17. Status 422 is a correct answer, for example when no legal plan fits any more.
- 20 WebSocket replays at the same time: messages came 1 ms late in the middle and 6 ms at P95.

Warm: the same server under the full mix. Cold: the first question to a server that has just started.

| Request | Asked | P50 | P95 | P99 | Limits for P50, P95, P99 | Cold | Limit for cold |
|---|---|---|---|---|---|---|---|
| simulator | 85 | 9.69 s **over** | 18.98 s **over** | 22.46 s **over** | 2.00 s, 5.00 s, 10.00 s | 2.09 s | 10.00 s |
| lap model | 45 | 9.93 s **over** | 18.28 s **over** | 21.51 s **over** | 2.00 s, 5.00 s, 10.00 s | 586 ms | 10.00 s |
| title | 104 | 97 ms | 2.72 s | 3.20 s | 2.00 s, 5.00 s, 10.00 s | 1.23 s | 10.00 s |
| explain | 690 | 329 ms **over** | 1.15 s **over** | 1.68 s | 250 ms, 1.00 s, 2.00 s | 875 ms | 5.00 s |
| strategy | 160 | 244 ms | 764 ms | 1.09 s | 2.00 s, 5.00 s, 10.00 s | 2.35 s | 10.00 s |
| lap file | 57 | 267 ms **over** | 651 ms **over** | 721 ms | 100 ms, 500 ms, 1.00 s | 51 ms | 2.00 s |
| tyres | 48 | 39 ms | 539 ms | 766 ms | 2.00 s, 5.00 s, 10.00 s | 2.20 s | 10.00 s |
| laps | 425 | 159 ms **over** | 398 ms | 491 ms | 100 ms, 500 ms, 1.00 s | 88 ms | 2.00 s |
| circuit cars | 255 | 32 ms | 314 ms | 634 ms | 100 ms, 500 ms, 1.00 s | 1.19 s | 2.00 s |
| page files | 206 | 69 ms | 290 ms | 654 ms | 100 ms, 500 ms, 1.00 s | 18 ms | 2.00 s |
| drivers | 55 | 34 ms | 232 ms | 758 ms | 2.00 s, 5.00 s, 10.00 s | 3.48 s | 10.00 s |
| result | 247 | 27 ms | 198 ms | 410 ms | 100 ms, 500 ms, 1.00 s | 683 ms | 2.00 s |
| races | 255 | 70 ms | 196 ms | 268 ms | 100 ms, 500 ms, 1.00 s | 129 ms | 2.00 s |
| health | 105 | 43 ms | 152 ms | 230 ms | 100 ms, 500 ms, 1.00 s | 8 ms | 2.00 s |
| models | 55 | 45 ms | 147 ms | 309 ms | 100 ms, 500 ms, 1.00 s | 64 ms | 2.00 s |
| race | 779 | 36 ms | 139 ms | 235 ms | 100 ms, 500 ms, 1.00 s | 705 ms | 2.00 s |
| before | 265 | 25 ms | 136 ms | 261 ms | 100 ms, 500 ms, 1.00 s | 359 ms | 2.00 s |
| history race | 208 | 43 ms | 130 ms | 176 ms | 100 ms, 500 ms, 1.00 s | 441 ms | 2.00 s |
| history season | 206 | 31 ms | 129 ms | 246 ms | 100 ms, 500 ms, 1.00 s | 409 ms | 2.00 s |
| research | 154 | 32 ms | 126 ms | 204 ms | 100 ms, 500 ms, 1.00 s | 19 ms | 2.00 s |
| wing study | 60 | 27 ms | 126 ms | 192 ms | 100 ms, 500 ms, 1.00 s | 6 ms | 2.00 s |
| telemetry list | 50 | 30 ms | 123 ms | 258 ms | 100 ms, 500 ms, 1.00 s | 56 ms | 2.00 s |
| circuit shape | 109 | 24 ms | 115 ms | 161 ms | 100 ms, 500 ms, 1.00 s | 7 ms | 2.00 s |
| tyres by age | 38 | 24 ms | 113 ms | 153 ms | 100 ms, 500 ms, 1.00 s | 6 ms | 2.00 s |
| history drivers | 161 | 32 ms | 112 ms | 156 ms | 100 ms, 500 ms, 1.00 s | 307 ms | 2.00 s |
| statistics | 49 | 28 ms | 101 ms | 152 ms | 100 ms, 500 ms, 1.00 s | 11 ms | 2.00 s |
| history seasons | 80 | 24 ms | 94 ms | 169 ms | 100 ms, 500 ms, 1.00 s | 185 ms | 2.00 s |
| data status | 49 | 20 ms | 71 ms | 237 ms | 100 ms, 500 ms, 1.00 s | 66 ms | 2.00 s |

**Earlier full runs.** The limits were written before the first one and never changed.

| Run | Load of the machine | Limits held | What happened |
|---|---|---|---|
| 2026-12-24 20:28 UTC | 4.4 before, 8.4 after | 113 of 118 | Not usable. The time budget refused 1,601 of 7,500 requests with status 429. The budget was raised from 120 to 300 s for readers and is off in this test since then |
| 2026-12-24 20:59 UTC | up to 11 during the run | 101 of 118 | One simulation was refused after waiting 30 s. Tests of the same project ran at the same time |
