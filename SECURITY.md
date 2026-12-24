# Security

**Report a problem** through [a private advisory](https://github.com/Atlass000/pitwall/security/advisories/new), not a public issue. The latest release is the supported version.

- The server listens on 127.0.0.1 only and refuses unknown host names. It has no login, so do not expose it to a network. Docker publishes it to this computer only.
- Read-only: the API opens the database read-only, and SQL values are bound parameters. Table names in exports come from a fixed list.
- File access: the original demo route serves only files that `Dashboard.html` references.
- **Model files are Python pickles, which can run code when opened.** The app opens a model only if it matches `models/SHA256SUMS`, and training updates that file. This catches a swapped or damaged model, not someone who can change both files.
- No credentials are needed or stored. `.env` and tokens are ignored by Git.

Checks run on 23 December 2026: Ruff security rules and Bandit found nothing in `pitwall/`, with pickle and fixed-list SQL reviewed and excluded. `npm audit` found 0 vulnerabilities.

`pip-audit` on a clean install found one open issue: CVE-2026-92786 in LightGBM 4.7.0, with no fixed version yet. It needs a crafted model file, so the rule above covers it. LightGBM is only used for the comparison model.
