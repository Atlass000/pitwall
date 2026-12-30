# Operations

One process, one user, one computer. It starts in two to eight seconds, depending on what else runs, and 210 MB are enough until a calculation is asked for.

## Look at it

| Where | What |
|---|---|
| `/api/v1/health` | Version, data and its age, models with checksum, memory, free disk, running calculations |
| `/metrics` | Answers and times by route, memory, threads, calculations, caches, in the text format of Prometheus |
| `/api/v1/registry`, `/api/v1/drift` | Model versions and experiments, drift report |
| `local/logs/server.log` | One JSON object per line. The header `X-Request-ID` of an answer finds its line. 4 files of 5 MB |
| `local/logs/<task>-<time>.log` | What a command file printed. The last 30 stay |

## Limits

| Limit | Value | Reason |
|---|---|---|
| Short calculations at once | 2, then 16 waiting | A replay asks one at every lap |
| Long calculations at once | 1, or 2 from three cores on | A core stays free for the pages |
| Calculation time per address | 300 s, winning back 1 s a second | A script that never stops is refused with status 429. A test shows that four replays at once stay below it. `PITWALL_BUDGET` changes it |
| Waiting | 30 s, then status 503 with `Retry-After` | Nobody waits longer |
| Request body and header | 64 kB and 32 kB | The only body is a form with eight values |
| Connections, open replays | 200, 32 | A browser opens six |
| Remembered answers | By number, sizes in the code | The whole server peaked at 684 MB in the load test |

Answers are remembered because the archive cannot change while the server runs. So **close the server before you change data**. The command files check that.

## WebSocket replay

`/api/v1/live/{season}/{round}?lap=0&speed=60` sends a snapshot and then one numbered message per lap. `after=57` goes on after message 57. It replays the archive and is not live timing. **No page needs it**: the pages load a race once and play it themselves. It is kept small and settles the rules for an authorised live feed.

## Models

```
python -m pitwall.registry list | verify | experiments
python -m pitwall.registry rollback race_frozen      back to the version before, or add a number
```

`save_model` stores the version before in `models/versions`. Restart the server after a switch. `models/registry.json` holds data, scores and date of each version. `reports/experiments.jsonl` only grows, and each line carries a checksum of the line before. That shows careless edits. Someone who rewrites the whole file can still hide one, and Git would show that. A new kind of model needs a line in `SAFE` in `pitwall/config.py`. Saving fails with its name otherwise.

## Drift

`python -m pitwall.drift` compares the inputs of 2025 and 2026 with the 46 training races and follows the scores race by race. 2024 shaped the model and 2025 and 2026 are used test seasons, so this watches and decides nothing.

| Season | Inputs that moved | Log loss against the simple rule |
|---|---|---|
| 2025 | Recent form of team and grid | -0.230 (-0.361 to -0.087) |
| 2026 | Grid size (22 cars, never seen in training), pace, gaps, tyre age against the leader, form of team | -0.121 (-0.229 to -0.013) |

Look closer when the model is worse than the simple rule over six races. That happened after rounds 14 and 15 of 2025 and round 20 of 2026, and turned again each time.

## Backup and restore

`BACKUP.cmd` or `python -m pitwall.backup create` copies the prepared data and the models, about 36 MB, and reads the copy again. `--raw` adds the original downloads, about 230 MB more. `restore FILE` unpacks next to the target, checks every file, and only then changes places. The content from before stays beside it as `store.before-<time>`. Delete it yourself when all is well. Copies on the same disk do not help when the disk fails, so take one elsewhere.

A database written by a newer DuckDB does not open with an older one. The app then says so. Rebuild it with `python -m pitwall.etl`.

## Decisions

| Question | Decision | Reason | Would change with |
|---|---|---|---|
| PostgreSQL | No | 19 MB, only read, one user. A second service would need care and backups | Several writers |
| Login | No | Only this computer can ask, and there is nothing personal to protect | Use over a network |
| MLflow or another tracker | No | A handful of models. Two text files and one command do the job | Many trainings a week |
| Redis or a job queue | No | One process with a waiting line inside | Several servers |
| New package `websockets` | Yes | The web server needs it for WebSockets. It has no dependencies of its own | |
| PyTorch in the server | No longer | 540 MB for a network with 32 hidden units. NumPy gives the same numbers to 2e-6, and a test checks it | |

## Docker

`docker compose up --build`. Read-only file system, no extra rights, 2 GB, reachable from this computer only. Mount a prepared `local` folder, because the container cannot build one. The compose file passes `docker compose config`. The image was not built here: a daemon ran, but the registry answered 403. CI builds it.
