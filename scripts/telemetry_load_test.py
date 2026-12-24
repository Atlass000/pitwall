"""Can the database take whole races of car telemetry? Measured with SYNTHETIC samples at the rates of the real feed, 3.75 and 3.9 a second.

python scripts/telemetry_load_test.py <empty folder> [--laps 78] [--cars 20] [--races 1]

It writes a raw archive like the collector does, runs the ETL in a process of its own and reports time, peak memory and size. Then it checks the
stored samples against the generated ones and times the pages' requests. Every number in the folder is made up. Nothing comes from a provider.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ["PITWALL_TEST_SERVER"] = "http://127.0.0.1:1"  # marks every answer as test data
from fake_provider import World  # noqa: E402

from pitwall.telemetry import plan  # noqa: E402
from pitwall.telemetry import raw as archive  # noqa: E402

BUILD = """
import json, resource, sys, time
from pathlib import Path
from pitwall import etl
begin = time.perf_counter()
report = etl.build(Path(sys.argv[1]) / "raw", Path(sys.argv[1]) / "store")
print("JSON" + json.dumps(dict(seconds=round(time.perf_counter() - begin, 1), peak_mb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024), rows={k: report["rows"][k] for k in ("car_data", "location")}, reused=report["sessions_reused"])))
"""
PAGES = """
import json, resource, sys, time
from fastapi.testclient import TestClient
from pitwall.api import app
out = {}
with TestClient(app) as c:
    last = int(sys.argv[2])
    code = c.get("/api/v1/telemetry/2025/1").json()["drivers"][0]["code"]
    for name, path in dict(coverage="/coverage", weekend="/coverage/2025/1", laps_of_the_race="/telemetry/2025/1", list_of_laps="/telemetry", first_lap=f"/telemetry/2025/1/{code}/1", last_lap=f"/telemetry/2025/1/{code}/{last}").items():
        times = []
        for _ in range(6):
            begin = time.perf_counter()
            r = c.get("/api/v1" + path)
            times.append(1000 * (time.perf_counter() - begin))
            assert r.status_code == 200, (path, r.text)
        out[name] = dict(first_ms=round(times[0]), then_ms=round(sorted(times[1:])[2]), kb=round(len(r.content) / 1000))
    d = c.get(f"/api/v1/telemetry/2025/1/{code}/{last}").json()
    out["last_lap_complete"], out["last_lap_length_m"] = d["complete"], d["length"]
print("JSON" + json.dumps(out | dict(peak_mb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024))))
"""


def run(code, folder, *args):
    env = dict(os.environ, PITWALL_LOCAL=str(folder), PITWALL_STORE=str(folder / "store"), PYTHONWARNINGS="ignore", PYTHONPATH=str(ROOT))
    r = subprocess.run([sys.executable, "-c", code, str(folder), *map(str, args)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=3000)  # noqa: S603 - our own code
    if r.returncode:
        raise SystemExit(r.stderr[-3000:])
    return json.loads(r.stdout.split("JSON", 1)[1])


def size(folder, pattern):
    return round(sum(f.stat().st_size for f in folder.glob(pattern)) / 1e6, 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--laps", type=int, default=78)
    ap.add_argument("--cars", type=int, default=20)
    ap.add_argument("--races", type=int, default=1)
    a = ap.parse_args()
    if a.folder.exists() and any(a.folder.iterdir()):
        raise SystemExit("The folder is not empty")
    raw = a.folder / "raw"
    w, begin, sent = World(laps=a.laps, cars=a.cars, races=a.races, seconds=75.), time.perf_counter(), 0
    put = lambda source, path, params, data, n: archive.save(raw, source, archive.link(source, path, params), json.dumps(data).encode(), records=n)
    put("open", "sessions", dict(year=2025), w.sessions(2025), 1)
    total = a.races * a.cars
    for offset in range(0, total, 100):
        put("jol", "2025/results/", dict(limit=100, offset=offset), w.jolpica("2025/results/", 100, offset), total)
    for rd in range(1, a.races + 1):
        key = 9000 + rd
        for name in ("drivers", "laps", "stints", "pit", "weather", "race_control", "position", "intervals"):
            data = getattr(w, name)(key)
            put("open", name, dict(session_key=key), data, len(data))
        for car in range(1, a.cars + 1):
            for low, high in plan.cut(60 * ((w.lights(rd) - plan.BEFORE) // 60), 60 * ((w.finish(rd) + 240) // 60), 30):
                for name in ("car_data", "location"):
                    data = w.samples(name, key, car, low, high)
                    if data:
                        sent += put("open", name, {"session_key": key, "driver_number": car, "date>": archive.stamp(low), "date<": archive.stamp(high)}, data, len(data))["bytes"]
        print(f"race {rd} of {a.races} written", flush=True)
    out = dict(what="SYNTHETIC telemetry", laps=a.laps, cars=a.cars, races=a.races, generated_s=round(time.perf_counter() - begin, 1), sent_mb=round(sent / 1e6, 1), raw_mb=size(raw, "open/*/*.json.gz"))
    out["first_build"] = run(BUILD, a.folder)
    out["second_build"] = run(BUILD, a.folder)
    tables = a.folder / "store" / "tables"
    out |= dict(parquet_mb={n: size(tables / n, "*.parquet") for n in ("car_data", "location")}, database_mb=size(a.folder / "store", "pitwall.duckdb"))
    # Every sample of three cars, compared with the generator.
    import numpy as np
    import pandas as pd
    checked = 0
    for car in sorted({1, a.cars // 2, a.cars}):
        for name, columns in (("car_data", ["speed", "rpm", "n_gear", "throttle", "brake"]), ("location", ["x", "y", "z"])):
            got = pd.read_parquet(tables / name / "9001.parquet", filters=[("driver_number", "==", car)])
            want = pd.DataFrame(w.samples(name, 9001, car, got.date.min().timestamp() - .001, got.date.max().timestamp() + .001))
            if len(got) != len(want) or not np.array_equal(got[columns].to_numpy(float), want[columns].to_numpy(float)):
                raise SystemExit(f"{name} of car {car} differs from what was generated")
            checked += len(got)
    out["samples_checked"] = checked
    out["pages"] = run(PAGES, a.folder, a.laps)
    print(json.dumps(out, indent=1))
    (a.folder / "load_test.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
