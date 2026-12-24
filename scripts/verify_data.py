"""Check everything the archive holds: every raw file, the database made from it, and all races.

python scripts/verify_data.py             exit code 1 when something is wrong that nobody has looked at yet
python scripts/verify_data.py --quick     without opening the raw files
python scripts/verify_data.py --write     also renew reports/coverage_v7.json and docs/TELEMETRY_COVERAGE_REPORT.md

It only reads the data. Known peculiarities of the feeds stand with their reason in pitwall/telemetry/checks.py and are listed every time.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pitwall.config import LOCAL, RAW, REPORTS, STORE  # noqa: E402
from pitwall.telemetry import checks, coverage, plan  # noqa: E402
from pitwall.telemetry import raw as archive  # noqa: E402

MONACO = ((2023, 6), (2024, 8), (2025, 8), (2026, 6))
STAGES = []


def say(ok, text):
    print(("ok     " if ok else "WRONG  ") + text, flush=True)
    STAGES.append((bool(ok), text))
    return bool(ok)


def raw_files():
    """Every stored answer against its own record: hash, size, form, folder name and history."""
    damaged, size, count, corrupt, foreign, newest = [], Counter(), Counter(), set(), Counter(), ""
    for i in archive.items(RAW):
        newest = max(newest, i.record.get("retrieved_utc", ""))
        name = i.endpoint if i.source == "open" else "jolpica " + i.endpoint
        count[name] += 1
        size[name] += i.record.get("bytes", 0)
        if error := archive.problem(i):
            damaged.append(f"{i.record.get('url')}: {error}")
            corrupt.add((i.endpoint, i.session))
        elif host := archive.foreign(i):
            foreign[host] += 1
    n = sum(count.values())
    say(n and not damaged, f"{n - len(damaged)} of {n} raw answers match their SHA-256, size and history, {sum(size.values()) / 1e6:.0f} MB as sent")
    for d in damaged[:20]:
        print("       " + d)
    if foreign:
        say(False, f"{sum(foreign.values())} answers did not come from a provider but from {', '.join(foreign)}")
    return dict(answers=n, bytes=sum(size.values()), newest=newest, damaged=damaged, by_endpoint={k: dict(answers=count[k], bytes=size[k]) for k in sorted(count)}), corrupt


def derived_files():
    """local/views repeats raw answers in another layout. Shown once, so that nobody counts them twice."""
    folder = LOCAL / "views"
    if not folder.exists():
        return None
    same, other = 0, []
    whole = {(i.session or i.query.get("year"), i.endpoint): i for i in archive.items(RAW) if i.source == "open" and not i.window}
    parts = {(i.session, i.endpoint, i.driver): i for i in archive.items(RAW) if i.source == "open" and i.window}
    pages = defaultdict(list)
    for i in archive.items(RAW):
        if i.source == "jol":
            pages[i.path.split("/f1/")[1].strip("/")].append((int(i.query["offset"]), i))
    for f in sorted(folder.glob("*/*/**/*.json")):
        data, key = json.loads(f.read_text(encoding="utf8")), f.relative_to(folder).parts
        if key[0] == "jol":
            twin = [json.loads(i.body())["MRData"] for _, i in sorted(pages.get("/".join(key[1:])[:-5], []), key=lambda x: x[0])]
        else:
            name = f.stem.split("_")
            i = whole.get((int(key[1]) if (int(key[1]), f.stem) in whole else key[1], f.stem)) or (parts.get((int(key[1]), "_".join(name[:-3]), int(name[-3]))) if len(name) > 3 else None)
            twin = json.loads(i.body()) if i else None
        if twin == data:
            same += 1
        else:
            other.append("/".join(key))
    say(not other, f"{same} of {same + len(other)} files in local/views repeat a raw answer exactly, so they are not counted" + (f". Different: {other[:5]}" if other else ""))
    return dict(files=same + len(other), copies=same)


def season_tables(q):
    """local/seasons holds winners and standings that were made from the same official answers."""
    import csv
    folder, wrong, n = LOCAL / "seasons", [], 0
    for f in sorted(folder.glob("*.csv")) if folder.exists() else ():
        year, kind = f.stem.split("_")
        rows = list(csv.DictReader(f.open(encoding="utf-8-sig")))
        if kind == "results":
            true = q('SELECT "round", code, laps FROM results WHERE season = ? AND position = 1 ORDER BY 1', int(year))
            same = [(int(r["Round"]), r["Winner"], int(r["Laps"])) for r in rows] == list(true.itertuples(index=False, name=None))
        else:
            true = q("SELECT position, points, wins FROM standings WHERE season = ? AND kind = ? ORDER BY 1", int(year), kind.removesuffix("standings").removesuffix("s"))
            same = [(int(r["Position"]), float(r["Points"]), int(r["Wins"])) for r in rows] == list(true.itertuples(index=False, name=None))
        n += 1
        wrong += [] if same else [f.name]
    if n:
        say(not wrong, f"{n - len(wrong)} of {n} tables in local/seasons repeat the official results and standings, so they are not counted" + (f". Different: {wrong}" if wrong else ""))


def database(q):
    """The database against the raw folder: the same answers, and every row accounted for."""
    built = {r.url: r.sha256 for r in q("SELECT url, sha256 FROM manifest").itertuples()}
    now = {i.record["url"]: i.record["sha256"] for i in archive.items(RAW)}
    gone, new = set(built.items()) - set(now.items()), set(now.items()) - set(built.items())
    say(not gone, f"the database was built from {len(built)} answers" + (f", {len(gone)} of them are no longer in the raw folder" if gone else ", all still in the raw folder"))
    if new:
        print(f"       {len(new)} answers are newer than the database. Run: python -m pitwall.etl")
    issues = json.loads((STORE / "quality.json").read_text(encoding="utf8"))["issues"]
    rows = {}
    for e in coverage.ENDPOINTS:
        sent = int(q("SELECT coalesce(sum(records), 0) n FROM manifest WHERE source = 'open' AND endpoint = ?", e).n[0])
        stored = int(q(f'SELECT count(*) n FROM "{e}"').n[0]) + (int(q(f'SELECT count(*) n FROM "other_{e}"').n[0]) if coverage.has(q, "other_" + e) else 0)
        mine = [i for i in issues if i["table"] == e]
        double, after, filled = (sum(i["rows"] for i in mine if text in i["check"]) for text in ("duplicate key", "after the chequered flag", "absent from OpenF1"))
        rows[e] = dict(sent=sent, stored=stored, duplicates=double, after_the_flag=after, from_jolpica=filled)
    bad = [e for e, r in rows.items() if r["sent"] - r["duplicates"] - r["after_the_flag"] + r["from_jolpica"] != r["stored"]]
    say(not bad, f"every one of {sum(r['stored'] for r in rows.values()):,} rows is accounted for: {sum(r['sent'] for r in rows.values()):,} sent, {sum(r['duplicates'] for r in rows.values())} doubles and "
        f"{sum(r['after_the_flag'] for r in rows.values())} laps after the flag dropped, {sum(r['from_jolpica'] for r in rows.values())} laps filled from Jolpica" + (f". Not for: {', '.join(bad)}" if bad else ""))
    return rows


def races(q):
    out = checks.every_race(q)
    found = [f for r in out.values() for f in r.found]
    level = Counter(f["level"] for f in found)
    say(not level["problem"], f"{len(out)} races, {len(checks.CHECKS)} checks: {level['problem']} new problems, {level['known']} known exceptions, {level['note']} notes about the feeds")
    for f in sorted(found, key=lambda f: (["problem", "known", "note"].index(f["level"]), list(checks.CHECKS).index(f["check"]))):
        if f["level"] != "note":
            print(f"       {f['level']:<8}{f['season']} round {f['round']:>2} {f['race']}, {f['check']}: {f['detail']}")
    notes = defaultdict(list)
    for f in found:
        if f["level"] == "note":
            notes[f["check"]].append(f)
    for c, fs in notes.items():
        print(f"       note    {c}: {sum(f['count'] for f in fs)} in {len(fs)} races, most in " + ", ".join(f"{f['season']}/{f['round']} ({f['count']})" for f in sorted(fs, key=lambda f: -f["count"])[:4]))
    return out, found


def benchmark(out, q):
    """The races the software is tested on, in detail: Monaco, the shortest and the longest."""
    length = q('SELECT r.season, r."round", r.race, max(x.laps) laps, max(x.race_time_ms) FILTER (x.position = 1) / 60000 AS minutes FROM races r JOIN results x USING (season, "round") GROUP BY ALL')
    key = lambda r: (int(r.season), int(r["round"]))
    chosen = {"Monaco": MONACO, "shortest, 44 laps": [key(r) for _, r in length[length.laps == length.laps.min()].sort_values("season").iterrows()], "longest by the clock": [key(length.loc[length.minutes.idxmax()])],
              "shortest by the clock": [key(length.loc[length.minutes.idxmin()])]}
    rows = []
    for why, keys in chosen.items():
        for k in keys:
            if k not in out:
                continue
            r, x = out[k], length[(length.season == k[0]) & (length["round"] == k[1])].iloc[0]
            c = r.compared
            rows.append(dict(season=k[0], round=k[1], race=x.race, why=why, laps=int(x.laps), minutes=round(float(x.minutes), 1), **c, exceptions=[f for f in r.found if f["level"] != "note"], notes=[f for f in r.found if f["level"] == "note"]))
            print(f"       {why}: {k[0]} {x.race}, {int(x.laps)} laps in {x.minutes:.0f} min. {c['laps stored']} laps stored, {c['steps']} steps and {c['sector sums']} sector sums compared, "
                  f"{'winning time ' + str(c['winning time error']) + ' s off' if 'winning time error' in c else 'no lap 1 time to compare the winning time with'}, "
                  f"{c['gaps at the flag']} gaps at the flag agree, penalties {c['penalties'] or 'none'}, retired {c['retired'] or 'nobody'}, red flags {', '.join(c['red flags']) or 'none recorded'}")
    return rows


def restart(q):
    r = checks.restart_2024(q)
    fits = r["lap_1_times_in_openf1"] == 0 and r["same_stamp"] and r["restarted"] == 16
    say(fits, f"Monaco 2024 restart: OpenF1 stamps lap 1 of all {r['cars']} cars with {r['stamp_of_lap_1'][11:23]} UTC, {r['stamp_too_late_s']:.0f} s after lights out at {r['lights_out'][11:23]}")
    print(f"       Worked out, not measured: lights out, and lap 1 of the leader with {r['lap_1_of_the_leader_s']} s including the stoppage, from the official time minus laps 2 to 78.")
    print(f"       A lap 1 taken from the stamps would last {r['false_lap_1_s'][0]} to {r['false_lap_1_s'][1]} s, which is false. Out on lap 1: {', '.join(r['out_on_lap_1'])}.")
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    db = STORE / "pitwall.duckdb"
    if not db.exists():
        raise SystemExit("There is no race database yet. Run SETUP.cmd first.")
    q = coverage.reader(db)
    files, corrupt = (None, set()) if a.quick else raw_files()
    copies = None if a.quick else derived_files()
    season_tables(q)
    rows = database(q) if RAW.exists() else None
    out, found = races(q)
    bench = benchmark(out, q)
    late = restart(q) if (2024, 8) in out else None
    matrix = coverage.matrix(q, corrupt)
    states = Counter(s["state"] for r in matrix for s in r["endpoints"].values())
    print(f"       {len(matrix)} sessions x {len(coverage.ENDPOINTS)} kinds of data: " + ", ".join(f"{n} {s.replace('_', ' ')}" for s, n in states.most_common()))
    if a.write:
        write(files, copies, rows, out, found, bench, late, matrix, q)
    bad = sum(not ok for ok, _ in STAGES)
    print("\nEverything is in order." if not bad else f"\n{bad} checks failed.")
    return 1 if bad else 0


def write(files, copies, rows, out, found, bench, late, matrix, q):
    laps, cars = coverage.telemetry(q)
    code = {(int(r.session_key), int(r.driver_number)): r.code for r in q('SELECT r.session_key, x.driver_number, x.code FROM races r JOIN results x USING (season, "round") WHERE r.session_key IS NOT NULL').itertuples()}
    high = []
    for (k, d), g in laps.groupby(["session_key", "driver_number"]) if len(laps) else ():
        g, own = g[g.seconds.notna()], cars[(cars.session_key == k) & (cars.driver_number == d)]
        total = g.seconds.sum()
        high.append(dict(session_key=int(k), code=code.get((int(k), int(d))), laps=len(g), complete=int(((g.car_data_hole == 0) & (g.location_hole == 0)).sum()), some=int(((g.car_data_samples > 0) & (g.car_data_hole > 0)).sum()),
                         time_share=round(float((g.seconds * g.car_data_share).sum() / total), 4) if total else 0., channels={c: round(float((g.seconds * g[c]).sum() / total), 4) if total else 0. for f in coverage.FEEDS.values() for c in f},
                         samples={x.endpoint: int(x.samples) for x in own.itertuples()}, after_stop=int(own["after"].sum())))
    per_car = q("""SELECT r.season, r."round", x.code, x.laps, count(DISTINCT l.lap_number) FILTER (l.lap_number <= x.laps) stored FROM races r JOIN results x USING (season, "round") LEFT JOIN laps l ON l.session_key = r.session_key AND l.driver_number = x.driver_number
                   GROUP BY ALL ORDER BY 1, 2, 3""")
    short = lambda e: [e["state"], e["have"], e["need"], e["note"]]
    body = dict(kind="measured", made_by="scripts/verify_data.py --write", rule="Missing is the default and is not written out. A race counts as complete only when its content agrees with the official result.", states=coverage.STATES, endpoints=list(coverage.ENDPOINTS),
                raw=files, copies_in_views=copies, rows=rows, summary=coverage.summary(matrix), totals=dict(Counter(s["state"] for r in matrix for s in r["endpoints"].values())),
                sessions=[dict(season=r["season"], round=r["round"], meeting=r["meeting"], session=r["session"], session_key=r["session_key"], start=r["start"], **({"endpoints": e} if (e := {k: short(v) for k, v in r["endpoints"].items() if v["state"] != "missing"}) else {})) for r in matrix],
                laps_per_driver={f"{s}/{r}": {x.code: [int(x.laps), int(x.stored)] for x in g.itertuples()} for (s, r), g in per_car.groupby(["season", "round"])},
                telemetry=high, telemetry_length=[dict(season=k[0], round=k[1], laps=r.compared["telemetry laps"], **{"telemetry length error": r.compared["telemetry length error"]}) for k, r in out.items() if "telemetry laps" in r.compared],
                compared=dict(gaps=sum(r.compared["gaps at the flag"] for r in out.values()) - (wrong := sum(f["count"] for f in found if f["check"] == "order at the flag" and f["level"] != "note")), gaps_wrong=wrong, penalties=sum(len(r.compared["penalties"]) for r in out.values()),
                              steps=sum(r.compared["steps"] for r in out.values()), sector_sums=sum(r.compared["sector sums"] for r in out.values()),
                              winner=[round(float(v), 3) for v in np.percentile([r.compared["winning time error"] for k, r in out.items() if "winning time error" in r.compared and ("winning time", *k) not in checks.KNOWN], [0, 50, 100])]),
                checks=checks.CHECKS, exceptions=found, benchmark=bench, monaco_2024_restart=late)
    (REPORTS / "coverage_v7.json").write_text(json.dumps(body, indent=None, separators=(",", ":"), ensure_ascii=False).replace('{"season"', '\n{"season"') + "\n", encoding="utf8")
    from coverage_report import text
    (ROOT / "docs" / "TELEMETRY_COVERAGE_REPORT.md").write_text(text(body, plan, STORE, RAW), encoding="utf8")
    print("       written: reports/coverage_v7.json and docs/TELEMETRY_COVERAGE_REPORT.md")


if __name__ == "__main__":
    sys.exit(main())
