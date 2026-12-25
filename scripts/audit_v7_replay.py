"""Audit: replay whole races through a running server with an own client, lap 0 to the flag and back.

    PITWALL_STORE=... PITWALL_PORT=8783 python -m pitwall.api &
    python scripts/audit_v7_replay.py http://127.0.0.1:8783 real        Monaco 2023 to 2026 and four other races, checked against Jolpica and F1DB records in the store
    python scripts/audit_v7_replay.py http://127.0.0.1:8783 synthetic   the made-up races of 90, 100, 150, 44 and 51 of 78 laps
"""
import json
import os
import sys
import time
import unicodedata
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

STORE = Path(os.environ["PITWALL_STORE"])
BAD = []


def check(ok, what):
    if not ok:
        BAD.append(what)
        print("   FAULT", what, flush=True)


def stream(base, s, r):
    """The race as the socket tells it, at the highest speed."""
    import asyncio

    import websockets

    async def go():
        out = []
        async with websockets.connect(f"{base.replace('http', 'ws')}/api/v1/live/{s}/{r}?speed=10000", max_size=None) as ws:
            async for m in ws:
                out.append(json.loads(m))
        return out
    return asyncio.run(go())


def race(c, base, s, r, official, history):
    begin = time.time()
    get = lambda path, **q: c.get(f"/api/v1{path}", params=q)
    body = get(f"/races/{s}/{r}").json()
    rows, f, codes = body["timeline"]["rows"], body["forecast"], body["codes"]
    name, ran = f"{s} round {r}", int(official.laps.max())
    check([x["lap"] for x in rows] == list(range(ran + 1)), f"{name}: rows do not run from 0 to {ran}")
    check(rows[-1]["state"] == "FINISHED" and rows[-1]["laps_to_go"] == 0 and not rows[-1]["forecast"], f"{name}: no flag at the end")
    check(all(x["state"] not in ("FINISHED", "CLASSIFIED") and x["laps_to_go"] >= 1 for x in rows[:-1]), f"{name}: finished before the flag")
    check(all(x["distance"] - x["lap"] == x["laps_to_go"] for x in rows[:-1]), f"{name}: laps to go do not add up")
    words = json.dumps({k: v for k, v in body.items() if k != "messages"})
    check(not any(k in words for k in ('"points": [{', '"classified"', '"status"', '"winner"')), f"{name}: result words in the race answer")
    n = len(body["cuts"])
    check(n == ran - 1 == len(body["order"]) == len(body["gap"]) == len(body["alive"]), f"{name}: {n} pictures for {ran} laps")
    check(all(b > a for a, b in zip(body["cuts"], body["cuts"][1:])), f"{name}: time runs backwards")
    order, alive = np.array(body["order"]), np.array(body["alive"])
    check(all(sorted(o) == list(range(1, len(codes) + 1)) for o in order.tolist()), f"{name}: places are not a permutation")
    if f:
        win, pod, pts, pit, base_ = (np.array(f[k], float) for k in ("win", "podium", "points", "pit", "baseline_win"))
        run = alive.sum(1)
        check(np.abs(win.sum(1) - 1).max() < 2e-3 and np.abs(base_.sum(1) - 1).max() < 2e-3, f"{name}: win chances add up to {win.sum(1).min():.4f}..{win.sum(1).max():.4f}")
        check(np.abs(pod.sum(1) - np.minimum(3, run)).max() < 3e-3 and np.abs(pts.sum(1) - np.minimum(10, run)).max() < 3e-3, f"{name}: podium or top ten chances do not add up")
        check((win <= pod + 2e-4).all() and (pod <= pts + 2e-4).all(), f"{name}: win > podium or podium > top ten")
        check(((np.stack([win, pod, pts, pit]) >= 0) & (np.stack([win, pod, pts, pit]) <= 1)).all() and (win[~alive] == 0).all(), f"{name}: chance outside 0 to 1, or for a car that is out")
        check(len(win) == n, f"{name}: number of forecasts")
    # The result, asked for at the flag only, against Jolpica and F1DB.
    res = get(f"/races/{s}/{r}/result").json()
    got = pd.DataFrame(res["results"]).set_index("code")
    want = official.set_index("code")
    for k in ("position", "points", "laps", "status", "classified", "grid"):
        check((got[k] == want[k].reindex(got.index)).all(), f"{name}: {k} differs from the record")
    check(len(got) == len(want) and res["distance"] == ran, f"{name}: rows of the result")
    if history is not None and len(history):
        h = history.dropna(subset=["position_number"]).sort_values("position_number")
        plain = lambda t: unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower().replace(" ", "-").removesuffix("-jr")
        mine = [plain(x) for x in got[got.classified].sort_values("position").driver]
        his = [x.removesuffix("-jr") for x in h.driver_id]
        check([x.split("-")[-1] for x in mine] == [x.split("-")[-1] for x in his], f"{name}: order differs from F1DB: {[(a, b) for a, b in zip(mine, his) if a.split('-')[-1] != b.split('-')[-1]][:3]} {len(mine)} against {len(his)}")
        gone = set(history[history.position_number.isna()].driver_id)
        check(len(gone) == int((~got.classified).sum()), f"{name}: {len(gone)} unclassified in F1DB, {int((~got.classified).sum())} here")
    # Cars that ran the whole distance on the lead lap stand last in the order they crossed the line, unless a penalty moved them.
    # Every lap forward and back through the endpoints that answer per lap.
    live = {k: [codes[i] for i in np.flatnonzero(alive[k - 1])] for k in range(1, ran)}
    first = {}
    for k in [*range(1, ran), *range(ran - 1, 0, -1)]:
        code = live[k][k % len(live[k])]
        for path, q in ((f"/plan/{s}/{r}", {}), (f"/races/{s}/{r}/explain", {}), (f"/simulator/{s}/{r}", {}) if k % 6 == 0 or k > ran - 3 else (None, {})):
            if path is None:
                continue
            a = get(path, lap=k, code=code, **q)
            allowed = {200} | ({409, 422} if "explain" in path else set())
            check(a.status_code in allowed, f"{name} lap {k} {code}: {path} gives {a.status_code} {a.text[:80]}")
            if a.status_code == 200:
                j = a.json()
                if "plan/" in path:
                    p = [x["chance"] for x in j["forecast"]["within"]]
                    check(j["laps_to_go"] == rows[k]["laps_to_go"] and p == sorted(p) and all(0 <= x <= 1 for x in p), f"{name} lap {k}: stop chances {p}")
                    check(j["laps_to_go"] > 1 or max(p) == 0, f"{name} lap {k}: a stop on the last lap")
                    for plan in j["advice"].get("plans") or []:
                        check(all(k <= x["lap"] < rows[k]["distance"] for x in plan["stops"]), f"{name} lap {k}: planned stop outside the race")
                if "simulator" in path:
                    check(j["total"] == rows[k]["distance"] and j["laps_to_go"] == rows[k]["laps_to_go"], f"{name} lap {k}: simulator length")
                    check(all(abs(sum(p["places"]) - j["draws"]) == 0 and p["win"] <= p["podium"] <= p["points"] for p in j["plans"]), f"{name} lap {k}: simulated places")
                same = json.dumps(j, sort_keys=True)
                check(first.setdefault((path, k), same) == same, f"{name} lap {k}: {path} answers differently on the way back")
    any_car = live[ran - 1][0]
    for path in (f"/plan/{s}/{r}", f"/races/{s}/{r}/explain", f"/simulator/{s}/{r}"):
        for k in (0, ran, ran + 1, -1, 10 ** 9):
            a = get(path, lap=k, code=any_car)
            check(a.status_code in (404, 409, 422), f"{name}: {path} lap {k} gives {a.status_code}")
    m = stream(base, s, r)
    check([x["seq"] for x in m] == [*range(ran + 1)], f"{name}: the stream sends {len(m)} messages")
    check(m[-1]["type"] == "flag" and all(x["type"] != "flag" for x in m[:-1]) and "order" not in m[-1], f"{name}: the stream ends without a flag, or tells the order")
    check(all(x["order"] == body["order"][x["lap"] - 1] for x in m[1:-1]), f"{name}: the stream disagrees with the race")
    replay = get(f"/replay/{s}/{r}").json()
    done = np.array(replay["done"])
    check((np.diff(done, axis=0) >= 0).all() and (done.max(1) == np.arange(1, ran)).all(), f"{name}: completed laps")
    cars = get(f"/circuit/cars/{s}/{r}").json()
    check(len(cars["cuts"]) == ran and len(cars["behind"]) == ran, f"{name}: circuit has {len(cars['cuts'])} of {ran} laps")
    print(f"{name}: {ran} laps, {len(codes)} cars, {int((~got.classified).sum())} not classified, {time.time() - begin:.0f} s", flush=True)


def fuzz(c, season, rd):
    """Strange values must be refused in plain words, never answered with an internal error."""
    seen = {}
    laps = ["-1", "0", "1", "77", "78", "79", "999999999999999999999999", "1e3", "NaN", "", "1.5", "٧", "0x10", "null", "77;DROP TABLE laps", "%00"]
    seasons = [str(season), "0", "-1", "1949", "2022", "2027", "99999999999999999999", "abc", "2025.0", "NaN"]
    codes = ["VER", "ver", "XXX", "", "VER,NOR", "../..", "VÉR", "V" * 5000, "'; --", "\x00"]
    for s in seasons:
        for r in (str(rd), "0", "-3", "41", "99999999999", "x", "8/../9", "%2e%2e%2f"):
            for path in (f"/races/{s}/{r}", f"/races/{s}/{r}/result", f"/races/{s}/{r}/before", f"/replay/{s}/{r}", f"/circuit/cars/{s}/{r}", f"/history/races/{s}/{r}", f"/history/title/{s}/{r}", f"/coverage/{s}/{r}", f"/telemetry/{s}/{r}"):
                a = c.get("/api/v1" + path)
                seen[a.status_code] = seen.get(a.status_code, 0) + 1
                check(a.status_code < 500 or a.status_code == 503, f"{path}: {a.status_code}")
    for k in laps:
        for code in codes:
            for path in (f"/plan/{season}/{rd}", f"/simulator/{season}/{rd}", f"/races/{season}/{rd}/explain", "/strategy", f"/races/{season}/{rd}/laps"):
                q = dict(lap=k, code=code, codes=code, season=season, rd=rd)
                a = c.get("/api/v1" + path, params=q)
                seen[a.status_code] = seen.get(a.status_code, 0) + 1
                check(a.status_code < 500 or a.status_code == 503, f"{path} lap={k!r} code={code[:10]!r}: {a.status_code} {a.text[:60]}")
                check("Traceback" not in a.text and "/home/" not in a.text and "pitwall/" not in a.text, f"{path}: internal text")
    for stops in ("77", "78", "1,2,3", ",", "50," * 90, "9999", "0", "-5", "50,50", "a"):
        a = c.get(f"/api/v1/simulator/{season}/{rd}", params=dict(lap=40, code="VER", stops=stops))
        seen[a.status_code] = seen.get(a.status_code, 0) + 1
        check(a.status_code in (200, 404, 422), f"simulator stops={stops[:12]}: {a.status_code}")
    for path in ("/../../etc/passwd", "/%2e%2e/%2e%2e/pyproject.toml", "/demo/../pitwall/api.py", "/demo/%2e%2e%2fpyproject.toml", "/assets/..%2f..%2f..%2fpyproject.toml", "/api/v1/export/laps.csv/../../x", "/api/v1/circuit/shape/..%2f..", "/demo//etc/passwd", "/..%5c..%5cpyproject.toml"):
        a = c.get(path)
        check(a.status_code in (400, 404, 405, 422) or "<!doctype html" in a.text[:200].lower(), f"path {path}: {a.status_code}")
        check("root:" not in a.text and "[project]" not in a.text, f"path {path} leaks a file")
    print("fuzz:", seen, flush=True)


def main(base, kind):
    results, races = (pd.read_parquet(STORE / "tables" / f"{n}.parquet") for n in ("results", "races"))
    history = pd.read_parquet(STORE / "history" / "results.parquet") if kind == "real" else None
    cases = [(2023, 6), (2024, 8), (2025, 8), (2026, 6), (2026, 12), (2023, 14), (2024, 21), (2026, 5), (2023, 18), (2024, 14)] if kind == "real" else [(int(a), int(b)) for a, b in zip(races.season, races["round"])]
    with httpx.Client(base_url=base, timeout=180, trust_env=False) as c:
        for s, r in cases:
            o = results[(results.season == s) & (results["round"] == r)]
            race(c, base, s, r, o, None if history is None else history[(history.year == s) & (history["round"] == r)])
        fuzz(c, *cases[2 if kind == "real" else 0])
    print(len(BAD), "faults")


if __name__ == "__main__":
    main(*sys.argv[1:])
