# Decisions in version 7

| Date | Decision | Why | Not chosen |
|---|---|---|---|
| 2026-12-24 | Work only in the local copy. No push, no pull request, no upload | The handoff rules ask for the owner's explicit approval first. The push address of the local repository is switched off | Continue with pull requests as in version 6 |
| 2026-12-24 | One module, `pitwall/state.py`, owns distances and race states | Version 6 used one word for four different numbers. That caused most of the lap 77 errors | Correct each page on its own |
| 2026-12-24 | The result has its own endpoint, requested at the flag | A replay must not know its end, not even in a hidden answer | Hide the result in the page only |
| 2026-12-24 | The frozen forecast model still reads the planned distance of the circuit | Changing its input would change the published model without a clean test | Feed it the shortened distance |
| 2026-12-24 | The reference change set 6.0.1 was read and not copied | Its page code ends lap 78 correctly, but it still shows the result count as distance and was built by hand | Overlay it |
| 2026-12-24 | At most four agents at once, each in its own worktree | Two processor cores and 7 GB of memory | One agent per role, 25 in total |
| 2026-12-24 | Three known faults in the source data are written down and not repaired silently: lap 1 of Monaco 2024 is stamped 2,449 s late, tyre age is one lap too high after a stop in six races of 2025 and 2026, and lap 1 of Miami 2025 is wrong by up to 21.6 s | The frozen forecast model was trained and scored with these values. A repair changes published numbers and belongs to the next training | Repair the tables now |
| 2026-12-26 | Pages count tyres, pace and pit visits by the laps of the car itself, from one place, `routes_replay.known` | The independent audit found the next tyre set of a car behind the leader on show one lap early. This also corrects the tyre age in six races on the pages. Tables and models are unchanged | Repair each page on its own |
| 2026-12-29 | Trained trees are converted to number arrays and LightGBM leaves the app | Its advisory has no fixed version. A checksum shows that a file is unchanged, not that the parser is safe | Only pin the checksums, as in the owner's Codex copy |
| 2026-12-29 | The late-race correction is on by default | Its rule, data and pass mark were written before any score, and it passed on 2024. It was not chosen by its 2025 or 2026 score | Wait for 2027 |
| 2026-12-29 | Turkish messages stay | The Codex copy removed them. The owner's working language is Turkish | Take the change |
| 2026-12-30 | Version 7.1 goes to GitHub as a pull request, merged by the owner | The owner asked for the upload on 29 December | Push to main |
| 2026-12-31 | The code gets the MIT licence | The owner chose it. Data and derived models keep the terms of their sources | Apache 2.0, no licence |
| 2026-12-31 | Retirement is drawn together with the result in the forecast before a race | The page showed 99% for points and 9% for retiring on one car. Coherence decided, not a score. The loss did not get worse on 2014 to 2022 | Keep the better looking number |
| 2026-12-31 | Only the FIA news feed is on by default | The terms of the other feeds are unclear or forbid storing. The owner can switch them on by name | Read all known feeds |
| 2026-12-31 | A newer F1DB release is taken by the checksum that GitHub states, after checks of the totals | A fixed release would stop at the end of 2026 | Fix a new checksum by hand after every race |
