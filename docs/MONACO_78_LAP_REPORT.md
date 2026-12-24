# Monaco: 78 laps from the grid to the flag

This was the first job of version 7. Version 6 stopped one lap early, on all four Monaco races in the archive.

## What was wrong

| Reported behaviour | Found | Cause | Fix |
|---|---|---|---|
| Replay ends at distance minus one | Yes, at lap 77 of 78 | The page took the number of laps from the length of the forecast list. There is no forecast at the flag | The page reads the lap range from the race timeline |
| Result shown a lap early | Yes, at lap 77 | "Last forecast" was treated as "end of the race" | The result has its own endpoint. The page asks for it at the flag |
| Simulator starts at distance minus six at the latest | Yes | A fixed limit in the page | The limit comes from the timeline |
| Server refuses the last valid lap | Yes, lap 77 gave "That car was not running" | An off-by-one check | Laps 1 to 77 are accepted. Lap 78 is refused with a reason |
| Limits at 90 or 99 laps | Yes, `le=90` and two-digit stops | Fixed limits | Checked against the race itself |
| Planned distance used for the real one | Yes | Both were called "distance" | Scheduled, known and completed distance are separate |
| Old answers after a quick change | Yes, in the simulator | It kept showing the last answer for the same driver, even for another lap or race | Only the answer to the present question is shown |
| Chart picks drivers with future forecasts | Yes | The top six came from the whole race | Chosen lap by lap from the past, with a test |

## More that the work turned up

- The full result, with places and points, was sent to the browser with lap 1. Now nothing before the flag contains it. The simulator and strategy pages show what really happened only after a click.
- A red flag never ended in the archive tables, so its band ran to the end of the race. A safety car period in Mexico 2026 was lost for the same reason. Both are fixed. All other tables were rebuilt and are equal by value.
- Podium chances added up to as much as 3.37 instead of 3, on 848 of 4,203 laps. The step that keeps "podium at least as likely as win" did not share out the rest. Totals are now exact. Win chances did not change.
- A car without a finished lap 30 seconds after the leader ends lap 1 was called "out". It now says "no lap yet".
- The strategy code looked up the distance by circuit name. A synthetic race exposed that.

## The scenario in a real browser

`python tests/browser_monaco.py <folder> <season>` opens the app, plays every lap, checks laps 30, 60, 72, 76, 77 and 78, compares every row of the result with the source, goes back to 77, restarts, changes the driver 40 times quickly, changes the race during play, simulates from lap 77, and lets the 3D circuit run to the flag. It repeats laps 1, 77 and 78 at seven window sizes. Chromium 159.0.8154.112, real server, real data.

| Season | Laps run | Laps seen while playing | Checks passed | Result |
|---|---|---|---|---|
| 2023 | 78 | 78 | 43 of 43 | passed |
| 2024 | 78 | 78 | 43 of 43 | passed |
| 2025 | 78 | 78 | 43 of 43 | passed |
| 2026 | 78 | 78 | 43 of 43 | passed |

## The data behind it

| Season | Cars | Laps in the archive | Duplicates | Laps without a time | Classified | Lap counts agree with the result | Order changed after the flag |
|---|---|---|---|---|---|---|---|
| 2023 | 20 | 1,515 | 0 | 2 | 19 | yes | Pérez, Hülkenberg |
| 2024 | 20 | 1,237 | 0 | 20 | 16 | yes | none |
| 2025 | 20 | 1,425 | 0 | 2 | 18 | yes | none |
| 2026 | 22 | 1,452 | 0 | 7 | 16 | yes | 12 cars |

Where all three sectors are recorded, they add up to the lap time.

## Limits

- **2024 was stopped on lap 1 and restarted.** The archive has no race control messages for 2023 and 2024, so the timeline cannot show that red flag. It shows "racing". On lap 1 only 7 cars had crossed the line by the cut, and the forecast model gives the other 13 no chance on that lap.
- 2023 and 2024 have no tyre records, so the strategy page has nothing to say there. It states that.
- 2023 has no forecasts, because those races trained the model.
- The archive does not hold the time at which a classification was published.
- Car positions on the 3D circuit are estimates from gaps in seconds, not GPS.
- Firefox and WebKit: see [BROWSER_TEST_REPORT.md](BROWSER_TEST_REPORT.md).

Tests: `tests/test_endurance.py`, `web/test/laps.test.ts`. Evidence: `docs/evidence/v7/`.
