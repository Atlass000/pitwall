"""Audit: does anything shown at a lap depend on what came later?

    python scripts/audit_v7_future.py <empty folder> [season round lap ...]

For each case a second archive is made in which the future is different: laps, stops, tyre sets, messages and weather after the cut are deleted, the race gets
another length and the reverse result, and all later races vanish. Then every answer of the server for that lap is asked from both archives and compared.
The times in the archive decide what was known: a tyre set is known when its out lap has begun, and a lap time when the lap is over.
"""
import json
import os
import pickle
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(os.getenv("AUDIT_CODE", Path(__file__).resolve().parent.parent))
CASES = [(2025, 8, 20), (2025, 8, 50), (2025, 8, 77), (2025, 13, 14), (2025, 13, 30), (2026, 12, 3), (2026, 12, 25), (2026, 12, 40), (2026, 6, 40), (2026, 6, 77), (2026, 5, 20), (2026, 5, 45), (2026, 5, 67), (2023, 14, 20), (2023, 14, 50)]


def world(source, target, season, rd, lap):
    """Write the changed archive. Returns the cut in seconds."""
    (target / "tables").mkdir(parents=True)
    for name in ("history", "history.duckdb"):
        (target / name).symlink_to(source / name)
    shutil.copy(source / "quality.json", target)
    shutil.copytree(source / "published", target / "published")
    f = pd.read_parquet(source / "published" / "forecasts.parquet")  # they are made again below, from the changed archive
    f[(f.season != season) | (f["round"] != rd)].to_parquet(target / "published" / "forecasts.parquet", index=False)
    t = {f.stem: pd.read_parquet(f) for f in (source / "tables").iterdir()}  # the large tables are folders with one file for each session
    races = t["races"]
    key = int(races[(races.season == season) & (races["round"] == rd)].session_key.iloc[0])
    res = t["results"]
    here = (res.season == season) & (res["round"] == rd)
    out = res[here & res.status.isin(["Did not start", "Withdrew"])].driver_number
    laps = t["laps"]
    mine = laps.session_key == key
    g = laps[mine].sort_values(["driver_number", "lap_number"]).copy()
    own = g.date_start + pd.to_timedelta(g.lap_duration, unit="s")
    following = g.groupby("driver_number").date_start.shift(-1).where(g.groupby("driver_number").lap_number.shift(-1) == g.lap_number + 1)
    g["over"] = pd.concat([own, following], axis=1).min(axis=1)
    cut = g[(g.lap_number == lap) & ~g.driver_number.isin(out)].over.min() + pd.Timedelta(seconds=30)
    begun = g[(g.date_start <= cut) | (g.date_start.isna() & (g.over <= cut))].copy()
    open_ = ~(begun.over <= cut)
    begun.loc[open_, [c for c in begun if c.startswith(("lap_duration", "duration_sector", "i1_", "i2_", "st_speed"))]] = np.nan
    begun.loc[open_, [c for c in begun if c.startswith("segments")]] = None
    t["laps"] = pd.concat([laps[~mine], begun.drop(columns="over")]).sort_values(["session_key", "driver_number", "lap_number"], ignore_index=True)
    start = {(a, b): s for a, b, s in zip(g.driver_number, g.lap_number, g.date_start)}
    pit_out = {(a, b) for a, b, p in zip(g.driver_number, g.lap_number, g.is_pit_out_lap) if p is not None and p == p and p}
    latest = begun.groupby("driver_number").lap_number.max()
    s = t["stints"]
    keep, sets = s[s.session_key != key], []
    for r in s[s.session_key == key].to_dict("records"):
        car, first = r["driver_number"], r["lap_start"]
        real = next((k for k in (first, first + 1, first - 1) if (car, k) in pit_out), first) if r["stint_number"] > 1 else 1
        at = start.get((car, real))
        if real == 1 or (at is not None and at == at and at <= cut):
            sets.append(dict(r, lap_end=min(r["lap_end"], max(latest.get(car, 1), first)) if r["lap_end"] >= first else r["lap_end"]))
    t["stints"] = pd.concat([keep, pd.DataFrame(sets, columns=s.columns).astype(s.dtypes)], ignore_index=True)
    for name in ("pit", "weather", "race_control", "position", "intervals", "car_data", "location"):
        t[name] = t[name][(t[name].session_key != key) | (t[name].date <= cut)]
    n = t["neutral"]
    n = n[(n.session_key != key) | (n.start <= cut)].copy()
    n.loc[(n.session_key == key) & (n.end > cut), "end"] = pd.NaT
    t["neutral"] = n
    ran = here & ~res.status.isin(["Did not start", "Withdrew"])
    count = int(ran.sum())
    res.loc[ran, "position"] = count + 1 - res.loc[ran, "position"]
    res.loc[ran, "points"] = 0.
    res.loc[ran, "laps"] = lap + 3
    res.loc[ran, "status"], res.loc[ran, "classified"], res.loc[ran, "race_time_ms"] = "Finished", True, np.nan
    later = lambda f: (f.season > season) | ((f.season == season) & (f["round"] > rd))
    dropped = set(races[later(races)].session_key.dropna().astype(int))
    t["results"] = res[~later(res)]
    races.loc[later(races), "session_key"] = pd.NA  # the calendar stays, because it was known
    for name in t:
        if name not in ("sessions", "races") and "session_key" in t[name]:
            t[name] = t[name][~t[name].session_key.isin(dropped)]
    t["standings"] = t["standings"][t["standings"].season < season]
    for name, f in t.items():
        f.to_parquet(target / "tables" / f"{name}.parquet", index=False)
    return key


def ask(season, rd, lap):
    """Everything the server says about one lap. Runs in a process of its own, because the code reads the store path once."""
    from fastapi.testclient import TestClient

    from pitwall import api, live, publish
    from pitwall.features import dataset
    from pitwall.pits import PitModel
    out, k = {}, lap - 1
    with TestClient(api.app, base_url="http://127.0.0.1") as c:
        def get(path, **q):
            r = c.get("/api/v1" + path, params=q)
            return r.json() if r.status_code == 200 else (r.status_code, r.text[:200])
        d = api.race_frames(season, rd)
        for name in ("X", "order", "alive", "cut"):
            out["inputs " + name] = d[name][:lap]
        b = get(f"/races/{season}/{rd}")
        for name in ("order", "gap", "alive", "stops", "tyre_age", "cuts"):
            out["race " + name] = b[name][:lap]
        out["race timeline"] = b["timeline"]["rows"][:lap + 1]
        out["race untimed"] = [u for u in b["untimed"] if u[0] <= lap]
        shown = b["cuts"][k]
        out["race messages"] = [m for m in b["messages"] if m["date"] <= shown]
        out["race weather"] = [m for m in b["weather"] if m["date"] <= shown]
        b["forecast"] = None
        out["stream"] = [{q: v for q, v in m.items() if q != "forecast"} for m in live.story(b)[:lap + 1]]
        if season >= 2025:
            data = [x for x in dataset(rule=api.RULE) if (x["season"], x["round"]) == (season, rd) or x["season"] <= 2024]
            rows = publish.live_rows(data[-1:], stopping=PitModel().fit([x for x in dataset() if x["season"] <= 2024]))
            out["published forecast"] = rows[rows.lap <= lap].drop(columns=["model", "cut_s"]).reset_index(drop=True).to_dict("list")
        if season <= 2024:
            from pitwall.config import load_model
            out["race forecast"] = load_model("race_frozen.pkl")["models"]["GRU"].predict(dict(X=d["X"][:lap], alive=d["alive"][:lap]))["win"]
        p = get(f"/replay/{season}/{rd}")
        out["replay done"], out["replay down"] = p["done"][:lap], p["down"][:lap]
        out["replay pits"] = [[{q: v for q, v in x.items()} for x in car if x["known"] <= lap] for car in p["pits"]]
        out["replay tyres"] = [[x for x in car if x["known"] <= lap] for car in p["tyres"]]
        cars = [q for q, a in zip(d["codes"], d["alive"][k]) if a]
        for q in cars:
            out[f"plan {q}"] = get(f"/plan/{season}/{rd}", lap=lap, code=q)
            out[f"strategy {q}"] = get("/strategy", season=season, rd=rd, lap=lap, code=q)
            if season >= 2025:
                out[f"explain {q}"] = get(f"/races/{season}/{rd}/explain", lap=lap, code=q)
        for q in cars[::7]:
            out[f"simulator {q}"] = get(f"/simulator/{season}/{rd}", lap=lap, code=q)
        a = get(f"/circuit/cars/{season}/{rd}")
        out["circuit cuts"], out["circuit gap"], out["circuit behind"], out["circuit pit"] = (a[n][:lap] for n in ("cuts", "gap", "behind", "pit"))
        if rd > 1:
            out["championship before"] = get("/championship", season=season, after=rd - 1)
        out["before the race"] = get(f"/races/{season}/{rd}/before")
        try:
            out["whole race"] = c.get(f"/api/v1/simulator/whole/{season}/{rd}").json()
        except Exception as e:
            out["whole race"] = repr(e)
    sys.stdout.buffer.write(b"@@@" + pickle.dumps(out))


def differs(a, b, path=""):
    """Paths at which two answers differ. Numbers may differ by one part in a million."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for q in sorted({*a, *b}, key=str) for x in (differs(a[q], b[q], f"{path}/{q}") if q in a and q in b else [(f"{path}/{q}", a.get(q, "absent"), b.get(q, "absent"))])]
    if isinstance(a, np.ndarray):
        a, b = a.tolist(), np.asarray(b).tolist()
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return [(path + "/length", len(a), len(b))]
        return [x for i, (p, q) in enumerate(zip(a, b)) for x in differs(p, q, f"{path}/{i}")]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if a == b or (a != a and b != b) or abs(a - b) <= 1e-6 * max(1, abs(a)) else [(path, a, b)]
    return [] if a == b else [(path, a, b)]


def main(folder, cases):
    source, folder, summary = Path(os.environ["PITWALL_STORE"]), Path(folder), []

    def answers(store, case):
        r = subprocess.run([sys.executable, "-W", "ignore", __file__, "ask", *map(str, case)], capture_output=True, env=dict(os.environ, PITWALL_STORE=str(store), PYTHONPATH=str(ROOT)))
        if b"@@@" not in r.stdout:
            raise RuntimeError(r.stderr.decode()[-3000:])
        return pickle.loads(r.stdout.split(b"@@@", 1)[1])  # noqa: S301 - written by this script a moment ago
    for case in cases:
        target = folder / "_".join(map(str, case))
        world(source, target, *case)
        with duckdb.connect(str(target / "pitwall.duckdb")) as con:
            for f in (target / "tables").glob("*.parquet"):
                con.execute(f'CREATE TABLE "{f.stem}" AS SELECT * FROM read_parquet(?)', [str(f)])
        a, b = answers(source, case), answers(target, case)
        shutil.rmtree(target)
        found = {q: differs(a.get(q), b.get(q)) for q in a}
        bad = {q: v for q, v in found.items() if v}
        print(case, f"{len(a)} answers, {len(bad)} differ", flush=True)
        for q, v in bad.items():
            print("   ", q, len(v), "values, for example", [(p, str(x)[:70], str(y)[:70]) for p, x, y in v[:3]], flush=True)
        summary.append(dict(case=case, answers=len(a), differ={q: [(p, str(x)[:200], str(y)[:200]) for p, x, y in v[:12]] for q, v in bad.items()}))
    (folder / "future.json").write_text(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    if sys.argv[1] == "ask":
        sys.path.insert(0, str(ROOT))
        ask(*map(int, sys.argv[2:]))
    else:
        n = list(map(int, sys.argv[2:]))
        main(sys.argv[1], [tuple(n[i:i + 3]) for i in range(0, len(n), 3)] or CASES)
