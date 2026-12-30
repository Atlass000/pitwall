# Architecture

```mermaid
flowchart LR
  P[OpenF1 and Jolpica] -->|collect.py, pitwall.collector| R[local/raw<br>hash-named JSON]
  R -->|pitwall.etl| T[Parquet tables] --> D[(DuckDB)]
  T -->|pitwall.features| F[Causal snapshots<br>one per leader lap]
  F -->|pitwall.predict| M[models/*.pkl] & Q[reports/*.json]
  M -->|pitwall.publish| O[Out-of-sample forecasts]
  D & O & M & Q --> A[FastAPI /api/v1] --> W[React dashboard]
  T --> S[pitwall.strategy, pitwall.season] --> A
  E[pitwall.engineering] --> A
```

```mermaid
erDiagram
  races ||--o{ results : "season, round"
  races ||--o{ laps : session_key
  races ||--o{ stints : session_key
  races ||--o{ pit : session_key
  races ||--o{ weather : session_key
  races ||--o{ race_control : session_key
  races ||--o{ neutral : session_key
  races ||--o{ intervals : session_key
  races ||--o{ car_data : session_key
  results ||--o{ laps : "driver_number in that race"
```

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant D as DuckDB
  participant M as Frozen model
  B->>A: GET /races/2026/7
  A->>D: laps, tyres, messages
  A-->>B: snapshots and stored forecasts
  B->>A: GET /races/2026/7/explain?code=RUS&lap=30
  A->>M: re-run with one input group restored
  A-->>B: effect of each group
```

## Version 7: who owns what

| Module | Owns |
|---|---|
| `state.py` | Distance, laps run, race state from grid to classification. Nothing else may guess a race length |
| `checks.py`, `limits.py` | Which seasons, laps and cars exist. How many calculations may run |
| `live.py` | WebSocket replay of an archived race |
| `horizon.py`, `undercut.py`, `planner.py` | Next stop, stopping first, pit plan |
| `sequence.py`, `serving.py`, `train.py` | Race networks of any length, lap-by-lap forecasts, training on your computer |
| `fingerprint.py`, `points.py`, `title_study.py` | Driver fingerprint, points rules since 1950, title forecasts |
| `sim/` | Whole races and pit policies |
| `engineering/race.py` | One car over a full race distance |
| `telemetry/`, `collector.py` | Schema, coverage, download plan and resumable collector |
| `registry.py`, `drift.py`, `backup.py`, `launcher.py` | Model versions, drift, backups, the Windows files |
| `web/src/store.ts`, `clock.tsx`, `net.ts` | One clock and one request layer for all race pages |

A race page asks for `/races/{season}/{round}` first, which holds no result. `/races/{season}/{round}/result` is asked for at the flag, or when the reader wants to see it.

## Decisions

| Choice | Reason |
|---|---|
| DuckDB and Parquet, no PostgreSQL, Redis or ClickHouse | One user, read-only, 13 MB of tables. A server database adds setup and no benefit |
| One request at a time in the collector | The provider limits request rate, so parallel downloads only cause errors |
| Snapshot 30 s after the leader | Most of the field has crossed the line, and the leader has not yet finished the next lap |
| Conditional logit as the baseline | It is hard to beat late in a race and easy to inspect |
| Forecasts stored, explanations live | The replay stays instant. An explanation costs one model run per input group |
| Hand-written SVG charts | Six chart needs did not justify a 1 MB chart library |
| Git tags, SHA-256 and JSON reports instead of MLflow | Two model files. MLflow becomes worthwhile with regular retraining |
