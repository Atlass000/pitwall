# Race day

The page **Live** follows a race and makes a forecast after each lap of the leader. RACE_DAY.cmd opens it.

**It has never run against a real live feed.** Everything below was measured with recorded races or with an imitation of OpenF1 on this computer.

## Two sources

| Source | What it is | On the page |
|---|---|---|
| Recording | A race of 2025 or 2026 from the private archive, played at 1 to 60 times real speed | "Recording, not live", always |
| OpenF1 | The paid live access of OpenF1, with the owner's own account | "Live" while connected, otherwise "Live feed, not connected" |

The archive does not say when a value first became public. The recording assumes a delay of 3 seconds plus a random part, 8 seconds at most. Messages overtake each other. With faults, 2% come twice, 1% of the lap messages are wrong at first, and the connection breaks three times.

## Live access

It is off without the file `local/openf1.json`. Pitwall does not sign up, pay or ask for a password. The owner of an account writes the file:

```
{"username": "...", "password": "...", "laps": 57}
```

`laps` is optional and only needed for a new circuit. The file stays in `local`, which Git ignores. Name and password go to the token address of OpenF1 only, over HTTPS. They are not logged, shown or copied. Redirects are not followed.

Read on 2026-12-31 through a fetch tool that can return stored copies (copies of 2026-12-30 and 2026-12-31):

| Topic | What Pitwall does with it | Page |
|---|---|---|
| Token | Asks `POST https://api.openf1.org/token`, and again after 50 minutes, because a token lasts one hour | [auth](https://openf1.org/auth.html) |
| Messages | Listens at `wss://mqtt.openf1.org:8084/mqtt`. Uses `_id` for the order. Files each record by car and lap, not by `_key` | [auth](https://openf1.org/auth.html) |
| Limits | Keeps to 90% of 6 requests a second and 60 a minute. One connection of the ten allowed | [home](https://openf1.org/) |
| Price | 9.90 euro a month for the sponsor tier. Check it before paying | [home](https://openf1.org/) |
| Live window | Looks for a race from 30 minutes before its start | [home](https://openf1.org/) |
| Terms | Personal and non-commercial use only. See [DATA_SOURCES.md](DATA_SOURCES.md) | [home](https://openf1.org/) |

No other feed is used.

## How it works

1. A message is filed under the thing it describes. Repeats change nothing, corrections replace, an older number never overwrites a newer one. Wrong forms and other sessions are refused.
2. The cut is 30 seconds after the leader finished a lap, as on the replay pages. The forecast is made 10 seconds later, so that late messages can arrive. If nothing newer than the cut has come, it waits up to 75 seconds after the cut.
3. The inputs, the frozen network and the late-race rule are those of the replay pages. Rows after the cut are taken out first.
4. A forecast is never changed. A correction that comes later counts for the next lap only.
5. While the feed is broken, no forecast is made. After it, the missing records are fetched and the laps follow one by one.
6. Pages get one picture and then numbered changes over a WebSocket. A page that comes back names its last number. At most 32 pages can be open.
7. A server that was killed reads `local/live/now.json` and its stored forecasts, and goes on.
8. Only the computer that runs Pitwall can start and stop a race.

State of the data: fresh up to 15 seconds, late up to 60, then stale. Fast recordings get a small allowance on top. Stopped means that the race or the feed is over.

## Same forecasts as the stored ones?

All 47 races of 2025 and 2026 went through the live path. Tolerance: 0.000021 for chances, because stored values have five digits, and 0.02 for the expected place. Pit chances were compared too, with the pit model fitted as in `publish.py`.

| Run | Laps | Equal |
|---|---|---|
| Without faults | 2,783 | 2,725 |
| With faults | 2,783 | 2,598 |

Without faults only two races differ:

- **Australia 2025, all 56 laps.** Hadjar left the road on the formation lap. The feed shows no sign that he started, so the live path leaves him out. The official result counts him as a starter, and the stored forecasts used that. Largest difference of a win chance: 0.043.
- **Las Vegas 2026, laps 1 and 2.** The first gap of Lawson came 161 seconds after lights out. Until then he looked like a car that did not start. Largest difference: 0.015.

With faults 127 more laps differ. They used a lap time that was corrected after the forecast was made. The server counts such messages.

**Who started?** The feed has no word for it. A car counts as absent if no gap was measured by the first cut and it has no sector, speed or finished lap. This rule was written after looking at these same 47 races, so it is not tested on new ones. Without it the largest win difference in the eight races with non-starters is 0.18.

These are used test seasons. The comparison says that two programs agree. It says nothing new about accuracy.

## Rehearsal

`tests/browser_live.py` played Monaco 2025 and Monaco 2026 at 60 times speed in Chromium, with a laptop and a phone page. The pages were cut off twice, the feed broke, and the server was killed and started again after 5 seconds.

| | Monaco 2025 | Monaco 2026 |
|---|---|---|
| Forecast laps made | 77 of 77 | 77 of 77 |
| Win chances equal to the stored ones | 76, lap 10 differs by 0.0017 | 77 |
| Server back / both pages back | 1.8 s / 6.7 s | 2.0 s / 6.9 s |
| Message to page, median | 23 ms | 26 ms |
| Message to page, 95% / longest, breaks and catching up included | 1.1 s / 3.5 s | 0.9 s / 3.6 s |
| Server memory before / most | 339 / 382 MB | 332 / 377 MB |

At real speed for two minutes, with 31 readers: message to page 16 ms in the middle, 23 ms for 95%, 111 ms at most. The server used 6.5% of one core and 370 MB. This counts from the moment a message reaches this computer. The delay of the provider and the 40 seconds before a forecast come on top.

**What this shows:** a whole race passes through, breaks leave no hole, and a restart keeps the old forecasts.

**What it does not show:** how OpenF1 really behaves on a race day. Its real delays, order, corrections, fields and refusals are unknown here. A whole race at real speed was not run either.

## Not known or not tested

- The real service, its token, its broker and its limits.
- Whether the live order before the start is the final grid. In the archive it was, in all 47 races.
- A race that is stopped and continues on another day.
- Firefox, Safari, real phones, Windows.
- The pit chance is not shown, because the pit model is not stored as a file.
- The form of the drivers ends with the last race in the archive. The page names that race. Update the data before race day.

## Commands

```
python -m pytest tests/test_livefeed.py
PYTHONPATH=. python tests/test_livefeed.py [--faults] [2025/8]
PYTHONPATH=. python tests/browser_live.py BUILD_FOLDER
PYTHONPATH=. python tests/browser_live.py --real-speed BUILD_FOLDER
```
