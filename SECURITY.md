# Security

- The server listens on 127.0.0.1 only and refuses unknown host names. It has no login, so do not expose it to a network. Docker publishes it to this computer only.
- Read-only: the API opens the database read-only, and SQL values are bound parameters. Table names in exports come from a fixed list.
- File access: the original demo route serves only files that `Dashboard.html` references.
- **Model files are Python pickles, which can run code when opened.** Load only the ones you trained or received with this project. Checksums are in `models/SHA256SUMS`.
- No credentials are needed or stored. `.env` and tokens are ignored by Git.

Checks run on 23 December 2026: Ruff security rules and Bandit found nothing in `pitwall/`, with pickle and fixed-list SQL reviewed and excluded. `npm audit` found 0 vulnerabilities.
