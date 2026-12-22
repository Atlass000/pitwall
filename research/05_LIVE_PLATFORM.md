# Live platform specification

## Design for a single laptop first

Use Python 3.12, NumPy, DuckDB over partitioned Parquet for historical scans and SQLite in WAL mode for a single local writer. Add FastAPI with REST for snapshots and a WebSocket for deltas. Keep the offline page as a reference replay. A typed React or plain JS front end can consume the same versioned contract. Avoid operating a queue cluster until replay benchmarks show a bottleneck. A small GRU is CPU-friendly. With 16 GB RAM, process one session or selected driver at a time. Keep high-rate car channels in independent partitions. Preview one race's size before sizing the season.

A rough storage example only. At 3.7 samples/s × 22 entrants × 7,200 seconds there are about 586,000 car samples per GP, before location and practice. At 150 bytes per record that is roughly 88 MB uncompressed. Actual formats and rates vary. Keep at least two copies of critical raw records and check disk usage before any year-wide pull. Use a separate offline machine or reduced meshes for high-cell-count CFD. Never let a simulation block a live timing update.

## Pipeline

1. Resolve session-key identities using season, round, layout, session kind and published start UTC. Map driver number to an entrant for that session only. Keep number changes, aliases and substitutions effective-dated. Distinguish the same circuit with different layouts. Sync the future calendar using a dated snapshot and store cancelled/rescheduled entries.
2. Collect raw permitted events with source timestamp, observed receipt timestamp, local sequence, payload version and hash. The optional schema in `schema.sql` stores revision history. A publication time earlier than local receipt does not make an event available earlier. A reconstructed historical feed with no receipt time must declare the delay model.
3. Validate schema, units, timezone offsets, lap counts, grid and track-local sector IDs. Parse intervals that are decimal seconds, missing or lap deficits separately. Keep unknown distinct from zero. Maintain an identity audit table. Test duplicate events and out-of-order corrections.
4. Produce canonical topic records for weather, session status, timing, sector, lap, stint, pit entry, pit exit, flag, position, results and car samples. A stint post-race record with start and end is split into observable start and eventual close. Never expose its future ending lap. Only publish finish information after confirmation.
5. Maintain a per-session state reducer with snapshots and watermarks. Distinguish event time, decision time and processing time. Sort accepted events deterministically. Save as-issued predictions immutably. If a late correction arrives, replay from the last checkpoint preceding its source time and issue a new version. Preserve the original for evaluation.
6. At an eligible lap cut build a field tensor with an entrant mask and per-car staleness. Update the race model. Offload season paths and strategic rollouts to a separate worker using a snapshot ID. Discard results when their snapshot is superseded. A stale model must never bind to a newer timing tower without a visible age.
7. After the race, reconcile against official classifications, version corrections, run metrics and write a model report. Retrain between events using approved folds and immutable manifests. Do not retrain a live neural network using the current race's eventual winner.

### Example wire format (fictional, incomplete field)

```json
{
  "schema": 1,
  "session": "demo-R13",
  "seq": 1082,
  "cut_utc": "2026-01-01T12:22:44Z",
  "mode": "simulated",
  "provider_age_ms": 1200,
  "phase": "RACING",
  "track": {"global":"GREEN","local":[{"sector":7,"flag":"YELLOW"}]},
  "weather": {"air_c":24,"track_c":37,"rain":false,"age_s":28},
  "cars": [{"id":"car-02","position":3,"completed":15,"gap_s":3.508,
            "lap_debt":0,"compound":"M","age_laps":11,"last_lap_s":86.334,
            "pit_next_lap":0.18,"win":0.14,"quality":"fresh"}],
  "model": {"id":"timing-v1","tick":"lap","trained_through":"demo"}
}
```

Example message contains one car for brevity. A full snapshot must include every eligible entrant, probabilities within [0,1] and a win total of 1 within tolerance. In a void or unknown field send nulls and a reason. Use null, never NaN, for absent JSON values. On disconnect render the last good timestamp and a stale badge. After reconnect request a fresh snapshot, then deltas strictly after that sequence. Never auto-switch to simulated data without explicit labeling.

Suggested routes include `GET /sessions`, `GET /sessions/{id}/snapshot?as_of=...`, `GET /sessions/{id}/cars/{car}/laps`, `GET /compare?session=...&cars=...&lap=...`, `GET /seasons/{year}/standings?as_of=...`, `POST /scenarios` for isolated analysis and `WS /sessions/{id}/stream?after=...`. Keep provider credentials on the server. Use safe text rendering for provider messages, a read-only API by default, token rotation and bounded queries. A browser should never receive the supplier's secret. Respect data retention and public display terms.

## Flags and weather

Prefer provider race-control messages over computer vision. Maintain session phase, global status and a map of local zones independently. Preserve raw message, issue time, scope, category and cancellation. A local green clears only that zone. A chequered flag can apply to one car before others finish. “Safety car in this lap” is not the same as open green racing. A red flag freezes relevant clocks and may allow tyre changes. VSC ending is a transitional state. Use provider-specific, versioned mappings; unidentified codes enter a review queue. Test two simultaneous yellows, a sector clear during a global neutralization, suspension, restart, duplicated notices and withdrawn penalties.

`open_analysis.py` exports an ordered notice log from historical sessions. Full live state handling is still to build. If vision is ever added for authorized footage, train on labeled frames across circuits, include abstention, measure detection delay and false alarms, and show it as a low-confidence auxiliary signal. Never present a vision guess as official control.

Display observed air temperature, track temperature, wind, rain status, humidity and age when present. Use degrees Celsius, m/s and an explicit direction convention. Rainfall at one sensor is evidence with limited spatial coverage. For inferred wetness use compound transitions, relative pace and race-control messages alongside rain, with a confidence tag. For forecast features store issue time, target time, spatial resolution and version. Do not retrospectively join the realized conditions as if they were known.

## Screens and acceptance checks

| Workspace | Action | Release test |
|---|---|---|
| Race control | Select two drivers, replay or pause, see leader, win change in percentage points and pit risk | All cars retain stable identities through order swaps |
| Driver matrix | Sort by pace, tyre, pit loss, last/best sectors, top speed and uncertainty | Equal cut time across columns, missing cells stay empty |
| Sector analysis | Inspect S1/S2/S3 and cumulative gap with deleted-lap markers | Sector sum matches lap within provider rounding or shows an exception |
| Practice and qualifying | Choose FP or Q, legal best or a specific lap, compare traces and fingerprint | A later session cannot alter an earlier forecast |
| Strategy | Compare stop now, extend, alternative compound and rival response | Every result shows assumptions, sample count and permitted constraints |
| Championship | Switch previous official / if finished now / simulated season | Reproduce verified previous classifications and countback |
| Multiview | Tile tower, comparison, track map, control log and forecast around one common playback clock | Every panel attaches to matching snapshot ID |
| Data health | List provider status, last good timestamp, missing channels, model age and calibration | No probabilities silently continue during a disconnected session |

A track map requires reliable coordinates, transformations and orientation. Centre and rotate from metadata when supported, distinguish pit lane from track and flag interpolation gaps. A spectator's video has separate delay. Permit a user-defined time offset for authorized playback. Keep video external unless provider terms explicitly allow embedding. The demo has synchronized data panels only. No F1 TV redistribution or private protocol integration is supplied.

## Reliability and test plan

- Define internal timing goals after measuring source latency. Example local targets are under 250 ms p95 from accepted lap record to updated win vector and 2 s for a refreshed title simulation. Report feed age separately. Do not promise a faster update than the source provides.
- Test deterministic event replay, packet duplication, out-of-order delivery, replay speed changes, delayed official decisions, wet-to-dry changes, pit double-stacks, no stop, replacement drivers, sprint weekend, shortened race, lapped cars, exclusions, retirement/restart and unknown flags.
- Freeze model and data version per session. Shadow a full weekend without publishing forecasts. Compare delivered probabilities with the immutable as-issued archive. Alert on schema changes, stale session identity, unknown-car count, probability mass drift, calendar revisions and feature distribution shifts.
- Before external launch review source agreements, Formula 1 branding, timing redistribution, privacy, rate limits and hosting costs. Present as an independent educational analysis project. Live market or betting odds are outside scope.
