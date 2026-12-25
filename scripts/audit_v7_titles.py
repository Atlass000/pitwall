"""Audit: do title forecasts, driver fingerprints and pre-race inputs change when later races change?   python scripts/audit_v7_titles.py <empty folder>"""
import json
import os
import pickle
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(os.getenv("AUDIT_CODE", Path(__file__).resolve().parent.parent))
CASES = [(1976, 9), (1994, 7), (2007, 10), (2021, 14), (2025, 12), (2026, 11)]


def world(source, target, year, after):
    """Every later result is turned round, final tables are removed, and lap times of later races are shuffled between the cars."""
    shutil.copytree(source / "history", target / "history", ignore=shutil.ignore_patterns("features-*"))
    (target / "tables").mkdir()
    for f in (source / "tables").glob("*.parquet"):
        if f.stem not in ("laps", "results", "stints"):
            (target / "tables" / f.name).symlink_to(f)
    rng = np.random.default_rng(5)
    for name in ("results", "sprint", "qualifying", "sprint_qualifying"):
        r = pd.read_parquet(target / "history" / f"{name}.parquet")
        late = (r.year > year) | ((r.year == year) & (r["round"] > after))
        who = [c for c in ("driver_id", "driver_number", "constructor_id", "engine_manufacturer_id") if c in r]
        for _, i in r[late].groupby("race_id").groups.items():
            r.loc[i, who] = r.loc[rng.permutation(i), who].to_numpy()
        r.to_parquet(target / "history" / f"{name}.parquet", index=False)
    for name in ("driver_standings", "constructor_standings"):
        r = pd.read_parquet(target / "history" / f"{name}.parquet")
        r[r.year < year].to_parquet(target / "history" / f"{name}.parquet", index=False)
    r = pd.read_parquet(target / "history" / "round_standings.parquet")
    r[(r.year < year) | ((r.year == year) & (r["round"] <= after))].to_parquet(target / "history" / "round_standings.parquet", index=False)
    races = pd.read_parquet(source / "tables" / "races.parquet")
    late = set(races[(races.season > year) | ((races.season == year) & (races["round"] > after))].session_key.dropna().astype(int))
    laps = pd.read_parquet(source / "tables" / "laps.parquet")
    m = laps.session_key.isin(late)
    laps.loc[m, "lap_duration"] = laps.loc[m, "lap_duration"].sample(frac=1, random_state=1).to_numpy()
    laps.to_parquet(target / "tables" / "laps.parquet", index=False)
    s = pd.read_parquet(source / "tables" / "stints.parquet")
    s[~s.session_key.isin(late)].to_parquet(target / "tables" / "stints.parquet", index=False)
    res = pd.read_parquet(source / "tables" / "results.parquet")
    o = (res.season > year) | ((res.season == year) & (res["round"] > after))
    for _, i in res[o].groupby(["season", "round"]).groups.items():
        res.loc[i, ["position", "points"]] = res.loc[rng.permutation(i), ["position", "points"]].to_numpy()
    res.to_parquet(target / "tables" / "results.parquet", index=False)


def ask(year, after):
    from pitwall import forecast, history, title_study
    out = dict(study=title_study.simulate(year, after, 300))
    if year >= 2004:  # the app starts there
        out["app"] = forecast.title(year, after, 500, .3, .6)
    d = history.prerace(1950 if year < 1994 else 1994)
    seen = d[(d.year < year) | ((d.year == year) & (d["round"] <= after))]
    out["inputs before the race"] = seen.select_dtypes("number").to_numpy()
    if year >= 2024:
        from pitwall import season
        from pitwall.fingerprint import FEATURES, race_table
        t = race_table()
        out["fingerprint rows"] = t[t.order <= year * 100 + after].sort_values(["order", "code"])[FEATURES].to_numpy(float)
        out["old simulation"] = season.simulate(year, after, 500)
    sys.stdout.buffer.write(b"@@@" + pickle.dumps(out))


def main(folder):
    from audit_v7_future import differs
    source, folder = Path(os.environ["PITWALL_STORE"]), Path(folder)
    for case in CASES:
        target = folder / "_".join(map(str, case))
        target.mkdir()
        world(source, target, *case)
        got = []
        for store in (source, target):
            r = subprocess.run([sys.executable, "-W", "ignore", __file__, "ask", *map(str, case)], capture_output=True, env=dict(os.environ, PITWALL_STORE=str(store), PYTHONPATH=str(ROOT)))
            if b"@@@" not in r.stdout:
                raise SystemExit(r.stderr.decode()[-2000:])
            got.append(pickle.loads(r.stdout.split(b"@@@", 1)[1]))  # noqa: S301 - written by this script a moment ago
        shutil.rmtree(target)
        print(case, json.dumps({k: [(p, str(x)[:50], str(y)[:50]) for p, x, y in differs(got[0][k], got[1][k])[:4]] or "same" for k in got[0]}), flush=True)


if __name__ == "__main__":
    ask(int(sys.argv[2]), int(sys.argv[3])) if sys.argv[1] == "ask" else main(sys.argv[1])
