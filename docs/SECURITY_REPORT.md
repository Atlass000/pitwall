# Security report, version 7

Date: 25 December 2026. Written by the agent that built this part. The independent audit is in [AUDIT_V7.md](AUDIT_V7.md).

**What is at risk.** The app runs on one computer for one person. It holds no accounts and no secrets. Worth protecting are the private timing data, the computer itself (model files are pickles), and the files of other programs. The likely attacker is a web page open in the same browser, a model or backup file from elsewhere, or a changed dependency. Somebody who already runs programs as the user can do everything the user can, and the app cannot stop that.

## Open findings

| ID | Severity | Finding and impact | Mitigation today | How to check |
|---|---|---|---|---|
| S2 | Medium | **The bundled checksums do not prove trust.** Whoever can change a model can usually change `SHA256SUMS` too. | The reader opens only 20 listed names, so a pickle cannot reach `os`, `eval` or project functions that write. A format without pickle would remove the rest. | `pytest tests/test_security.py -k pickle` |
| S3 | Low | **No login.** Every program of this user can ask the server. If someone sets `PITWALL_HOST=0.0.0.0` outside Docker, the network can too, after guessing a host name. | Listens on 127.0.0.1. Host names are checked. The documents warn. | `netstat -an`, port 8765 must show 127.0.0.1 |
| S4 | Low | **On the owner's computer, Python packages have version ranges, not hashes.** A new or hijacked release would be installed. | Weekly audit and Dependabot with seven days of delay. Since 7.1, CI, the container, tools and actions use fixed checksums (`requirements/`). | `pyproject.toml` |
| S5 | Low | **A reader who never reads keeps one socket and up to 64 kB** after a replay was given up, until the connection breaks. | 32 replays and 200 connections at most. | `pytest tests/test_backend.py -k stream` |
| S6 | Low | **A calculation that has started cannot be cancelled** when its reader leaves. | One or two run at once, 16 wait in each of two lanes, waiting ones are dropped when the reader leaves, 300 s of calculation per address. | `pytest tests/test_backend.py -k flood` |
| S7 | Info | **`/api/docs` loads Swagger UI from a CDN.** The app itself loads nothing from elsewhere. | Fixed version, integrity checksums from the npm package, own content policy. Tried in Chromium with the npm files in place of the CDN: 38 operations appear, and one changed byte is refused. The CDN itself could not be reached from here. | Open the page once with internet access |
| S8 | Info | **The V4 research scripts in the main folder are not hardened.** They are kept unchanged and the app does not use them. | Outside Bandit, mypy and this report. | `git ls-files '*.py'` |

## Fixed in 7.1

| What | Before |
|---|---|
| S1: trained trees are stored as plain number arrays and read by `pitwall/trees.py`. LightGBM is no longer installed with the app, only for training | LightGBM 4.7.0 (CVE-2026-92786, no fixed version) parsed the bundled model files |
| Checksums for every Python package in CI and the container | Version ranges |
| Random input tests for the calculations of the page | None |

## Fixed in 7.0

| What | Before |
|---|---|
| Restricted reader for model files | Any pickle with a matching checksum was opened |
| Origin check for pages and WebSockets | Only the host name was checked |
| Database handle without file access, extensions or settings | Read-only, but SQL could have read other files |
| Limits for calculations, bodies, headers, connections | None. Forty simulations could run at once |
| Checked names, sizes and links when a backup is unpacked | There were no backups |
| Content policy on the old demo and the API page, pinned Swagger UI | No policy, "latest 5.x" from the CDN without a checksum |
| Text cells in CSV exports cannot start a formula | They could |
| Unexpected errors show a request id only | Plain "Internal Server Error", and invalid numbers in a body caused one |

## Checks that were run

| Check | Result |
|---|---|
| `ruff check pitwall tests scripts` with the security rules | Nothing found |
| `bandit -r pitwall scripts -s B101,B311` | No high finding. 15 medium at the time of the audit: 14 SQL texts with table names from fixed lists and one opened address, which the code checks first. Low ones are subprocess calls with fixed arguments, never through a shell. Each was read |
| `mypy` | No errors for Linux and for Windows. Strict for the nine modules that guard and run the app. **Not covered:** `pitwall/engineering` and `pitwall/cfd`, 16 remarks, all about dictionaries and unpacked arrays |
| `pip-audit` on the versions a new install gets today | 1 known issue, S1. NVIDIA packages, which only Linux installs, were left out |
| `npm audit` | 0 vulnerabilities |
| `zizmor` on the workflows | No findings |
| Secret scan with detect-secrets and an own test | Only checksums. The own test runs in CI |
| 60 security tests | Pass, on the lowest and the newest package versions allowed at the time. Hosts, origins, headers, paths, SQL, pickles, archives, limits |
| Random values for every endpoint | Only 200, 404, 409, 422, 429 and 503. No internal text in an answer |

Not done: CodeQL runs on GitHub only. No test by an outside person. Windows file permissions were not looked at.

## Repeat

```
pip install -e ".[dev]" bandit pip-audit
ruff check pitwall tests scripts && bandit -r pitwall scripts -s B101,B311 && python -m mypy
python -m pytest tests/test_security.py tests/test_backend.py
cd web && npm audit
```
