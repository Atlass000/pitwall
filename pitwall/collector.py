"""Download the race data the archive still lacks. Resumes, skips what is cached, one request at a time.

python -m pitwall.collector --dry-run     list what is missing
python -m pitwall.collector               download, then rebuild the database
OpenF1's free limit is about 30 requests a minute, so parallel downloads would only cause errors.
"""
import argparse
import json
from urllib.error import HTTPError, URLError

import pandas as pd

from .config import RAW, ROOT, STORE

ENDPOINTS = ("drivers", "stints", "pit", "weather", "race_control", "position")
AVERAGE_KB = dict(drivers=9, stints=7, pit=5, weather=33, race_control=22, position=60, intervals=4300)


def missing(manifest, races, endpoints=ENDPOINTS):
    have = set(manifest.url)
    return [(int(r.session_key), r.season, r.race, name) for r in races.dropna(subset=["session_key"]).itertuples() for name in endpoints
            if f"https://api.openf1.org/v1/{name}?session_key={int(r.session_key)}" not in have]


def raw_is_complete(manifest):
    """Rebuilding from a partial raw folder would silently lose data, so refuse."""
    have = {json.loads(p.read_text())["url"] for source in ("open", "jol") for p in (RAW / source).glob("*/latest.json")} if RAW.exists() else set()
    return set(manifest.url) <= have


def main():
    import collect
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--intervals", action="store_true", help="also fetch live gaps, about 200 MB. No model uses them yet")
    a = ap.parse_args()
    manifest, races = (pd.read_parquet(STORE / "tables" / f"{n}.parquet") for n in ("manifest", "races"))
    if not raw_is_complete(manifest):
        raise SystemExit(f"The original downloads are not all in {RAW}.\nCopy the 'raw' folder from your existing 'local' folder there first. Nothing was changed.")
    collect.BASE = RAW
    todo = missing(manifest, races, ENDPOINTS + (("intervals",) if a.intervals else ()))
    todo = [t for t in todo if not (RAW / "open" / __import__("hashlib").sha256(f"https://api.openf1.org/v1/{t[3]}?session_key={t[0]}".encode()).hexdigest() / "latest.json").exists()]
    print(f"{len(todo)} downloads missing, roughly {sum(AVERAGE_KB[t[3]] for t in todo) / 1000:.0f} MB and {len(todo) * 3 / 60:.0f} minutes")
    if a.dry_run:
        return
    failed = []
    for n, (key, season, race, name) in enumerate(todo, 1):
        try:
            rows = collect.fetch("open", name, {"session_key": key})
            print(f"[{n}/{len(todo)}] {season} {race}: {name}, {len(rows)} records", flush=True)
        except (HTTPError, URLError, TimeoutError, ValueError) as e:
            kind = f"HTTP {e.code}" if isinstance(e, HTTPError) else type(e).__name__
            failed.append(dict(season=int(season), race=race, endpoint=name, error=kind))
            print(f"[{n}/{len(todo)}] {season} {race}: {name} failed, {kind}", flush=True)
    (STORE / "failed_downloads.json").write_text(json.dumps(failed, indent=1))
    from .etl import build
    build()
    print(f"Database rebuilt. {len(failed)} downloads failed. Run again to retry them." if failed else "Database rebuilt. Nothing is missing.")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT))
    main()
