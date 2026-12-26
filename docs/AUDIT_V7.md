# Independent audit of version 7

By the agent `audit`, who wrote none of the code. 25 and 26 December 2026. State audited: branch `v7-audit` at f7c7e46. The whole-race simulator and the learned policies were read on branch `v7-twin`, last at e59331c.

**Two looks.** The first look and its findings stand below as they were written. What became of them, and what is new, is in [Second look](#second-look) at the end.

**In short, first look.** The published scores are right: every number that was worked out again came back. The race forecasts do not look ahead. **The strategy pages do.** For half of all car-laps they use a lap time that was not finished, and now and then they name a tyre before the stop. That must be fixed before a release.

## Method

- Scores were rebuilt with own code in `scripts/audit_v7.py`: own inputs from the lap table, own forward pass of the network in plain numpy, own statistics. Only stored weights were taken over. Where an engine or a table of the author was used, the table below says so.
- Look-ahead was tested by making a second archive with another future and asking the real server for the same lap from both: `scripts/audit_v7_future.py`, `scripts/audit_v7_titles.py`.
- Whole races were replayed through a running server with an own client: `scripts/audit_v7_replay.py`. Half an hour of mixed traffic: `scripts/audit_v7_endurance.py`. Two stores compared by value: `scripts/audit_v7_store.py`.
- `tests/test_audit_v7.py` holds five tests that show findings A1 to A3. They are marked as expected failures. Remove the mark after the repair.

## Rebuilt numbers

| What | Claimed | Rebuilt | Difference | Own part |
|---|---|---|---|---|
| Win log loss 2025, network | 0.5579 | 0.5579 | below 0.0000001 | everything but the weights |
| the same, position and gap | 0.7880 | 0.7880 | below 0.0000001 | the same |
| Win log loss 2026, network | 0.9445 | 0.9445 | below 0.0000001 | the same |
| the same, position and gap | 1.0658 | 1.0658 | below 0.0000001 | the same |
| Network minus baseline, 2025 | -0.230 (-0.361 to -0.087) | -0.230 (-0.364 to -0.091) | bootstrap luck | the same |
| Network minus baseline, 2026 | -0.121 (-0.229 to -0.013) | -0.121 (-0.229 to -0.012) | bootstrap luck | the same |
| Stop within 5 laps, log loss 2025 and 2026 | 0.3649, 0.4015 | 0.3649, 0.4015 | none in ten digits, also at 1, 2, 3 and 10 laps | inputs, answers and scores. The trees are the stored ones |
| the same, table | 0.3720, 0.4127 | 0.3720, 0.4127 | at most 0.0001 | the table is fitted here too |
| Next compound 2026, 727 stops | 0.8202, right in 64.9% | 0.8215, right in 65.7% | +0.0013, +0.8 points | everything |
| Team-mate test, unseen races, circuits, season | 66.9, 66.4, 61.3% | 66.9, 66.4, 61.3% | none | method and scores. The 18 inputs are the author's |
| Interval over pairs, unseen races | 58.0 to 76.1% | 58.3 to 76.0% | bootstrap luck | the same |
| Car share of race pace, qualifying | 90.8, 91.9% | 90.8, 91.9% | none. With pace from the raw laps 90.7% | the same |
| Drivers' points since 1950 | 1,683 of 1,683 | 1,683 of 1,683 | none | everything |
| Title 1958 to 2003, gap rule | 1.5047 | 1.5047 | none | everything, all 46 seasons |
| Title 1958 to 2003, simulation | 1.0160 | 1.0144 | -0.002, other luck | everything, 1,000 draws |
| Simulation minus gap rule | -0.489 (-0.743 to -0.268) | -0.490 (-0.749 to -0.271) | the same | everything |
| Simulator from mid-race, win log loss 2025, 2026 | 0.873, 0.950 | 0.858, 0.951 | -0.015, +0.001, other luck | states and scores, not the engine |
| Whole-race simulator, win 2025 | 1.108, grid 1.172 | 1.107 to 1.114 with five seeds, grid 1.172 | other luck | scores and baseline |
| the same, 2026 | 1.389, grid 1.325 | **1.360 to 1.445**, grid 1.325 | see A7 | the same |
| the same, podium 2025, 2026 | 0.205, 0.222 | 0.202, 0.221 | other luck | the same |
| Monaco, 78 laps, energy: crank work from the fuel burned, 2025 and 2026 | 1,745.65 and 1,453.61 MJ | the same | none | sums here, the run is theirs |
| the same, what is left after all losses and the speed at the flag | - | 2.4 and 2.3 MJ | it fits the energy taken at the pit entry (estimate 2.2 MJ) and carried away by burned fuel | the same |
| Learned policies: PPO against dynamic programming | +0.46 (+0.39 to +0.54) places | +0.46 (+0.39 to +0.54) | other luck | forward pass, games and scores. Plans and engine are theirs |
| One stop at half distance, real teams | +0.47, +1.68 | +0.49, +1.72 | other luck | the same |
| Whole laps of telemetry, Melbourne 2025 | 40 of 921 | 40 of 921 | none | everything |

## Findings

### High

**A1. The strategy pages look ahead.** `pitwall/routes_strategy.py` lines 54 to 70 and 230, `pitwall/api.py` lines 279 to 282, 347 and 353, `pitwall/routes_sim.py` line 46.
- *Cause.* They take the leader's lap number as if it were the car's own. A car more than 30 s behind has not finished that lap yet, and a lapped car is a lap or more short of it.
- *Evidence.* 2025 and 2026, 52,316 car-laps: in 26,833 (51%) the median pace takes in an unfinished lap. It moves by more than 0.05 s in 7,604. In 333 a tyre set is named before its out lap had begun. Example: Melbourne 2025, leader on lap 33. ANT is on intermediates with 32 laps done, and `/plan` says "HARD, one lap old". With another future, 12 of the 13 tested laps with tyre records gave other answers on `/plan`, `/strategy` or both.
- *What it touches.* `/plan`, `/strategy`, the field `tyre_age` of `/races/{s}/{r}` and the wet-tyre warning of the simulator. The replay page is not affected: it uses `/replay`, which does this correctly. Forecast scores are not affected.
- *Why the tests missed it.* `test_the_future_cannot_change_the_plan` rewrites only answers that carry `date_start`, and the pace query has none. It keeps every tyre set and tries three cars.
- *Repeat.* `python scripts/audit_v7.py early`, `python scripts/audit_v7_future.py <empty folder> 2025 8 20`, `pytest tests/test_audit_v7.py --runxfail`.
- *Fix.* Use the car's own completed laps (`routes_replay.completed`) and the tyre sets with `known <= lap` from `routes_replay.known`, in all places.

### Medium

**A2. The circuit page marks a stop up to a lap early.** `pitwall/routes_circuit.py` line 91 also counts a car as in the pits when its *next* lap is an out lap. In 2025 and 2026 that is 1,735 of 4,059 pit marks. The gaps of the same page also come from later crossings, but the page says so. For the pit mark it does not. Fix: mark the out lap only, or say on the page that the mark can be a lap early.

**A3. Three disqualified drivers appear with a place.** Hamilton and Leclerc (United States 2023) and Russell (Belgium 2024) are `classified` and shown as 19th, 20th and 20th. F1DB has them as disqualified. The provider writes a number there and "D" for the seven others. All other classified orders of the 93 races equal F1DB. The three cars disqualified in China 2025 also show 0 laps, where F1DB has 56. The provider sends 0. Cause: `pitwall/etl.py` line 59. Fix: `classified` also needs a status other than Disqualified. The store must be rebuilt. The forecasts do not change, because places stay the same.

**A4. The browser evidence for Monaco is older than the build.** `docs/BROWSER_TEST_REPORT.md` says that every step ran on the merged build. The eight files for Monaco and the invented races are from 24 December, 18:42 to 19:05 UTC. The new timeline came at 19:42 UTC, the merge a day later. I ran them again on the present build: four Monaco seasons, 43 of 43 steps each, and 90, 100, 150 and 51 of 78 laps, all passed. Fix: store new evidence after the last merge.

**A5. README.md and docs/LIMITATIONS.md contradict version 7.**
- "The title simulation only tied a one-line points-gap rule" and "because the simulation did not beat it": by log loss it beat the rule on 46 unused seasons.
- The README does not say that the network is *worse* than position and gap on the last forecast (+0.110 and +0.231). That is a main result of version 7.
- "It was scored once" is history. 2025 and 2026 have been scored in three versions now.
- `web/src/lab.tsx` line 28 offers "24 unseen races" and "23 unseen races". They were unseen in training, but they are used test seasons.

**A6. LightGBM 4.7.0 still has CVE-2026-92786 without a fix.** It is S1 of the security report and still true.

### Low

**A7. The luck of the simulator is as large as some differences drawn from it.** With five seeds the win log loss of 2026 runs from 1.360 to 1.445. The setting "passing odds doubled" won against "as measured" by 0.013. The report should say that this choice is not certain. The conclusion "not measurably better than the grid" holds for every seed.

**A8. The mid-race simulator turns percent into seconds with the median lap of the whole race** (`pitwall/api.py` line 129, used in `routes_sim.py` line 61). Gaps move by some hundredths of a second, rarely by 0.15 s. Fix: the pace so far, as `/plan` intends.

**A9. A stored forecast that does not fit the race gives an internal error.** `pitwall/api.py` line 289 reshapes without a check. It happens when the tables are rebuilt and the forecasts are not. Fix: leave the forecast out, or answer 503.

**A10. An archive without the table `sessions` gives an internal error on `/coverage/{season}/{round}`.** The shared folder `/home/claude/v7/syn` is such an archive, made by an older script. A new synthetic archive works.

**A11. The constructors' study lists teams that first race later in the season.** `pitwall/title_study.py`, `team_names`. It changes only the 0.5% that is shared evenly.

**A12. Version numbers.** `pitwall/__init__.py`, `pyproject.toml` and `web/package.json` still say 6.0.0.

**A13. The security report is out of date in one count.** It names 6 medium remarks of Bandit. There are 15 now without the audit scripts, all in SQL texts and one URL check.

**A14. docs/REINFORCEMENT_LEARNING.md has the word STRESS where a table belongs.** Seen in the unfinished text on `v7-twin`. The run for it was still going.

## Look-ahead

15 cases in six races: Monaco 2025 and 2026 (red flag), Belgium 2025 (red flag), round 12 of 2026 (red flag), Canada 2026 (68 of 70 laps) and Italy 2023 (51 of 53). After the cut everything was deleted, the length and the result were changed and later races removed.

| Answer | Result |
|---|---|
| Inputs, order, gaps, running cars, published forecasts, "what moved the forecast" | the same |
| Timeline, race control, weather, WebSocket stream, replay facts | the same |
| Forecast before the start, whole-race simulator (three cases) | the same |
| Title forecasts of the app and the study (1976 to 2026), fingerprint rows | the same, except A11 |
| Pit plan and strategy | **differ, A1** |
| Mid-race simulator | differs slightly, A8 |
| Circuit page | differs, A2. The gaps are declared on the page |
| Old championship simulation for 2023 | differs, because 2023 trained it. The answer says so |

**Test seasons.** Three choices were made on 2025, and `STRATEGY_V7.md` says so. The written plans were not changed after the scores: Git shows no line removed from any of the five plans. I found no undisclosed choice on 2025 or 2026. Commit times are the only witness.

**What an answer holds.** `/races/{s}/{r}` sends the whole race at once, so a program can read the end from its length. The pages cut it at the chosen lap.

## Races from the grid to the flag

Own client, every lap forward and back, eight real races and five invented ones.

- Monaco 2023 to 2026: rows 0 to 78, 77 forecasts, one lap to go at 77, the flag at 78, no stop possible on the last lap. Going back gives the same answers as going forward.
- Chances add up to 1, 3 and 10 within rounding, and win is never above podium, nor podium above top ten.
- The results equal the records of Jolpica in place, points, laps, status and grid. The order equals F1DB for all 93 races, except A3.
- 90, 100, 150, 44 and 51 of 78 laps with 20 to 26 cars: no fault.
- 3,000 strange requests (laps, seasons, codes, stops, paths): 200, 404, 422 and 503, and the 500 of A10. No file and no internal text came out.

## Store

A new build from the 519 raw answers took 27 s and 519 MB. All 16 tables have the same values as the shared store. The stored forecasts of 2025 and 2026 came out the same to the last digit, 57,629 rows. The raw folder was not changed.

## Endurance

Server on two shared cores, load 4.1 on average.

| | |
|---|---|
| Duration, requests | 35 minutes, 26,656, no internal error, none refused as busy. The time budget per address was switched off |
| WebSocket replays of 78 laps | 799 whole, 734 cut midway and resumed, no message lost or doubled |
| Memory | 449 MB at the start, 710 at the peak, 693 at the end |
| Threads, open handles | 14 to 24, 9 to 17, back to 9 |

Memory was still growing after half an hour. So I asked for the same 98 pages 42,480 times: it stayed at 704.2 MB for seven minutes. The growth is the caches filling up and not a leak. How high they get when every race has been asked for was not measured.

The page test `endurance` passed all nine steps under load 3.9: ten replays add 0.5 MB, no nodes and no listeners, 60 pictures a second.

## Security

- Still true: S1 to S6. A crafted model file with `os.system`, `getattr` or a dotted name is refused. Foreign hosts, foreign origins and `null` get 403, on the socket too. The server listens on 127.0.0.1.
- Git: 474 files, no private data, no key in the history since `v6-baseline`. `reports/` holds scores and averages only.
- `npm audit`: nothing. `pip-audit`: LightGBM. The old `filelock` 4.2.10 of this computer has findings too; PyTorch brings it, so a new install must be audited once more.
- S7, S8, CodeQL and file rights on Windows were not checked.

## Not checked

A graphics card, Windows, Firefox and WebKit, real providers, the CFD runs, the FIA limits at their source, the advice backtest, the undercut model, the life of a tyre set, the phase benchmark and the 14 compared networks. The stress table of the learning study did not exist. The installation and the release archive did not exist.

## Repeat

```
export PITWALL_STORE=...
python scripts/audit_v7.py scores stops compound fingerprint points title energy simulator early whole
AUDIT_RL=<folder of the trained policies, local/rl> python scripts/audit_v7.py policies levelled
python scripts/audit_v7_future.py <empty folder>
python scripts/audit_v7_titles.py <empty folder>
python scripts/audit_v7_store.py <store> <other store>
python scripts/audit_v7_replay.py http://127.0.0.1:8783 real
python scripts/audit_v7_endurance.py http://127.0.0.1:8783 <process id> 35
```

Full suite on this branch: 763 passed, 2 skipped, 5 expected failures. The 36 tests of version 4 pass. The built page equals `web/dist` file by file.

# Second look

26 December 2026, state b28f043: version 7 with the simulator, the learned policies and the repairs. Nothing here is taken from the reports of the others unless it says so.

**In short.** The high finding is closed, and I found no other fault of that kind. Nothing I found blocks the release. Three small points are open.

## What became of the findings

| | State | How I checked it |
|---|---|---|
| A1 strategy pages look ahead | **closed** | 53,249 car-laps of 2025 and 2026 through the functions the pages now use: no tyre set and no lap too early. The old rule gives 336 and 26,831 on the same car-laps. 248 random car-laps asked from `/plan` and `/strategy`: all right. Five new cases of a changed future, two of them in the rain races Melbourne and Silverstone 2025: no difference in plan, strategy, tyre age or simulator. The 15 cases of the first look, run again: the same |
| A2 pit marks a lap early | **closed** | None in all races of 2025 and 2026 |
| A3 disqualified cars with a place | **closed** | Classified order equals F1DB in 93 of 93 races. Against the old store three cells differ, in one column of one table. A store I had built from the raw files differs in the same three |
| A4 old browser evidence | **closed** | The records are from after the last change of `web/dist`. A new build equals it file by file. I ran Monaco 2025 (43 steps) and all 24 pages again, from the unpacked archive |
| A5 texts against the results | **closed** | README, LIMITATIONS and the model page say it now. One new slip, A16 |
| A6 LightGBM advisory | open, no fix exists | `pip-audit` on the new installation finds this one only |
| A7 luck of the simulator | **closed** | Written into SIMULATOR.md |
| A8 median lap of the whole race | **closed** | The changed future no longer moves the mid-race simulator |
| A9 forecasts that do not fit | **closed**, read in the code | Answer 503 with the way out |
| A10 archive without sessions | **closed** | The old synthetic archive gets 503 with the way out |
| A11 later teams in the constructors' study | open, no visible effect | |
| A12 version, A13 count, A14 missing table | **closed** | 7.0.0 in all three files, the count, the table |

`scripts/audit_v7.py early` counted the old formula. It now asks what the server answers, and shows the old count beside it.

## New findings, all low

**A15. The circuit page knows a retirement from the future.** It says "out" and "No more lap times, so not on the track" as soon as a car never reaches the line again. That can be up to a lap before the car stopped. In 255 of 53,249 car-laps the race page still counts the car as running at that lap, for example GAS on laps 8 and 9 of Monaco 2025. The page explains that its gaps come from the next time at the line. It does not say so of "out". Early places on that page also shift a little with the usual lap time of the whole race, when lap 1 has no start time (round 12 of 2026). Fix: one sentence there, or "out" only when the race page says it.

**A16. "Seven methods" are six.** README.md line 29 and CHANGELOG.md line 17. The study has DQN, Double DQN, Dueling DQN, PPO, imitation and offline learning.

**A17. The installation log I was given ends in a failure.** SETUP on the build before the last one stopped with exit code 1: 1 failed, 692 passed, 142 skipped. See below. Nobody has seen a complete SETUP run of the last build end with 0.

## Learned policies

- The comparison was rebuilt in the first look. Of the new stress table I rebuilt the case that matters most, wear that levels off, with other luck: PPO +0.02 (-0.08 to +0.11) places against dynamic programming, published -0.01 (-0.11 to +0.09). One stop at half distance +0.52, published +0.49. The other two cases were not rebuilt.
- The text is fair. It says that PPO draws level there, that this is probably a weakness of the planner, and that nothing of it speaks about real races.

## The archive

Build with the checksum 5045048395c4ea4719e256d5f96aefb07fe32169972dce4152833d45aba6ec76, from commit b28f043.

- 498 files, every checksum right, nothing unlisted but the manifest itself. Every file equals Git, apart from Windows line ends in the `.cmd` files.
- No timing data, no key, no name or number of the owner, no path outside, no link. One Parquet file: forecasts made from open data.
- Unpacked in an empty folder and run in the environment that SETUP had made (pandas 3.1, scikit-learn 1.10, DuckDB 2.0): 693 passed, 142 skipped, because the private data are missing there. It starts without the data, shows the open pages, and answers 503 with a reason elsewhere. With the data it passes the Monaco scenario.
- The stored models give the same scores with these newer packages: win log loss and stop forecast to all printed digits. scikit-learn warns about its version. The warning is harmless today.
- START and STOP, called through Python, open and close the server.

**The changed test.** The old test fails when the shell has switched Ctrl+C off for its children, and passes otherwise. I repeated both. The new one restores the normal meaning of Ctrl+C before it starts the program and puts the old one back afterwards. It still asks for the same exit code and the same words. The change is honest: it repairs the surroundings of the test and not the result.

**The last build**, with these grades inside, did not exist when this was written. It may differ from the one above only in documents, reports and audit scripts. To check:
`python scripts/make_release.py`, then compare the `files` of both manifests.

## Speed, quiet machine

The published run holds 117 of 118 limits. My short run held 94 of 96: the middle time of the simulator was 2.3 s and that of the lap model 3.2 s, against 2. So the lap model is near its limit and not safely below it.

## Tests

833 passed, 2 skipped, with the private data. 36 of version 4 passed. 31 page tests passed.

## Still not checked

A graphics card, Windows and every `.cmd` file, Firefox and WebKit, a real download, CodeQL, the CFD runs, the FIA limits at their source, the backtest of the pit advice, and what the first look lists.
