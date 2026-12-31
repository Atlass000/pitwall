# Contract for version 7.2: the forecast before a race, and the race day

One goal: before any race the system gathers what is publicly known, says what it knows and from when, and forecasts from that. On race day it follows the race live.

## Who owns what

| Part | Files | Gives | Takes |
|---|---|---|---|
| Weekend and news | `pitwall/weekend.py`, `pitwall/news.py`, `pitwall/season_2027.json`, `tests/test_weekend.py`, `docs/NEWS.md` | `state.json` | providers |
| Model | `pitwall/nextrace.py`, `pitwall/routes_next.py`, `tests/test_nextrace.py`, `docs/PROTOCOL_V72.md`, `reports/nextrace_v72.json` | the forecast, locks, the API | `state.json` |
| Page | `web/src/next.tsx`, `web/test/next.test.ts`, `tests/browser_next.py` | the page "Next race" | the API |
| Live | `pitwall/livefeed.py`, `web/src/live.tsx`, `tests/test_livefeed.py`, `docs/LIVE.md` | the page "Live" | a live provider or a recorded race |

Shared files (`pitwall/api.py`, `web/src/main.tsx`, `pitwall/launcher.py`) get one or two lines from each part. The lead merges them. `web/dist` is built by the lead only.

## state.json

`local/next/{season}-{round:02}/state.json`, written whole and swapped in one step. All times are UTC, ISO 8601. All ids are F1DB ids (`lando-norris`, `mclaren`, `bahrain`).

```
{season, round, name, circuit_id, race_utc | null, sprint: bool, read_utc,
 sessions: [{name: fp1|fp2|fp3|sprint_qualifying|sprint|qualifying|race, start_utc | null, state: done|waiting|cancelled|unknown}],
 entries: [{driver_id, constructor_id, number, code, name, new: bool, source}],        # who is expected to race now
 results: {fp1: [{driver_id, best_ms, laps}], ..., qualifying: [{driver_id, position, q1_ms, q2_ms, q3_ms}]},   # only finished sessions
 grid: null | [{driver_id, position}],                                                # the official grid, once published
 weather: null | {source, read_utc, race: {rain_chance, rain_mm, air_c, wind_ms}},
 facts: [Fact], sources: [{name, url, read_utc, state: ok|failed|refused, note}]}
Fact = {id, kind: grid_penalty|pit_lane_start|substitution|not_racing|power_unit|upgrade|other, driver_id | null, constructor_id | null, places | null,
        title, source: {name, url}, published_utc, read_utc, status: official|reported, usable: bool, why_not | null}
```

`title` is at most the headline of the source. No article text is stored or shown. A fact is `usable` only when its kind has a defined effect and it names exactly one driver or team of the entry list.

## The forecast

`nextrace.forecast(state, now)` uses only what was published at or before `now`.

```
{season, round, name, stage: before_weekend|after_practice|after_qualifying|on_the_grid, made_utc, known_until_utc, model, version, kind: "predicted",
 drivers: [{driver_id, name, code, constructor_id, team, win, podium, points, retire, grid: {middle, low, high, known: bool}, without_news: {win, podium, points}}],
 used: [{fact_id, driver_id, effect}], ignored: [{fact_id, why}], missing: [text]}
```

The API adds two fields to it: `from_lock: bool` and `sha256: text | null`. Before the start `from_lock` is false. From the start on the API gives the last valid lock from before the start, unchanged, with its own `stage`, `made_utc` and `sha256`, and `from_lock: true`. Without such a lock it calculates from what was public before the start: `from_lock: false`, and `made_utc` is the time of the calculation, which is after the start. The `note` says which of the two it is.

Rows are sorted by `win`. Chances of a race add up: win 1, podium 3, points 10.

## Locks

`local/next/{season}-{round:02}/locks.jsonl`, append only: `{seq, stage, made_utc, sha256_of_state, forecast, previous_sha256, sha256}`. A lock made after the start of the race is refused. Scores come only from locks.

## API, prefix /api/v1/next

- `GET ""`: `{race: {season, round, name, circuit_id, circuit, race_utc, sprint, sessions}, forecast | null, facts, weather, sources, locks: [{seq, stage, made_utc, sha256}], circuit_history: [{year, winner, pole}], calendar: [{season, round, name, circuit_id, race_utc, sprint, has_state}], note}` for the first race that has not started
- `GET /{season}/{round}`: the same for one race
- `GET /report`: the scores of the study by stage, and of the locks once races are over

## Rules for everybody

- Used test seasons: 2014 to 2026. Every new comparison on them is development and says so. The next clean test is 2027.
- Every number on screen is measured, estimated, predicted or simulated.
- A missing thing is shown as missing. Nothing is invented. Test data say that they are invented.
- No login, no paywall, no way around a refusal or a limit. A provider that refuses is recorded as refused.
- Text on pages is simple English. Setup and command messages are Turkish and English.
