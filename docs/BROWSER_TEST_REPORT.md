# Browser tests

Every step ran in Chromium 159 against the real server with the final version 7 build, on 26 December 2026, on two shared processor cores without a graphics card. **Firefox and WebKit were not tested**: their packages could not be downloaded in the build environment.

| Test | What it does | Steps | Result |
|---|---|---|---|
| `tests/browser_monaco.py`, four times | Monaco 2023 to 2026 from the grid to the flag, lap by lap, back to 77, restart, every last lap in the simulator and the strategy, no result shown early | 43 each | passed |
| The same test on invented races | 90, 100, 150 laps and a race stopped after 51 of 78 | 43, 42, 42, 38 | passed |
| `tests/browser_check.py` | Every page at 1440 and 390 pixels, no script error, no sideways scrolling | 26 sections | passed |
| `browser_workstation.py timeline,clock` | Zoom, drag, keys, touch, jumps to stops, cautions and new leaders in four races. One clock for all pages. A late answer is never painted | 75 | passed |
| `browser_workstation.py multi,circuit,sizes,states` | Multiview with saved layouts, 3D circuit, seven window sizes, server gone and back, broken answers, races with missing data | 51 | passed |
| `browser_workstation.py endurance` | Ten full replays, 200 driver changes, 80 page changes, frame times | 9 | passed |
| `browser_workstation.py access` | Keys only, visible focus, names and tables for every chart, axe-core against WCAG 2.2 A and AA on 18 pages at 2 widths | 11 | passed, 0 findings |

The records of these runs are in `docs/evidence/v7/`. The independent auditor walked the Monaco and invented races again on an earlier build, with the same result.

An automatic audit finds only part of all accessibility problems. No person with a screen reader has tried the pages.

## How to repeat

```
python -m pitwall.api
python tests/browser_monaco.py <folder> 2026
python tests/browser_check.py <folder>
python tests/browser_workstation.py <folder>
```

`AXE=<path to axe.min.js>` turns the automatic audit on. Frame times and memory are in [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md).
