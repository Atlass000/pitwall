# Data licences

| Source | Used for | Terms, as read in December 2026 |
|---|---|---|
| [Jolpica F1](https://github.com/jolpica/jolpica-f1/blob/main/TERMS.md) | Results, standings, lap times for one race | Data under CC BY-NC-SA 4.0. Non-commercial use is free, commercial use needs their permission |
| [OpenF1](https://openf1.org/docs) | Laps, tyres, pits, weather, race control, gaps, telemetry | Its repository and site footer state CC BY-NC-SA 4.0, and its FAQ allows non-commercial use only. No page we read says whether that licence covers the timing data itself |
| [F1DB](https://github.com/f1db/f1db) v2026.23.0 | Results, grids, qualifying and practice best times, standings since 1950 | CC BY 4.0. Sharing and commercial use are allowed with credit |
| [f1-circuits](https://github.com/bacinger/f1-circuits) commit `fda4a2f74728fa033c81ba8d3b628966a4a095d2` | Circuit outlines on the Circuit in 3D page, `pitwall/circuits.json` | MIT, Copyright (c) 2019-2025 Tomislav Bacinger. Full notice in [licenses/f1-circuits.txt](licenses/f1-circuits.txt) |
| [Open-Meteo](https://open-meteo.com/en/licence) | Weather forecast for the next race | CC BY 4.0. Show "Weather data by Open-Meteo.com" with a link next to the numbers. The free service is for non-commercial use, at most 10,000 calls a day |
| [FIA news](https://www.fia.com/sites/default/files/basicpage/file/Terms%20and%20Conditions%20FIA%20Website.pdf) | Titles and links about the next race | Personal, non-commercial use, unchanged and with the source named. No article text is stored |

What this means for the project:
- `local/` is excluded from Git. Do not publish raw provider data, or the converted track of a single car, until OpenF1 confirms that its licence covers the timing data.
- `local/next` holds provider answers and headlines. It is private like the rest of `local/`.
- Credit every source wherever charts or numbers are shown, and keep the project non-commercial.
- `reports/prerace_v6.parquet` and `reports/forecast_v6.json` come from F1DB only and may be shared with credit.
- `pitwall/engineering/tracks/albert_park.json` is an averaged line computed from OpenF1 positions. Treat it as non-commercial, with credit to OpenF1.
- Other trained weights and reports derive from OpenF1 and Jolpica data. Treat them as non-commercial too.
- F1, Formula 1 and team names belong to their owners. No logos, broadcast footage or team artwork are used.
- The Archivo typeface is under the SIL Open Font License.
- **The project code is under the [MIT licence](../LICENSE).** It covers the code and the texts written for this project. It does not cover the race data, or the trained weights, tracks and reports derived from it: for those the terms above still hold.
