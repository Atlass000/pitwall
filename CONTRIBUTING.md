# Contributing

1. Open an issue first for anything larger than a small fix.
2. Set up: `python -m venv .venv`, activate it, then `pip install -e ".[dev]"`. For exactly the versions of CI: `pip install --require-hashes -r requirements/dev.txt`, then `pip install --no-deps --no-build-isolation -e .`. To renew them, run the workflow `Lock files` and copy its result. For the dashboard: `cd web && npm ci`.
3. Work on a branch and open a pull request. `AGENTS.md` lists the rules and the checks to run. They apply to people too.
4. CI must pass: tests on Linux and Windows, the web build, the container build, CodeQL and the dependency audit.

Race timing data is not in this repository. Tests that need it skip themselves. `docs/DATA_LICENSES.md` explains why.

Please follow the [code of conduct](CODE_OF_CONDUCT.md).
