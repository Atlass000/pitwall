# Data sources

Terms checked on 2026-12-23. Pages were read through a fetch tool that can return a stored copy; the copy date is given for each licence statement. This is a reading of public pages, not legal advice.

| Source | Coverage | Licence and terms | Used in PITWALL |
|---|---|---|---|
| [OpenF1](https://openf1.org) | 2023 onward, 18 endpoints: laps, stints, pit, intervals, position, weather, race control, car data, location and more | CC BY-NC-SA 4.0 on the site and repository. Whether it covers the timing data is not stated. Non-commercial use only | **Yes.** Laps, tyres, pits, weather, gaps, race control, five minutes of telemetry |
| [Jolpica F1](https://github.com/jolpica/jolpica-f1/blob/main/TERMS.md) | Results, grids, standings, lap times. Season range not given on the pages read | Data under CC BY-NC-SA 4.0. Commercial use needs contact | **Yes.** Results, grids, calendar, part of one race's laps |
| [F1DB](https://github.com/f1db/f1db) | 1950 to present: entrants, sessions, grids, results, sprints, pit stops, standings. No lap timing or telemetry listed | CC BY 4.0 | No. Candidate for sprint results and cross-checks |
| [FastF1](https://github.com/theOehrly/Fast-F1) | Laps, telemetry, position, tyres, weather, schedule. Season range not given on the pages read | Code MIT. Data terms not stated | Not in V5. Older V4 scripts can call it |
| [Open-Meteo](https://open-meteo.com/en/docs) | Weather forecast by the hour, up to 16 days ahead, no key | Data under CC BY 4.0. The free service is for non-commercial use | Yes, for the hours of the next race. Since V7.2 |
| [FIA news feed](https://www.fia.com/rss/news) | Titles and links of FIA news | FIA copyright. Personal, non-commercial use that names the source | Yes, titles only. Since V7.2, see [NEWS.md](NEWS.md) |
| [Formula 1 calendar](https://www.formula1.com/en/racing/2027), team and news pages | Dates, session times, entry list of 2027 | Copyright of their owners | Facts typed into `pitwall/season_2027.json`, each with its source. No text is copied |
| [FIA regulations](https://www.fia.com/regulation/category/110) | 2026 sections A to F, every issue | FIA copyright notice; its terms were not opened | Yes, for limits quoted in [ENERGY_SYSTEMS.md](ENERGY_SYSTEMS.md) |

## OpenF1 licence: what could be confirmed

| Page | Copy date | Finding |
|---|---|---|
| [LICENSE file](https://raw.githubusercontent.com/br-g/openf1/main/LICENSE) | 2026-10-18 | Standard text of CC BY-NC-SA 4.0. No project-specific wording about data |
| [openf1.org](https://openf1.org) footer | 2026-12-22 | Names CC BY-NC-SA 4.0. Does not say whether that means site, code or data |
| openf1.org FAQ | 2026-12-22 | Educational, personal, research and non-commercial fan use is fine. Other uses need contact. Credit is welcome, not required |
| openf1.org disclaimer | 2026-12-22 | Claims no ownership of F1 data. Data are for non-commercial analysis only |
| [API documentation](https://openf1.org/docs) | 2026-12-23 | Names no licence |
| [README](https://raw.githubusercontent.com/br-g/openf1/main/README.md) | 2026-11-15 | Names no licence |
| [Discussions](https://github.com/br-g/openf1/discussions) | 2026-11-26 | None of the 26 titles on the first page concerns licensing. Later pages and a keyword search could not be read |

**Conclusion.** Non-commercial use is clearly allowed. The likely reading is that CC BY-NC-SA 4.0 is meant to cover the service as a whole, but no page says so for the data. The FAQ makes credit optional while the licence requires it, so the pages do not fully agree. OpenF1 also cannot license rights that belong to Formula 1.

**Working rule**
- Follow the stricter reading: credit OpenF1, stay non-commercial, share derived data under the same licence.
- Do not publish raw or converted OpenF1 data until the project confirms the scope. Question to ask: "Does CC BY-NC-SA 4.0 cover data returned by the API, and may a public repository include derived tables?"

Limits on the free tier: 3 requests per second and 30 per minute. Live data need the paid tier. Our collector waits 2 seconds between OpenF1 requests.

## Jolpica

- Terms last updated 27 August 2025 (copy of 2026-11-26).
- Uptime and correctness are not promised. Heavy use can lead to a block. Limits are in a separate guide that was not read.
- The page does not discuss caching, redistribution or the code licence. The data licence itself requires credit and share-alike.

## F1DB

- CC BY 4.0 (copy of 2026-12-08) allows commercial use with credit, a licence link and a note of changes.
- Suggested credit: "Contains data from F1DB (github.com/f1db/f1db), CC BY 4.0." The project page gives no wording of its own.
- The upstream sources of its data were not checked.

## FastF1

- MIT covers the Python code only (copy of 2026-10-31). It gives no rights in downloaded data.
- The pages read name Jolpica for results. They do not name the source or terms of timing and telemetry.

## The next race, since V7.2

`NEXT_RACE.cmd` or `python -m pitwall.weekend` asks these addresses. Pages read on 2026-12-31 through a fetch tool that can return a stored copy.

| Asked | For | Read and found |
|---|---|---|
| OpenF1 `sessions`, `drivers`, `session_result`, `starting_grid`, `laps` | times, names, results, grid | [Documentation](https://openf1.org/docs) and [front page](https://openf1.org/). Free from 30 minutes after a session on. The program waits 45 minutes, and asks nothing while a session of the weekend is running. The page does not say whether `starting_grid` belongs to the race or to qualifying, so both are asked |
| Jolpica `races`, `qualifying`, `results` | calendar, results | [Limits](https://github.com/jolpica/jolpica-f1/blob/main/docs/rate_limits.md), copy of 2026-11-28: 4 requests a second and 500 an hour without a login. The program stays at one every 1.5 seconds and 400 an hour |
| Open-Meteo `v1/forecast` | rain, temperature and wind in the hours of the race | [Terms](https://open-meteo.com/en/terms): 600 calls a minute, 5,000 an hour, 10,000 a day, non-commercial. [Licence](https://open-meteo.com/en/licence): CC BY 4.0 with a link next to the data. One run asks once |
| News feeds | dated facts | [NEWS.md](NEWS.md) |

- Answers are kept in `local/next/raw`, in the form of `local/raw`. They stay apart because the race database is built from every answer in `local/raw`.
- `rain_chance` is between 0 and 1 and is the highest hourly chance in the first two hours of the race. `rain_mm` is the sum of these two hours.
- **None of these requests has been made to a real provider yet.** The place where this was written cannot reach them. Everything was tested with an invented provider. The form of `session_result` and `starting_grid` was taken from the documentation only.

## Combining sources

Tables that mix Jolpica with anything else inherit its non-commercial and share-alike conditions. Keep any F1DB table separate if its freer licence matters. Model weights and reports are treated as non-commercial too, as a precaution.

F1, Formula 1 and related marks belong to Formula One Licensing B.V. PITWALL is not affiliated with Formula 1, the FIA or any team.
