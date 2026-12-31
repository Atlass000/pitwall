# Audit of version 7.2

Done on 31 December 2026 by an auditor who wrote none of the code. Branch `v72/audit`, code of commit 04f599f. No product code was changed. The private store was only read. Retirement inside the draws was left out, because it is being changed elsewhere.

**Short answer.** The scores are right and no leak was found. A recording is never called live. The weak part is the news: some headlines remove a driver who is racing, and most reports of a withdrawn penalty are not understood.

## Findings

### High

**H1. A headline about somebody or something else takes a driver out of the race.** `pitwall/news.py`, `absence`, lines 362 to 373, and `subject`, lines 332 to 338. The rule looks for a family name, then "miss" or "ruled out of", then the race. It does not check that the name is the subject, or what follows the name of the race. Each of these gave a usable `not_racing`:

| Invented headline | Taken out |
|---|---|
| Bearman's race engineer to miss Bahrain Grand Prix | Bearman |
| Lawson's father to miss Bahrain Grand Prix | Lawson |
| Verstappen's race engineer Lambiase ruled out of Bahrain Grand Prix | Verstappen |
| Max Verstappen fan ruled out of Bahrain Grand Prix after stadium ban | Verstappen |
| Russell Crowe ruled out of Bahrain Grand Prix | Russell |
| Norris to miss Bahrain Grand Prix parade | Norris |
| Lance Stroll to skip Bahrain drivers' press conference | Stroll |

`nextrace.news` then removes the driver, and `python -m pitwall.weekend` locks that forecast by itself. To repeat it: `news.judge([news.item(feed, title, link, when, read)], race, entries, known)` with a time on the Saturday before the race.

> **Fixed** on `v72/weekend`, commit `ebd66e1`. The whole sentence has to fit one of a few forms, with the driver as subject and this race as object. In addition one report alone takes nobody out: a second source, an official one or the OpenF1 driver list has to confirm it. All seven headlines are tests.

**H2. A withdrawn penalty mostly stays.** `pitwall/news.py`, `CLEAR`, line 265, and `clears`, line 323. First came "Norris handed five-place grid penalty for Bahrain Grand Prix", then a later title. "Rescinded" removed the penalty. These nine did not, and the penalty stayed usable:
- Norris penalty overturned on appeal
- Norris penalty reversed
- Stewards withdraw Norris grid penalty
- Norris grid penalty withdrawn after new evidence
- Norris grid penalty removed by stewards
- Norris grid penalty dropped
- FIA deletes Norris penalty
- Norris reinstated to pole after review
- McLaren wins right of review: Norris keeps front row

"Overturned" is in the list of words, but "appeal" is found first and counts as doubt, so the title clears nothing. The same happens to a driver who is fit again: "Stroll fit to race in Bahrain after all" did not cancel "Stroll to miss Bahrain Grand Prix". The error lasts until the official grid is read, and for an absent driver until the entry list of qualifying is read.

With the default setting only the FIA news feed is read, so H1 and H2 will be rare. They matter as soon as the owner adds a feed.

> **Fixed** on `v72/weekend`, commit `ebd66e1`. The word appeal no longer counts as doubt. Words that take something back are looked for in each part of the sentence alone, and also without the word penalty ("reinstated", "keeps front row"). A lost or planned appeal removes nothing. All nine headlines and four about a driver who is fit again are tests. A report still does not remove an official fact.

### Medium

**M1. Other invented facts.** Same file, `penalty` (line 341) and `stand_in` (line 376). Usable, but wrong for this race:
- "Colapinto five-place grid penalty suspended for 12 months" and "Norris handed suspended five-place grid penalty in Bahrain"
- "Hadjar given five-place grid penalty for next race"
- "Perez given five-place grid penalty in Bahrain GP simulator race"
- "Doohan replaces Gasly in Alpine simulator role ahead of Bahrain"
- "Verstappen will replace Norris at top of Bahrain drivers' market"

> **Fixed** on `v72/weekend`, commit `ebd66e1`. None of the six fits a form, and suspended, next race, simulator and market are warning words. All six are tests.

**M2. One bad value stops the whole reading.** `pitwall/weekend.py` lines 191, 198, 235 to 238 and 405, and `pitwall/news.py` line 124. The checks of an answer do not look at dates or at the type of numbers. The program then ends with a Python error. No state is written, the other sources are lost and no lock is made. The contract says that a failed source changes nothing. The old state does stay whole. Repeated with the invented provider of `tests/test_weekend.py`:

| Changed value | Error |
|---|---|
| Jolpica date or time "TBC" | ValueError |
| Jolpica round "x" | ValueError |
| OpenF1 `date_start` "soon" | ValueError |
| Open-Meteo rain chance "high" | TypeError |
| One feed item dated `0001-01-01T00:00:00+14:00` | OverflowError |

> **Fixed** on `v72/weekend`, commit `ebd66e1`. Each row of an answer is checked alone. A bad row is left out and noted, an answer without a good row counts as a failure of its source, and earlier data stay. Every part of the reading is guarded. All five cases of the table and more are tests. A driver list with a lost row no longer changes the entry list.

**M3. A small feed can hold the program for minutes.** `pitwall/news.py`, `plain`, lines 96 to 102. The time grows with the square of the number of `<` signs, and the title is cleaned before its length is checked. A title of `&lt;` repeated 10,000, 20,000 and 40,000 times took 0.04, 0.18 and 0.86 seconds. The last feed has 160 kB, and 2 MB are allowed. Two million signs given directly to `plain` did not finish in about 100 seconds.

> **Fixed** on `v72/weekend`, commit `ebd66e1`. A title is cut to 2,000 signs before it is cleaned, and the patterns for markup are linear. Two million signs take under 0.01 seconds, and a feed of 1.9 MB took 0.1 seconds.

**M4. An older F1DB release can replace a newer one.** `pitwall/history.py`, `newest`, lines 81 to 84. Only the list of races is compared, not the results. F1DB lists races before they are run, and missing results of the newest season pass the check of the totals. A release made without the results of the last ten races of 2026 was accepted: 27,577 result rows replaced 27,797. The text of the function says that the new tables must "hold at least the same races". Races without results pass that.
**Fixed.** A release is refused when its number is older, or when a stored race loses its results, qualifying or sprint. Tested with invented releases.

**M5. Fixed in the API, see the end of this item. After a race the page contradicts itself and forgets the grid.** `pitwall/nextrace.py` line 759, `pitwall/routes_next.py` line 52, `web/src/next.tsx` lines 37 and 41.
- If the weekend is read again after the start, the grid no longer counts. The forecast falls back from `on_the_grid` to `after_qualifying`. Penalties are gone too, because they are marked as "the official grid already contains it".
- The forecast is calculated anew and gets the start as its time. So the page says "This forecast was made after the start, so it proves nothing". Lower down it says "The forecast is the one from before the start". Both were seen at 390 and 1440 pixels.
- The locked forecast, the real one from before the start, is not used for the table.
- *Fixed:* after the start the API gives the last valid lock with `from_lock: true`, else a calculation that says so. The grid and the penalties stay. The texts of the page are repaired separately.

**M5, page part: fixed.** Once a race has started, the page says either that the forecast was locked before the start, with its checksum, or that it was worked out later and proves nothing. Never both.

**M6. The known weakness at the start of a season is told too softly.** `docs/PROTOCOL_V72.md` line 135 says that the model was worse than the simple table in rounds 1 to 3 of 2023 to 2026, "so the forecast says this in `missing`". It does not. `doubts`, `pitwall/nextrace.py` line 727, reads 2014 to 2022 only and writes "was not shown to be better". The report has +0.319 (+0.082 to +0.570) after qualifying and +0.267 (+0.009 to +0.559) on the grid, both worse. The page does not show 2023 to 2026 at all: the API sends it as `later`, and `track` in `web/src/nextrace.ts` line 149 leaves it out. The next race is a round 1. *Fixed in the forecast:* `missing` names the stages that were worse, with the numbers of the report. What the page shows of `later` is repaired separately.

**M6, page part: fixed.** The track record shows both periods. What speaks against the model stands next to the forecast table.

### Low

- **L1. Impossible values pass.** `weekend.py` lines 181 and 198. A rain chance of 300%, an air temperature of 900 degrees and place -1 were stored. When OpenF1 sends each row twice, practice has 44 rows for 22 cars.
  - **Fixed** on `v72/weekend`, commit `ebd66e1`. Impossible weather values, places and lap counts are left out and noted. Equal rows count once. A table that names a driver or a place twice with different values is refused.
- **L2. Lock against a wrong start.** `nextrace.lock`, line 936, trusts the start in `state.json`. With the start moved a day, a lock after the planned start was accepted. `score` compares with the official start, so such a lock is not scored. Nothing says so at the time. *Fixed:* such a lock is refused with the reason.
- **L3. Text of the locks.** The page says "a later change would show". The protocol rightly adds that a rewritten file or cut last lines do not show. The page should say it too. **Fixed.** The page says it under the locks.
- **L4. Damaged state.** `nextrace.finished`, line 594, ends with AttributeError when `results` is a list. Other wrong shapes that were tried were handled. *Fixed.*
- **L5. Finishing order as a tie-break.** `nextrace.py` line 150. Cars without a qualifying place are ranked in finishing order. Ordered by name instead, 7 of 13,289 rows changed. The effect on the scores is below what was measured here. *Fixed and measured:* 0.00004 in log loss at most, see `docs/PROTOCOL_V72.md`.
- **L6. Monaco.** Sources disagree on sprint qualifying. The Formula 1 page fits 16:30 local time, which the file has. Motorsport.com gives 17:00. The file does not say so.
  - **Fixed** on `v72/weekend`, commit `ebd66e1`. The season file has a note on Monaco and, for the same reason, on Qatar. It is shown in the notes of the weekend.
- **L7. Live at 1440 pixels.** The column "Top ten" is outside the table and needs scrolling. On a phone "Podium" is hidden too. **Fixed.** All columns fit at 1440 pixels. Win, podium and top ten now stand right after the driver, and a phone shows them without scrolling. `tests/browser_live.py` checks both.

## Fresh headlines

64 invented headlines were written before `news.py` was opened, for Bahrain 2027. 21 hold a usable fact.

| Right | Wrong | Missed | Precision | Recall |
|---|---|---|---|---|
| 17 | 5 | 4 | 0.77 | 0.81 |

They were written to be difficult, so real titles may give a better precision. One label, the "drivers' market", is a play on words. `docs/NEWS.md` reports a precision of 1.00 with 6 and 11 facts. That is too few to rely on. The missed facts were safe misses, for example "demoted five grid places" and a title in which one driver escapes and another is punished.

The headlines under H2 and some under H1 and M1 were written later, after reading the rules. They are not in the table.

## Checked and right

**Forecast before the race**
- The race model on the grid was written again without any project code: inputs, fit and score. For 109 races of 2014, 2018, 2021, 2024 and 2026 the log loss per race agrees with the report to 0.00015.
- The six main baselines for both periods agree to four decimals.
- Sprint and race results change no stage. Results of a session count only after it. Late, undated and unreadable facts are ignored.
- Win, podium and points add up to 1, 3 and 10, and are in the right order for each driver.
- A lock at the start and one second later is refused. A changed line is found.

**Weekend and news**
- Document types, entities, UTF-16, scripts in titles, `javascript:` links, foreign hosts and links with passwords are refused or cleaned. A title with HTML shows as text on the page.
- Two drivers, questions, doubt, other series, other races, practice and most denials were rejected. Contradicting reports cancel each other.
- `state.json` is swapped in one step. After each crash of M2 the old one was whole.
- Season file: all 22 drivers, teams and numbers, all 24 race dates and start times, the ten sprints, and the session times of rounds 1 to 8 agree with the sources, except L6.
- `newest` refuses a wrong checksum, another host, a missing race, a broken file and a lost result of an older season.

**Live**
- Australia is a stated exception, so other races were taken. 2025 rounds 3 and 17 and 2026 round 9 equal the stored forecasts in every lap. With faults switched on, 2025 round 24 differs in 2 of 57 laps, by 0.012 at most, and 2026 round 14 in 1 of 56 laps, by 0.005. The server counts these late messages.
- A foreign origin, another port, a null origin and a foreign host get 403, also on the WebSocket. Another computer cannot start a race. The page number 33 gets 503.
- Invented secrets in `openf1.json` were in no answer and in no log line.
- After `kill -9` the old forecasts came back unchanged.
- Memory stayed between 306 and 325 MB over 12 starts.
- Every view of a recording says "Recording, not live".

**Pages.** No console error, no sideways scrolling of the page and no control without a name at 390 and 1440 pixels.

## Not checked

- No real provider was asked. OpenF1 live access was not tried, not even against the imitation.
- The scores of the first three stages were not calculated again, only their baselines before the weekend and after qualifying. Podium, points and retirement scores were not calculated again.
- No screen reader, no measurement of contrast, only Chromium.
- Access through a reverse proxy on the same computer. Without a forwarded address everybody would look local there.
- A whole race at real speed. The full test suite was not run.

`tests/test_audit_v72.py` holds 32 tests of what is right today. The findings had no tests, because those would fail. Those of the findings marked as fixed are in `tests/test_weekend.py`. One test here was changed with H1: an absence needs two reports now.

# Second round

Done on 31 December 2026 on the joined version, commit 042a514. Every point was repeated by running it, not by reading. No product code was changed.

**Short answer.** No headline took a driver out or moved him wrongly any more. One thing went wrong in the joining: **the repair of the page is not in version 7.2.**

## What is open, worst first

**S1, high. The repaired page was never merged.** Commit 47392c7 on `v72/page` is not part of 042a514. `git merge-base --is-ancestor 47392c7 HEAD` says no, and nothing in `web/src` differs from the first round. The built page in `web/dist` therefore has the old text too. Still open because of that:
- M6: the page shows the scores of 2014 to 2022 only.
- M5: the page does not say that it shows a lock, and says nothing at the top while a race is running without a lock.
- L3: the page still says "a later change would show" without the limits.

Commit 47392c7 was built apart from the project and tried against the same server. It repairs all three.

**S2, low. Two follow-up titles are read wrongly.** They came after "Norris handed five-place grid penalty for Bahrain Grand Prix".
- "Norris has grid penalty wiped after McLaren protest" leaves the penalty counted.
- "Norris penalty not reversed, FIA confirms" drops it, although it stands.

**S1 and S2 fixed.** The page part is merged and `web/dist` is built from it. Both titles are read rightly and are tests now.

**S3, low. The rules now find little.** See the recall below. An absence needs a second source, and the default setting has only one, the FIA. An official title is enough alone.

**S4, low. One number in the plan is rounded differently.** `docs/PROTOCOL_V72.md` gives the top-ten Brier change on the grid for 2023 to 2026 as -0.0043. The report rounds to -0.0044. The repair of the ties moved it by a hair. **Fixed.**

**S5, repaired here. A test of this audit failed** on the joined version. `newest` now looks at the name of the release before the checksum, and the test used the name "v1". The test now uses a newer name.

## Headlines

The 40 new headlines were written before the new `news.py` was opened. 17 hold a fact. About half are hard. "Two reports" means that a second source has the same title.

| Headlines | Right | Wrong | Missed | Precision | Recall |
|---|---|---|---|---|---|
| First 64, one report | 8 | 0 | 13 | 1.00 | 0.38 |
| First 64, two reports or official | 14 | 0 | 7 | 1.00 | 0.67 |
| New 40, one report | 8 | 0 | 9 | 1.00 | 0.47 |
| New 40, two reports or official | 12 | 0 | 5 | 1.00 | 0.71 |

The first 64 were known when the rules were changed, so only the new 40 are a fresh test. With 8 and 12 found facts the precision is not certain. The new titles hold relatives, a physio, a gala dinner, a poster, a horse and a virtual race. None took a driver out, not even as an official title or from two sources.

Examples of missed facts: "Illness forces Lindblad out of Bahrain Grand Prix", "Leclerc's Ferrari to start Bahrain Grand Prix from pit lane after rebuild", "Stewards uphold Russell's five-place grid penalty for Bahrain".

## Each high and medium finding again

| Finding | Result |
|---|---|
| H1 | Repaired. All seven titles give nothing, also from two sources and as official |
| H2 | Repaired for all ten titles and for a driver who is fit again. Of 12 new follow-ups 10 were right, see S2 |
| M1 | Repaired. All six titles give nothing |
| M2 | Repaired. All five bad values were tried again. The run ends, the other sources stay and `state.json` is written. A Jolpica time "TBC" and an OpenF1 row dated "soon" are skipped, and the source still counts as read |
| M3 | Repaired. A feed of 1.9 MB takes 0.02 seconds |
| M4 | Repaired. An older name is refused. With a newer name the same file is refused too, because 10 races lack results |
| M5 | Repaired in the API, open on the page, see S1 |
| M6 | Repaired in the forecast, which names the stages and numbers. Open in the table of the page, see S1 |

L1 is repaired: rain of 300%, 900 degrees, place -1 and double rows no longer pass. L2, L4, L6 and L7 were not repeated.

## A race that has started

Tried with invented weekends on the real server, at 390 and 1440 pixels: running and over, with a lock, without one, and with a damaged chain.

| Case | API | Page in 7.2 | Page of 47392c7 |
|---|---|---|---|
| Lock exists | the lock, unchanged, although the weekend was read again later | consistent | consistent, names the checksum |
| No lock | calculated now, says that it proves nothing | consistent when over. When running, only the note at the bottom says it | consistent, says it at the top |
| Damaged chain | does not use the lock, and says so | consistent | consistent |

The contradiction of the first round is gone. There were no console errors and no sideways scrolling.

## Ties and amendment

The report agrees with `docs/PROTOCOL_V72.md` in everything compared, except S4: the development choice of `finishers`, new and `first` scores with intervals at all stages, the comparisons with the baseline and the V6 blend, the highest bins, rounds 1 to 3, and the four numbers of the tie repair. The scores of 2014 to 2022 did not change through that repair. The seven changed rows are the seven that the first round found.

The amended model itself was not written again from nothing. Only its stored numbers were compared.
