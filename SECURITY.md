# Security

**Report a problem** through [a private advisory](https://github.com/Atlass000/pitwall/security/advisories/new), not a public issue. The latest release is the supported version.

- The server listens on 127.0.0.1 only, refuses unknown host names, and refuses requests and WebSockets from pages of other origins. It has no login, so do not expose it to a network. Docker publishes it to this computer only.
- Read-only: SQL values are bound parameters. The database handle can neither write nor open other files, whatever a query says.
- Calculations, request bodies, open replays and connections have limits.
- **Model files are Python pickles, which can run code when opened.** The app opens a model only if it matches `models/SHA256SUMS` and names nothing outside a short list in `pitwall/config.py`. The checksum shows only that a file is unchanged. It does not show that a file can be trusted.
- No credentials are needed or stored. `.env` and tokens are ignored by Git.

One dependency has an open advisory, CVE-2026-92786 in LightGBM, without a fixed version. It needs a crafted model file.

All checks, results and open findings: [docs/SECURITY_REPORT.md](docs/SECURITY_REPORT.md).
