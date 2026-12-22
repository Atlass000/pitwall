# Pitwall | Historical evaluation and browser checks

**Verification status.** The bundled machine learning scores come entirely from simulated races. External providers could not be reached during packaging, so there are no real telemetry downloads or measured historical prediction scores in this ZIP. The Historical test screen includes the 38-race plan and matches a locally imported report against it.

Start **START-VALIDATION.cmd** and choose **2** for the proposed historical study or **5** for an offline browser check. See [VERIFICATION.md](VERIFICATION.md) for the test scope.

## 2025 and 2026

Extract all files and run **START-VALIDATION.cmd**. Choose **4** for Jolpica winners and standings, or **3** for FastF1 race downloads and separate model evaluations. Read [SEASONS.md](SEASONS.md) for the study design and output paths. Only the hand-entered 2025 GP winners and season summary are included for the new years. The 2026 results and both seasons' telemetry need an online run.

## Earlier validation options

Read [VALIDATION.md](VALIDATION.md) and start START-VALIDATION.cmd. Option 1 checks four 2022 races. Option 2 runs the 38-race chronological study. The offline demo remains available separately.

# PITWALL • F1 forecasting and engineering lab

**Start here.** Extract the entire folder, then double-click **Dashboard.html**. Keep the entire folder together, including the scripts and data/deep directory. No installation, network, server or API key is needed to explore the replay. If you use Claude Code, open the extracted Pitwall directory and read **CLAUDE.md**. The copy-ready task is in **START_CLAUDE.md**.

### Version 4 • start here

The dashboard has 21 tabs. [Read the V4 guide](research/09_V4_MODELS_AND_TWIN.md) for the model comparison, real-data workflow, limitations and commands.

| New tab | First experiment |
|---|---|
| Network lab | Compare the two-hop graph network and causal Transformer with the GRU at L14 and L17. All scores here are synthetic. |
| Double DQN | Inspect how the action values change with tyre wear. The rule is the default because the learned policy was slower on average. |
| Race twin | Run the entire 44-lap GP or branch from a replay cut. Test tyre changes, weather, safety cars, battery deployment and aero. |
| Historical test | Load a local FastF1 evaluation report or an exported historical state to simulate a finish. No real-world scores are bundled. |

For a first offline run, open Dashboard.html without installing any dependencies. For a permitted FastF1 collection and training run, see the V4 guide. The candidate schedule in examples/chronological.csv has 38 rounds. Verify the source and event distances before backfilling. The training program refuses to substitute synthetic data for missing races.

### Version 3 • start with the seven new tabs

The 17 earlier tabs remain available. Open [the V3 guide](research/08_V3_GUIDE.md) for full instructions, methods, assumptions and the local data workflow.

| Tab | First experiment |
|---|---|
| Race forecast | Compare all 190 pairs, safety-car and DNF scenarios, podium and mean finishing position on three fictional track profiles |
| Pit planner | Compare undercuts and overcuts under changing rain risk, pit traffic and teammate queues |
| Driver lab | Compare teammates and self-supervised fingerprints, or import a local telemetry comparison |
| SHAP | Check which five feature groups account for the original GRU probability |
| Title scenarios | Change a finishing position and recalculate both titles or watch local standings |
| 3D engineering | Rotate the circuit and vehicle, change wing geometry and run the energy study |
| Race engineer | Ask a focused English question about the selected driver and lap |

No remote provider is connected. The bundled race, traces and trained risk models are synthetic. A local FastF1 training path, OpenF1 file bridge and loopback board are included. No real racing telemetry or service credentials are bundled.

### Original version 2 experiments

The original ten tabs remain available. Start with **Deep learning** to compare an original GRU, a temporal convolutional network, its attention variant and their equal-weight average on a separate benchmark. Then try **Strategy test** to simulate two actions with 2,500 paired draws. Open **Decision lab** to inspect 720 independent teaching scenarios, starting with the largest policy error. Everything is precomputed or runs locally in the browser. The main timing tower retains the original GRU.

Read [Deep learning experiments](research/06_DEEP_LEARNING.md) for reproduction commands and [Next experiments](research/07_NEXT_EXPERIMENTS.md) for a prioritized roadmap. The original Model check report uses 20 test races. Deep learning uses a fresh set of 60. Only compare models within the same test set. All training and test results use simulated data.

### Try this in five minutes

1. The timing tower opens on lap 16, during a simulated safety car. Jump back to lap 14. Pick a driver and a rival, then play forward. Study probability changes at the stop cycle. The numbers are percentages of winning, not betting prices.
2. Scrub to lap 30 when rain arrives. See how the timing order and compound history change. Pit risk is a one-lap forecast, so look at lap 29 to study what was predicted before the shower.
3. Open Sectors to compare where time was lost. In Tyres & pits change the number of laps to wait. Inspect the sign of “wait minus now”. The scenario makes strong assumptions.
4. Switch FP1, FP2, FP3 and Q in Session lab, then compare provisional points and title chances in Championship. The Model check tab explains the benchmark.
5. Open `engineering/battery.svg`, then inspect `engineering/wings.scad` or the three STL configurations. These physical studies are independent of the race predictions.

### What you have

| Part | Delivered | Boundary |
|---|---|---|
| Offline race | 20 fictional drivers, 10 teams, 44 laps, 18 lap-linked views plus Archive, Decision lab and Historical test | No real-time connection or media stream |
| ML | GRU, TCN, attention, ensemble, first-stop hazards, conditional tyre choice and an imitation policy | Trained on simulations only |
| Season | Conditional Monte Carlo for drivers and constructors | Simplified scoring, fictional prior and future events |
| Data | Hand-compiled GP winner codes for 252 rounds across 2014–2025, season summaries, collectors and analysis scripts | Unverified starter table. No downloaded F1 telemetry, Kaggle archive or current calendar in this build |
| Engineering | Parametric wings, 3 STL assemblies, 4 SOLIDWORKS curves, CFD test matrix, energy simulation, SVG, MATLAB check | No CFD solves, no native SOLIDWORKS files, no MATLAB verification |
| Research | Nine technical chapters, source links, model and data limitations, SQL design, phased build plan | Offline synthesis. No live source review was possible |

The small 2014–2025 table uses winner abbreviations HAM Hamilton, ROS Rosberg, RIC Ricciardo, VET Vettel, VER Verstappen, BOT Bottas, RAI Räikkönen, LEC Leclerc, GAS Gasly, PER Pérez, OCO Ocon, SAI Sainz, RUS Russell, NOR Norris and PIA Piastri. It excludes sprints. Reconcile with the dated source before quoting. `season_check.py` regenerates the two CSVs, marks matches against any downloaded race results and prints disagreements. HHI is the sum of squared win shares. For example, the table suggests .7562 in 2023 versus .21181 in 2024. It describes how concentrated wins were, not who will win the next race. Never feed completed-season aggregates into an earlier forecast.

### Review real data after collecting it

The seventh tab, **Archive**, reads a local JSON file and stays separate from the simulation views. Follow the first research chapter to download a session. For OpenF1 use `python export_archive.py open SESSION_KEY` with the numeric key. For a FastF1 comparison after the example qualifying command run `python export_archive.py fast local/telemetry/2024/1/Q`. Choose the resulting archive.json on the Archive tab. Compare two drivers' recorded laps or best-lap channels. This is a post-session inspector, not a causal replay. No downloaded examples are bundled.

### Learn and build in this order

| Stage | What to learn | Concrete finish line |
|---|---|---|
| 1 • Timing | Python, NumPy indexing, timestamps, joins, missing data | Reproduce a single GP timing tower from dated raw records |
| 2 • Baselines | Linear algebra, OLS, ridge, SimpleImputer, correlation, log loss, Brier | Beat or transparently report against rank and gap on chronological data |
| 3 • Sequence | GRU gates, cross-entropy, masking, backpropagation, calibration | Verify prefix invariance and evaluate by race phase |
| 4 • Strategy | Hazard, censoring, regression residuals, paired simulation | Forecast next stop, alternatives and uncertainty without future features |
| 5 • Season | Joint finishing ranks, Monte Carlo, rule versions, countback | Reproduce one official ledger exactly before estimating title odds |
| 6 • Live | Streaming event time, WebSockets, reconnect, monitoring | Replay one weekend sequentially and complete a permitted private shadow run |
| Parallel lab | Mechanics, numerical methods, CFD, battery energy, MATLAB | Validate one wing and one energy balance before optimizing mechanisms |

### Windows setup

Use Python 3.12 or 3.13 in a project-local environment. The offline dashboard works without Python. The first commands need package access unless NumPy is already installed. The optional Node check requires a current Node release.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install numpy
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe build_demo.py
.\.venv\Scripts\python.exe engineering/energy.py
.\.venv\Scripts\python.exe engineering/wings.py
node check_dashboard.cjs
node check_v3.cjs
node check_v4.cjs
```

To install the optional real-data stack, use `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. In other examples `python` means this environment's Python. Activate it in a compatible terminal or use the full path. Pin resolved versions after testing. If using a GPU later, benchmark a CPU baseline first. The included network needs no CUDA.

### Reading order

- [01 • Source registry, API examples, Kaggle and literature](research/01_SOURCES.md)
- [02 • Math, performance factors, GRU and evaluation](research/02_MODELS.md)
- [03 • Pit, tyre, telemetry, strategy and championship models](research/03_STRATEGY.md)
- [04 • Wing design, CFD and braking energy](research/04_ENGINEERING.md)
- [05 • Live architecture, flag handling, weather and multiview](research/05_LIVE_PLATFORM.md)
- [Verification record](VERIFICATION.md)

**First meaningful real milestone** — reproduce the 2024 Bahrain GP from an archive with every prediction timestamped. Then add a second GP with different weather or caution conditions. Do not interpret a four-race smoke test as evidence of accuracy. Live access, rate limits, licensing, 2026 rule amendments and all provider interfaces must be checked online.
