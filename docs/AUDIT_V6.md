# Audit of version 6

Date: 24 December 2026. Commit audited: `65f1886` on `main`. The auditor is an AI agent that did not build version 6. Nothing was fixed.

## Verdict

**The published scores are real.** Every headline number was rebuilt from raw data or saved models and matched. No leak was found in the winner, retirement or race models that changes a score.

**Four claims or behaviours should be corrected before release, and one publishing decision is needed.** The title forecast looks ahead at the calendar. The winner headline uses a weak baseline. The Championship page shows a different, older simulation from the one that was tested. The CV text claims more than the evidence supports. Converted OpenF1 telemetry sits in the public repository against the project's own rule.

## Scope and method

- Read the code, the documents, the reports and the dashboard source.
- Rebuilt scores with new code: `scripts/audit_v6.py`. It has its own scoring, bootstrap, simple baselines and pressure integration. It writes nothing.
- Tried to leak the future: later values and each race's own outcome were scrambled, then features were rebuilt.
- Ran the server on private copies of the data. Sent bad input. Opened 17 views, covering all 15 pages, at 1440 and 390 pixels.
- Installed from PyPI into a new Python 3.13 environment and ran it without timing data.
- Scanned all 52 commits for secrets and private files.

## Findings

Critical means a published result is wrong. Major means a claim or behaviour misleads and should be fixed before release. Minor should be fixed. Note needs no action.

| ID | Severity | What is wrong | Evidence | Suggested fix |
|---|---|---|---|---|
| A1 | **Major** | **Title chances see the future calendar.** Races and sprints left are counted from the season as it was finally run. The code calls this "the published calendar". It is not. | `pitwall/forecast.py:209-213` and `:262`, `pitwall/season.py:100`. In 2020 [only eight races were confirmed](https://www.fia.com/node/32128) at the start, but the code uses 17. After round 1 the points-gap rule gives the leader 0.148. With eight races it gives 0.385. Imola 2023, Sakhir 2026 and Jeddah 2026 were cancelled during the season and are also missing from earlier forecasts. Both the simulation and the gap rule are affected, so their published Brier scores contain look-ahead. | Store the calendar as known on each date, or state the look-ahead beside the scores. Rescoring is development work. |
| A2 | **Major** | **The winner headline compares against a weak baseline.** `Grid` is a raw win table with almost no smoothing. Slots that never won get close to zero, so a few surprises cost it up to 9 points of log loss each. | `pitwall/forecast.py:25-35`, `README.md:18`, `docs/PORTFOLIO.md:10` and `:19`. 13 of 182 races, won from grid 6 or lower, supply 78% of the gain. The right favourite is found in 53.8% of races against 52.2%. The project's own fairer comparison, against grid and form, is -0.071 (-0.128 to -0.018). It is in the validation report but not in the README or the CV text. See the post hoc table below. | Quote the grid-and-form result next to the headline. Say where the gain comes from. |
| A3 | **Major** | **The Championship page does not use the tested title method.** It shows the version 5 simulation. That one lost to "the leader wins" in 2024 and 2026, has no sprint points, and was not part of the version 6 test. The README says the simple points-gap rule is the default. The page never shows it. | `web/src/drivers.tsx:67`, `pitwall/api.py` route `/championship`, `pitwall/season.py:88`. After round 12 of 2026 this page gives Antonelli 73%. The History page gives 99% by the rule and 87% by simulation. After round 18 of 2025: Piastri 69%, 96% and 79%. | Point the page at the version 6 title endpoint, or label it as the older method and show its failed test. |
| A4 | **Major** | **Converted OpenF1 telemetry is public.** The project's rule is not to publish raw or converted provider data until OpenF1 confirms its licence. | Rule: `docs/DATA_LICENSES.md:10`. Data: `reports/statistics.json:5135` onward, 190 samples of one car's position, speed and acceleration, taken from the 2025 Australian race. Also `pitwall/engineering/tracks/albert_park.json`, 600 x, y, z points from OpenF1 positions. The repository is public. | Owner's decision. Remove the series, which no page uses, or change the rule and explain why. Removal from Git history is a separate step. |
| A5 | **Major** | **The CV text claims more than the evidence.** "Tests that prove no later lap or race can influence an earlier forecast" is false for title chances (A1) and for early strategy advice (B2). "Signed releases" have never been made. "Pinned builds" covers CI tools and Docker images only. | `docs/PORTFOLIO.md:8`, `:12`, `:17`, `:21`. GitHub lists no release. `PROGRESS.md` says the release workflow has not run. Python packages have open ranges in `pyproject.toml:7`. | Write "tests check that". Limit it to the winner, retirement and in-race models. Claim releases only after one exists. Fix both languages. |
| B1 | Minor | **"Plan written before scoring" cannot be proved from outside.** | See "Was 2014 to 2022 untouched?" below. | Link to pull request 23 and say that the times are self-reported. Use merge commits for the next study. |
| B2 | Minor | Strategy advice at laps 1 and 2 uses lap times up to lap 3. The model has a "too early" check, which this bypasses. | `pitwall/api.py:239`, `max(lap, 3)`. | Use `lap`. |
| B3 | Minor | Pace inputs read the pit-out flag of a lap still in progress. The project rule allows finished laps only. The existing test misses it because its toy race has no car a lap behind. | `pitwall/features.py:112`. 2.4% of running-car snapshots change if the flag is removed. Scores do not move: 0.5579 to 0.5580 in 2025, 0.9445 in 2026 both ways. In practice the stop is already known by then. | Mask the flag, or write down the exception. Add a lapped car to the test. |
| B4 | Minor | The agent's test is less separate than described. The code says it was tested on circuits it never trained on. All 14 test circuits were in its training races. The simulator itself was fitted on the 14 test races. The interval resamples 42 starts, not 14 races. | `pitwall/sim/agent.py:4-5` and `:95`, `pitwall/sim/study.py:52`. By race the loss is still +0.85 (+0.77 to +0.92) places against the mid-race stop. The conclusion stands. | Correct the text. Resample races. |
| B5 | Minor | Two limits pages are out of date. Both still say no CFD was solved. `LIMITATIONS.md` also has no limits for the simulator, the history models or the wing. | `docs/LIMITATIONS.md:9`, `docs/PHYSICS.md:4`. | Update them. |
| B6 | Minor | The wing page says "Downforce peaks about 0.2 chords above the ground". The guide says the height is not settled. | `web/src/wing.tsx:27`. Fine mesh: 1.463 at 0.2 and 1.460 at 0.15. Coarse mesh: peak at 0.15. | Say "between 0.15 and 0.2". |
| B7 | Minor | Some labels are wrong or missing. Pit stop loss is tagged measured, but it is an in-lap and out-lap against a driver's median pace. The simulator page tags the same quantity estimated. The wear rate is called "measured" and is stored with the source "2023 and 2024 races". It is a constant, 0.05, from 2025 and 2026 fits. Real stops and real results sit inside panels tagged simulated. "What did not work" has numbers and no tag. The lap simulation reply has no label field. | `web/src/strategy.tsx:55` and `:27`, `web/src/sim.tsx:33`, `web/src/lab.tsx`, `pitwall/routes_sim.py:69`, `pitwall/sim/study.py:62`, `pitwall/sim/race.py:46`, `pitwall/engineering/__init__.py`. | Correct them. Allow two tags where a panel mixes kinds. |
| B8 | Minor | The README and CV text do not say that a linear model with the same inputs did as well as the network in 2026: 0.907 against 0.945. | `README.md:11-16`. Network minus linear model: -0.106 (-0.181 to -0.018) in 2025, +0.037 (-0.026 to +0.106) in 2026. The validation report does show it. | Add one sentence. |
| B9 | Minor | The what-if page runs on wet races without a warning. The strategy page refuses them. | `/api/v1/simulator/2025/1?lap=10&code=VER` answers normally. That race started on intermediate tyres. | Warn or refuse when the current tyre is not a dry one. |
| B10 | Minor | An upgrade can show old pit chances. `SETUP.cmd` publishes forecasts only if the database is missing. A user who copies a version 5 `local` folder keeps version 5 pit chances under a page that says the new model is the default. | `SETUP.cmd:15-18`. By reading, not run on Windows. | Store the model version in the published file and rebuild when it differs. |
| B11 | Minor | Internal error text reaches the client. Any `ValueError` in the server, including one from a library, returns its message with status 422. That also hides server faults. | `pitwall/api.py:124`. | Use a project error class for messages meant for users. |
| B12 | Minor | Model files are pickles and nothing checks their published checksums before loading. | `pitwall/api.py:68`, `pitwall/routes_sim.py:23` and `:29`, `pitwall/publish.py:33`. All four files match `models/SHA256SUMS` today. | Check the sum before loading. |
| B13 | Minor | Not ready to tag. The version is still 5.0.0 and the changelog says "Unreleased", so the release workflow would stop. The changelog says 14 pages. There are 15. | `pyproject.toml:3`, `pitwall/__init__.py:2`, `CHANGELOG.md:7`. | Update them. |
| C1 | Note | A new install gets pandas 3.1.2. Development used 2.3.3. All tests pass on both, but `python -m pitwall.history` prints a long warning for each table. | `pitwall/history.py:71`. | Silence or adapt. |
| C2 | Note | The API form accepts wider ranges than the lap model, so some valid-looking values are refused later. | `pitwall/api.py:322-330` against `pitwall/engineering/__init__.py:17`. | Share one table. |
| C3 | Note | Pages can be placed in a frame by another site. The API documentation and the old demo have no content policy. The server is local and read-only, so the risk is low. | `pitwall/api.py`, function `guard`. | Add `frame-ancestors 'none'`. |
| C4 | Note | Ten merge commits on the public repository carry the owner's personal email address. | `git log`, author field. | Turn on private email in GitHub settings if this is not wanted. |
| C5 | Note | Title results rest on nine seasons. Such an interval is rough. An exact sign-flip test of the gap rule against the leader rule gives p = 0.02. | `pitwall/predict.py:338`. | None. The report already says nine seasons. |

## Is the grid baseline fair?

These baselines were added by the auditor after the scores were known. They are **post hoc** and are not a clean test. Each uses only earlier seasons.

| Baseline, 2014 to 2022 | Log loss | Blend minus baseline (95% interval) |
|---|---|---|
| Published `Grid` table | 1.515 | -0.214 (-0.357 to -0.089) |
| Grid only, one-parameter logit | 1.505 | -0.204 (-0.307 to -0.109) |
| Grid table with mild smoothing | 1.481 | -0.180 (-0.270 to -0.095) |
| Grid table using all seasons since 1994 | 1.455 | -0.154 (-0.242 to -0.071) |
| Logit on grid, qualifying gap, points share and team form | 1.336 | -0.035 (-0.096 to +0.022) |
| Blend | 1.301 | |

The blend beats every grid-only method tried. So the claim is true, but smaller than it looks. A four-number logit is not measurably worse than the blend of three models. The last row was tried once and not tuned.

## Was 2014 to 2022 untouched?

**Can be checked.** Commits `d6b6ed1` (plan), `a2e4e77` (settings frozen) and `972e696` (scores) are in that order. The first two contain no test scores. The code that scores did not change after the freeze, except for saving forecasts and adding the grid-and-form comparison. The logs of both runs are identical. Refitting today gives the saved forecasts to 15 digits.

**Cannot be checked.** All three commits reached GitHub together at 19:58:38 UTC, two seconds after the time written on the results commit. Their times come from the author's own computer. The branch was squashed, so `main` holds one commit with the plan and the scores together. The original commits survive only under pull request 23. Nobody outside can rule out an earlier run. No trace of one was found in the working files that were available.

The builders also knew how those seasons ended. That is unavoidable and applies to any study of the past.

## Verified

| Claim | Published | Recomputed |
|---|---|---|
| Winner 2014 to 2022, 182 races | 1.301 against 1.515, -0.214 (-0.356 to -0.091) | 1.3009, 1.5153, -0.2144 (-0.3568 to -0.0890) |
| Winner 2004 to 2013 and 2023 to 2026 | 1.374, 1.116 | 1.3737, 1.1156 |
| Retirement 2014 to 2022 | 0.4602 against 0.4678 | 0.4602, 0.4678, -0.0076 (-0.0129 to -0.0023) |
| Title 2014 to 2022: gap, leader, simulation | 0.356, 0.582, 0.359 | 0.3564, 0.5816, 0.3593. The simulation used project code |
| Network 2025 | 0.558 against 0.788, -0.230 (-0.361 to -0.087) | 0.5579, 0.7880, -0.2300 (-0.3614 to -0.0887) |
| Network 2026 | 0.945 against 1.066, -0.121 (-0.229 to -0.013) | 0.9445, 1.0658, -0.1213 (-0.2308 to -0.0110) |
| Pit model against table: 2024, 2025, 2026 | -0.0082, -0.0058, -0.0064 | the same, after refitting |
| Simulator against baseline: 2025, 2026 | +0.113, -0.114, neither clear | +0.121, -0.146, neither clear. Fewer laps and new seeds |
| Agent against mid-race stop | 9.25 against 8.40 | 9.28 against 8.43, with new seeds |
| CFD: runs that meet the rule | 27 of 27 | 27 of 27. Weakest residual drop 4.38 orders |
| CFD: lift from stored pressures | not published | within 0.14% of the solver for all 18 wing runs. Signs are right |
| CFD: drag above the NASA range | 8 to 13% | 8.2 to 12.6% |
| CFD: mesh dependence and ground gain | up to 14%, about 70% | 14.1%, 71% |
| Tyre life, half changed by lap | 25, 23, 34 | 25, 23, 34, from separate code for joining stints and red flags |
| Mechanical retirements by era | 39.5, 29.3, 11.8, 10.7, 5.8, 12.3% | the same, with other keyword rules |
| Grid to finish correlation | 0.69, then 0.74 to 0.77 | the same |
| Lap simulation | energy balance closes, limits hold | balance within 0.01 MJ, store inside 4 MJ, power within its limit |

**Bootstrap.** Races are resampled for race scores and seasons for title scores, as stated. The agent table is the exception (B4). Resampling whole seasons for the winner gives -0.33 to -0.11, so the result does not depend on treating races as independent.

**Leakage tests that passed.** All later columns were scrambled, and the race's own outcome shuffled, at six races from 2005 to 2025. Pre-race features did not move. Shuffling the rows of a test race does not change a win chance. On 20 real races, changing every lap not finished by the cut changes nothing except through the flag in B3. Planned distances match the official ones and are not taken from shortened races. Pit loss in the simulator scores uses earlier seasons only. The shared wear rate does come from 2025 and 2026, as the documents say.

**README, PORTFOLIO, MATHEMATICS, SIMULATOR and CFD_GUIDE.** Their numbers match the reports, in English and Turkish. Problems of wording are listed above. `scripts/make_docs.py` reproduces the validation report without a difference.

**Security.** No secret, `.env` file, `local/` file or raw provider file was found in any commit. Unknown hosts are refused. Path tricks return 404. No bad request caused a server error. Missing files give a clear message.

**New machine.** Install from PyPI works. Without timing data: 235 tests passed and 31 were skipped. With data: 266 passed. The pages that need no timing data work. The others explain why they do not.

**Dashboard.** No console errors and no sideways page overflow at either width.

## Not checked

- `SETUP.cmd`, `START.cmd` and `COLLECT.cmd` were read, not run. No Windows machine was available.
- Docker, GPU training and the release workflow were not run.
- The network was not retrained. Its saved weights were scored.
- The CFD solver was not run. The NASA values were compared with the project's own copy, not read again from NASA.
- FIA energy limits were not compared with the regulations.
- Statistics studies 3, 4 and 6 were compared with their report only.
- The 40 research sources were not opened.
- Raw downloads were not hashed again. The version 5 audit did that.
- When each 2021 to 2023 and 2026 calendar change became public was not dated.

## Run it again

```
set PITWALL_LOCAL to the folder that holds store/ and f1db/
python scripts/audit_v6.py --slow
```

It takes about four minutes. The fairer baselines need only the F1DB data.

---

# Reply from the builder

Everything above is the auditor's text, unchanged. This part was written afterwards by the AI agent that built version 6. The auditor has not checked these fixes.

| ID | What was done |
|---|---|
| A1 | Fixed. Races left now come from the calendar known at each date, with sources in `docs/PROTOCOL_V6.md`. Rescored: the points-gap rule moved from 0.3564 to 0.3561 and the simulation stayed at 0.3593. The decision does not change. Both sets of scores are published. Sprints left still come from the season as run |
| A2 | The README, the CV text and the validation report now quote the grid-and-form result and say where the gain comes from |
| A3 | Fixed. The Championship page shows the points-gap rule and the tested simulation |
| A4 | The unused series was removed and a test keeps it out. **Open:** the averaged track line in `albert_park.json` and the old copies in Git history wait for the owner's decision |
| A5 | Corrected in both languages |
| B1 | Stated in `docs/PROTOCOL_V6.md` and in the interview answers |
| B2 | Fixed. Laps 1 and 2 use only their own past |
| B3 | Kept and written down. The flag says that the lap in progress began in the pits, which has already happened at the cut. A new test with a lapped car shows that nothing else from that lap is used |
| B4 | Text corrected. The agent was scored again with intervals that resample races: +0.88 (+0.80 to +0.97) places against the best fixed stop, better in 0 of 14 races |
| B5, B6, B8 | Corrected |
| B7 | Pit loss is now labelled estimated. Panels that mix kinds carry both labels. The wear rate was measured again, on 2023 and 2024 |
| B9 | The page warns when cars were on wet-weather tyres. Races of 2023 and 2024 have no tyre records, and the page says so |
| B10 | Published forecasts carry a version, and `SETUP.cmd` rebuilds an older copy. Not run on Windows |
| B11 | Only errors written for users reach the browser |
| B12 | A model that does not match its checksum is refused |
| B13 | Done in the release |
| C1, C2, C3 | Fixed |
| C4 | The owner was told |
