# Blockers

| What | Evidence | What was tried | How to continue |
|---|---|---|---|
| Real telemetry and the missing 2023 and 2024 records | `api.openf1.org`, `api.jolpi.ca` and `livetiming.formula1.com` answer 403 from the network filter of this workspace (24 December 2026) | One request to each. No way around it was looked for | Run `DOWNLOAD_TELEMETRY.cmd` on the owner's PC, or allow the two API addresses in the workspace settings |
| Any run on the RTX 4060 | This workspace has no GPU | The CPU path runs | Run `RUN_BENCHMARKS.cmd` on the owner's PC |
| Windows scripts on Windows | No Windows machine here | The Python behind them is tested on Linux | Run `SYSTEM_CHECK.cmd`, then `SETUP.cmd` |
| Firefox and WebKit | `cdn.playwright.dev` is blocked | Chromium is used | `python -m playwright install firefox webkit`, then the browser tests with that engine |
| Publishing | Needs the owner's yes | Nothing was sent | Say yes, then push the branch |
