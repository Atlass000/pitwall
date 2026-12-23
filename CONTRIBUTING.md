# Contributing

1. Open an issue first for anything larger than a small fix.
2. Set up: `python -m venv .venv`, activate it, then `pip install -e ".[dev]"`. For the dashboard: `cd web && npm ci`.
3. Work on a branch and open a pull request. `AGENTS.md` lists the rules and the checks to run. They apply to people too.
4. CI must pass: tests on Linux and Windows, the web build, the container build, CodeQL and the dependency audit.

Race timing data is not in this repository. Tests that need it skip themselves. `DATA_LICENSES.md` explains why.

Be respectful and assume good faith. Harassment is not accepted. Report problems privately to the maintainer through the contact on the GitHub profile.
