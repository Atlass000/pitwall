# Source register and data acquisition

**Evidence boundary • 22 December 2026**  
This is a technical synthesis from prior knowledge, locally executed experiments and a reading list. DNS failed for OpenF1, Jolpica, Kaggle, GitHub and PyPI. The original research pass had no browser attached. A later offline Edge test checked the dashboard. No new external pages, datasets, subscription terms, papers or current FIA revisions were retrieved or independently verified in this build. The links below are starting points. Check current endpoints, schema, access terms and rule editions before treating them as authoritative. All recent-season coverage statements are expectations to test. Never put passwords, API tokens or browser cookies in the project.

## Which source answers which question?

| Question | Primary source and grain | Cross-check | Limit |
|---|---|---|---|
| Who started, won and scored? | Jolpica results by round and classified entrant | FIA event documents, historical F1 results | Post-race corrections can arrive days later |
| When did a car cross? | OpenF1 laps, positions, intervals, FastF1 laps | Jolpica lap times | Lap start, crossing and publication are different instants |
| Was a stop quick? | OpenF1 pit records with a documented stationary field | Official pit-stop archive, video reviewed lawfully | Lane duration, service duration and effective loss differ |
| What compound and age? | OpenF1 stints and FastF1 Compound, TyreLife, FreshTyre | Session timing and tyre supplier weekend notes | Used sets, red-flag changes and reuse break simple resets |
| Did someone pass? | Provider overtake events if covered, position time series | Review timing, pit, restart and incident context | A swap may be a timing artefact |
| What was the weather? | OpenF1 weather or FastF1 weather samples | External observations only as secondary context | Rain flag does not measure standing water across the lap |
| How does braking differ? | FastF1 car data or OpenF1 car_data, one sample per timestamp | Distance alignment, repeated clean laps | Public timing has low sample rate and limited channels |
| What are future conditions? | Dated calendar, published entries, forecasts as issued | Later calendar revisions separately | No future observations can be used at prediction time |
| What did strategy change? | Simulated counterfactual paired paths | Historical out-of-sample consistency | Observed strategies reflect hidden information |
| How much downforce or charge? | Isolated engineering models plus permitted measured inputs | Solver validation and conservation tests | Team maps, SoC and true tyre state are generally unobserved |

### Core project links

1. [OpenF1 documentation](https://openf1.org/), [source repository](https://github.com/br-g/openf1), [REST base](https://api.openf1.org/v1/). Historical coverage is commonly described from 2023 onward. Discover sessions rather than assuming all endpoints exist for every year. Expect historical and real-time access to have different terms. Real-time access has historically required a subscription. Verify current authentication, polling, WebSocket or MQTT options and display rights. Do not assume GitHub code licensing covers timing data.
2. [Jolpica-F1 repository](https://github.com/jolpica/jolpica-f1), [Ergast-compatible base](https://api.jolpi.ca/ergast/f1/), [API documentation directory](https://github.com/jolpica/jolpica-f1/tree/main/docs). This is the project meant by “joipica”. Historically results go back to 1950, lap coverage is often available from 1996 and pit stops from 2011. Verify completeness by season. Treat laps and pit pages as **nested fragments** of a race. A lap can straddle two response pages. Group by driver ID and lap. Inspect MRData.total against record count. Use separate tables for sprint and GP.
3. [FastF1 documentation](https://docs.fastf1.dev/), [core API](https://docs.fastf1.dev/core.html), [examples](https://docs.fastf1.dev/gen_modules/examples_gallery/index.html), [source](https://github.com/theOehrly/Fast-F1). Often useful from 2018 onward for rich session data. FastF1 may correct or interpolate historical data. Keep raw timing and corrected exports separate. A lap selected with pick_fastest after a session is an ex-post analysis. In-session best must use only then-eligible laps.
4. [FIA F1 regulations](https://www.fia.com/regulation/category/110), [FIA events](https://www.fia.com/events/fia-formula-one-world-championship), [F1 results](https://www.formula1.com/en/results), [Pirelli motorsport](https://www.pirelli.com/tyres/en-ww/motorsport). For every season keep a locked record of section, edition, publication date, applicability date, amendments and exceptions. Retrieve actual technical and sporting documents, including event directives, before implementing points, start procedure, compound obligations or active aero.
5. [MultiViewer](https://multiviewer.app/), [Telemetry Tool by Iko Rein](https://www.telemetrytool.com/), [F1 TV](https://f1tv.formula1.com/). These are different products. Confirm intended software, export format and licensing. Treat game UDP telemetry, private simulator channels, an F1 TV viewer and broadcast timing as four different domains. Do not extract protected streams, rebroadcast video or assume an integration API. The prototype uses multi-panel data only.
6. [Kaggle F1 search](https://www.kaggle.com/datasets?search=formula+1), [popular Ergast-derived dataset candidate](https://www.kaggle.com/datasets/rohanrao/formula-1-world-championship-1950-2020), [Kaggle CLI](https://github.com/Kaggle/kaggle-api), [KaggleHub](https://github.com/Kaggle/kagglehub). Inspect the specific version, author, original source and license. A year in a URL may differ from the actual last round.

## First collection run

Run from the project root after installing dependencies. Save command output to your project log. The historical collectors were syntax checked and partially fixture tested. They need a small live contract check with internet access before any backfill.

```powershell
python collect.py sessions 2024
python collect.py season 2024
python season_check.py
1..4 | ForEach-Object { python collect.py weekend 2022 --round $_ }
python historical.py data/smoke_plan.csv
python telemetry.py 2024 1 FP2 VER LEC
python telemetry.py 2024 1 Q VER LEC
1..4 | ForEach-Object { python telemetry.py 2024 $_ R VER LEC }
python pace.py
```

From the printed session list find the Bahrain race session key. Replace SESSION_KEY and the start below with a real in-session UTC instant. If the source stops a request, inspect the response and documentation before retrying.

```text
python collect.py open SESSION_KEY
python open_analysis.py SESSION_KEY
python collect.py car SESSION_KEY --driver 1 --start 2024-03-02T15:05:00Z --minutes 5
```

The collector stores content-hashed JSON and retrieval logs under `local/raw`. Derived views under `local/views` are replaceable. Use `--refresh` for revised results and future calendars. Car requests are intentionally bounded. Check that dates actually fall inside the requested window. Operators in URLs are provider specific. If rejected, compare with current documented query examples. Track local retries and provider limits across all processes, cap daily traffic, prefer provider-supported bulk archives, and stop on persistent 403/429. Do not launch thousands of parallel requests.

**Kaggle inventory**  
Set up the official CLI outside the folder using its current documentation. Run `python kaggle_inventory.py --pages 3`. Search terms include F1, Formula One, weather, telemetry, strategy, lap times, pit stops and tyres. This first pass can miss private, unindexed, newer, differently named or lower-ranked items. Review `local/kaggle/catalog.json`. Expand pages and queries as needed. Record one permitted owner/slug per line in `local/approved.txt`, then run `python kaggle_inventory.py --approved local/approved.txt`. Archives remain zipped. File lists and checksums appear in `local/kaggle/files.json`. Do not run downloaded notebooks automatically. Check member paths and expanded size before extraction. Untrusted spreadsheet formulas and pickle objects are unsafe.

| Candidate type | Include if | Exclude or isolate if |
|---|---|---|
| Ergast mirrors | They fill a documented year gap or give a reproducible snapshot | Same event-driver labels duplicated across mirrors |
| Raw telemetry | Timestamp units, source, sampling and session identity are documented | Source is a racing game or synthetic laps |
| Weather enrichment | Observation station, location, timezone and forecast issue time are present | Full-race averages are presented as pre-race inputs |
| Pit, strategy, compounds | Stop definition and cut time are recoverable | Stint end, final points or a retrospective target leaks into features |
| Images, radio, video | Explicit permission and a measured modeling use case | Redistribution or transcription rights are unclear |

For each archive create an ingestion record with owner, slug, dataset version, download time, license URL and text hash, upstream source, years, row count, grain, key uniqueness, units, timezone, missingness, checksum, transform revision and allowed uses. Deduplicate by business key across sources, not file hash alone. Compare 20 random disagreements and all winner discrepancies. Publish a coverage table by season × session × channel with missing fractions, latencies and rejected rows. “All Kaggle” has no stable boundary. The defensible deliverable is a dated inventory plus documented inclusion rules.

## Research reading list

| Reference | Specific use in this project |
|---|---|
| [Cho et al., Learning Phrase Representations using RNN Encoder–Decoder, 2014](https://arxiv.org/abs/1406.1078) | Original gated recurrence. Compare update-gate conventions against model.py. |
| [Chung et al., Empirical Evaluation of Gated Recurrent Neural Networks, 2014](https://arxiv.org/abs/1412.3555) | Why compare recurrent alternatives under the same evaluation budget. |
| [Guo et al., On Calibration of Modern Neural Networks, 2017](https://proceedings.mlr.press/v70/guo17a.html) | Temperature scaling fitted on validation races. |
| [Gneiting & Raftery, Strictly Proper Scoring Rules, 2007](https://doi.org/10.1198/016214506000001437) | Optimize probabilistic forecasts with proper scores. |
| [Zaheer et al., Deep Sets, 2017](https://arxiv.org/abs/1703.06114) | Pool field context independent of roster order. |
| [Plackett, The Analysis of Permutations, 1975](https://doi.org/10.2307/2346567) | Construct a joint distribution over finishing orders. |
| [TUM race simulation repository](https://github.com/TUMFTM/race-simulation) | Study time-based simulation, pit losses and stochastic events. Check the project's paper list and license before reuse. |
| [TUM race simulation / strategy search on Scholar](https://scholar.google.com/scholar?q=Heilmeier+race+simulation+virtual+strategy+engineer+motorsport) | Locate Heilmeier and colleagues' race strategy and virtual strategy engineer papers. Compare action space, overtaking assumptions and risk. |
| [van Kesteren & Bergkamp, Bayesian analysis of F1 driver and constructor performance](https://scholar.google.com/scholar?q=van+Kesteren+Bergkamp+Formula+One+rank+ordered+logit) | Partial pooling and limits of separating car and driver ability. |
| [scikit-learn common pitfalls](https://scikit-learn.org/stable/common_pitfalls.html), [SimpleImputer](https://scikit-learn.org/stable/modules/generated/sklearn.impute.SimpleImputer.html), [calibration](https://scikit-learn.org/stable/modules/calibration.html) | Prevent fit-time leakage and diagnose probability reliability. |
| [FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/), [DuckDB Parquet](https://duckdb.org/docs/stable/data/parquet/overview) | Serve and query a local replay without operating a large streaming cluster. |
| [OpenFOAM Foundation guides](https://doc.cfd.direct/), [OpenCFD force coefficients](https://doc.openfoam.com/2306/tools/post-processing/function-objects/forces/forceCoeffs/), [NASA turbulence modeling](https://turbmodels.larc.nasa.gov/) | Check distribution-specific syntax, force signs, grid sensitivity and turbulence-model validation. |
| [Ansys Fluent](https://www.ansys.com/products/fluids/ansys-fluent), [SOLIDWORKS Help](https://help.solidworks.com/), [MATLAB Simscape Battery](https://www.mathworks.com/products/simscape-battery.html) | Vendor workflow and solver-specific verification. Some manuals require entitlements. |

For a formal literature review, log database, date, search string, paper version, dataset years, split unit, baselines, availability of code and claims replicated. Search for “F1 tyre degradation state space”, “motorsport pit stop survival analysis”, “Formula One strategy Monte Carlo overtaking”, “ground effect inverted wing RANS” and “hybrid race car minimum lap time optimal control”. Reject studies that randomly split rows of the same race or use final statistics to estimate live performance. No paper-specific performance claim is assumed here.
