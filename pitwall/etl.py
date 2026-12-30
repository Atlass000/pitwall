"""Raw provider cache -> validated Parquet tables -> DuckDB.

Reads only the hash-addressed cache written by collect.py / pitwall.collector. Every file is
re-hashed before use. Run: python -m pitwall.etl

Live gaps, car telemetry and positions are written one session at a time (telemetry/partition.py), because a season of them does not fit
in memory. Sessions that are not Grands Prix go to tables of their own, `other_laps` and so on, so that no race study picks them up.
"""
import json
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .config import BUILD, LOCAL, RAW, STORE, tables_current
from .telemetry import coverage as measured
from .telemetry import partition
from .telemetry import raw as archive
from .telemetry.partition import HIGH
from .telemetry.schema import KEYS, LIMITS, arrow, clean  # noqa: F401 - the rules are used through this module too

OPEN_TABLES = ("drivers", "laps", "stints", "pit", "weather", "race_control", "position",
               "intervals", "car_data", "location")


def read_cache(raw=RAW):
    """Yield (source, endpoint path, query, record, parsed json). Raises on a corrupt file."""
    for item in archive.items(raw):
        yield item.source, item.path, parse_qs(urlsplit(item.record["url"]).query), item.record, json.loads(item.body())


def seconds(text):
    if not text:
        return np.nan
    total = 0.0
    for part in str(text).split(":"):
        total = total * 60 + float(part)
    return total


def classification(pages):
    rows = {}
    for page in pages:
        for race in page["RaceTable"]["Races"]:
            for r in race["Results"]:
                key = (int(race["season"]), int(race["round"]), r["Driver"]["driverId"])
                rows[key] = dict(
                    season=key[0], round=key[1], race=race["raceName"], date=race["date"],
                    circuit=race["Circuit"]["circuitId"], circuit_name=race["Circuit"]["circuitName"],
                    lat=float(race["Circuit"]["Location"]["lat"]), lon=float(race["Circuit"]["Location"]["long"]),
                    driver_id=key[2], code=r["Driver"].get("code"), driver_number=int(r["number"]),
                    driver=r["Driver"]["givenName"] + " " + r["Driver"]["familyName"],
                    constructor_id=r["Constructor"]["constructorId"], constructor=r["Constructor"]["name"],
                    grid=int(r["grid"]), position=int(r["position"]), classified=r["positionText"].isdigit() and r["status"] != "Disqualified",
                    points=float(r["points"]), laps=int(r["laps"]), status=r["status"],
                    race_time_ms=float(r["Time"]["millis"]) if r.get("Time", {}).get("millis") else np.nan)
    return pd.DataFrame(rows.values()).sort_values(["season", "round", "position"], ignore_index=True)


def patch_laps(laps, jol, results, races, pit, issues):
    """Drop post-flag cooldown laps, then fill missing race laps from Jolpica lap times.

    Patched start times are reconstructed from the session's own timed laps: a common race start plus
    each driver's cumulative lap times. Rows carry source='jolpica'.
    """
    laps["source"] = "openf1"
    key = races.dropna(subset=["session_key"])[["session_key", "season", "round"]].astype({"session_key": "int64"})
    winner = results[results.position == 1][["season", "round", "laps"]].rename(columns={"laps": "distance"})
    limit = laps[["session_key"]].merge(key.merge(winner), on="session_key", how="left").distance.to_numpy()
    after = laps.lap_number.to_numpy() > limit
    if after.any():
        issues.append(dict(table="laps", check="lap after the chequered flag", rows=int(after.sum()), action="dropped"))
    laps = laps[~after].copy()
    ids = results[["season", "round", "driver_id", "driver_number"]]
    extra = []
    for path, items in jol.items():
        if not path.endswith("/laps/"):
            continue
        season, rd = (int(v) for v in path.rstrip("/").split("/")[-3:-1])
        rows = [(int(lap["number"]), t["driverId"], seconds(t["time"])) for _, m in items
                for race in m["RaceTable"]["Races"] for lap in race["Laps"] for t in lap["Timings"]]
        j = pd.DataFrame(rows, columns=["lap_number", "driver_id", "lap_duration"]).drop_duplicates(["driver_id", "lap_number"])
        j = j.merge(ids[(ids.season == season) & (ids["round"] == rd)], on="driver_id").sort_values(["driver_number", "lap_number"])
        session = int(key[(key.season == season) & (key["round"] == rd)].session_key.iloc[0])
        have = laps[laps.session_key == session]
        j["elapsed"] = j.groupby("driver_number").lap_duration.cumsum()
        j["before"] = j.elapsed - j.lap_duration
        both = j.merge(have[["driver_number", "lap_number", "date_start", "lap_duration"]], on=["driver_number", "lap_number"], suffixes=("", "_open"))
        error = (both.lap_duration - both.lap_duration_open).abs()
        issues.append(dict(table="laps", check=f"{season} round {rd}: Jolpica vs OpenF1 lap time differs by >0.05 s",
                           rows=int((error > .05).sum()), action=f"{len(both)} laps compared, median error {error.median():.3f} s"))
        missing = j.merge(have[["driver_number", "lap_number"]], on=["driver_number", "lap_number"], how="left", indicator=True)
        missing = missing[missing._merge == "left_only"]
        if missing.empty:
            continue
        zero = (both.date_start - pd.to_timedelta(both.before, unit="s")).dropna().sort_values()
        zero = zero.iloc[len(zero) // 2]
        stops = set(map(tuple, pit[pit.session_key == session][["driver_number", "lap_number"]].to_numpy()))
        extra.append(pd.DataFrame(dict(
            meeting_key=int(have.meeting_key.iloc[0]), session_key=session, driver_number=missing.driver_number, lap_number=missing.lap_number,
            date_start=zero + pd.to_timedelta(missing.before, unit="s"), lap_duration=missing.lap_duration, source="jolpica",
            is_pit_out_lap=[(d, k - 1) in stops for d, k in zip(missing.driver_number, missing.lap_number)])))
        issues.append(dict(table="laps", check=f"{season} round {rd}: laps absent from OpenF1", rows=len(missing),
                           action="filled from Jolpica, start times reconstructed"))
        need = have.date_start.isna()
        if need.any():
            lookup = j.set_index(["driver_number", "lap_number"]).before
            where = have.index[need]
            laps.loc[where, "date_start"] = [zero + pd.Timedelta(seconds=lookup.get((d, k), np.nan))
                                             for d, k in zip(laps.loc[where, "driver_number"], laps.loc[where, "lap_number"])]
    laps = pd.concat([laps, *extra], ignore_index=True)
    return laps.sort_values(["session_key", "driver_number", "lap_number"], ignore_index=True)


def standings(kind, pages):
    out = []
    for page in pages:
        for table in page["StandingsTable"]["StandingsLists"]:
            for r in table["DriverStandings" if kind == "driver" else "ConstructorStandings"]:
                who = r["Driver"]["driverId"] if kind == "driver" else r["Constructor"]["constructorId"]
                out.append(dict(kind=kind, season=int(table["season"]), through_round=int(table["round"]),
                                entrant=who, position=int(r["position"]), points=float(r["points"]), wins=int(r["wins"])))
    return out


def neutral_windows(race_control):
    """Safety-car, VSC and red-flag intervals from official messages. End is null if never announced."""
    rows = []
    for key, messages in race_control.sort_values("date").groupby("session_key"):
        active = {}
        for m in messages.itertuples():
            text = str(m.message).upper()
            if m.category == "SafetyCar":
                virtual = "VSC" in text or "VIRTUAL" in text
                kind = "VSC" if virtual else "SC"
                if "DEPLOYED" in text:
                    if virtual or "VSC" not in active:
                        active.setdefault(kind, m.date)
                    else:  # a VSC upgraded to a full safety car
                        rows.append(dict(session_key=key, kind="VSC", start=active.pop("VSC"), end=m.date))
                        active["SC"] = m.date
                elif ("ENDING" in text or "IN THIS LAP" in text) and kind in active:
                    rows.append(dict(session_key=key, kind=kind, start=active.pop(kind), end=m.date))
            elif m.flag == "RED" or text.startswith("RED FLAG"):  # most red flags arrive as category "Other"
                for kind in [k for k in active if k != "RED"]:  # the cars park, so an open caution ends here
                    rows.append(dict(session_key=key, kind=kind, start=active.pop(kind), end=m.date))
                active.setdefault("RED", m.date)
            elif "RED" in active and (m.flag == "GREEN" or text == "SESSION STARTED"):
                rows.append(dict(session_key=key, kind="RED", start=active.pop("RED"), end=m.date))
        for kind, start in active.items():
            rows.append(dict(session_key=key, kind=kind, start=start, end=pd.NaT))
    return pd.DataFrame(rows, columns=["session_key", "kind", "start", "end"])


def build(raw=RAW, store=STORE):
    tables = store / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    parts, high, jol, sessions, manifest, issues = defaultdict(list), defaultdict(list), defaultdict(list), [], [], []
    for item in archive.items(raw):
        name, source, record = item.endpoint, item.source, item.record
        row = dict(source=source, endpoint=name, url=record["url"], sha256=record["sha256"], bytes=record["bytes"], retrieved_utc=record["retrieved_utc"])
        manifest.append(row)
        if source == "open" and name in HIGH and item.session:
            high[name, item.session].append((item, row))  # opened later, one session at a time
            continue
        data = json.loads(item.body())
        row["records"] = len(data) if source == "open" else int(data["MRData"]["total"])
        if source == "jol":
            jol[item.path].append((int(item.query.get("offset", "0")), data["MRData"]))
        elif name == "sessions":
            sessions.extend(data)
        elif name in OPEN_TABLES and data:
            parts[name].append(pd.DataFrame(data))
    out = {}
    session = pd.DataFrame(sessions).drop_duplicates("session_key", keep="last")
    session["date_start"] = pd.to_datetime(session.date_start, utc=True, format="ISO8601")

    pages = [m for path, items in jol.items() if path.endswith("/results/") for _, m in sorted(items, key=lambda i: i[0])]
    results = classification(pages)
    for path, items in jol.items():
        if path.endswith("/results/"):
            total = max(int(m["total"]) for _, m in items)  # the pages of a running season were asked for at different times
            season = int(path.split("/")[-3])
            got = int((results.season == season).sum())
            if got != total:
                issues.append(dict(table="results", check=f"{season} provider total {total}", rows=got, action="review pagination"))
    out["results"] = results
    out["standings"] = pd.DataFrame(
        [row for path, items in jol.items() for kind in ("driver", "constructor")
         if path.endswith(f"/{kind}standings/") for row in standings(kind, [m for _, m in items])],
        columns=["kind", "season", "through_round", "entrant", "position", "points", "wins"])

    # OpenF1 race session <-> official round, joined on UTC date with one day of tolerance.
    calendar = results.drop_duplicates(["season", "round"])[["season", "round", "race", "date", "circuit"]].copy()
    races = session[(session.session_name == "Race") & ~session.is_cancelled.fillna(False).astype(bool)]
    keys = []
    for r in calendar.itertuples():
        delta = (races.date_start.dt.tz_localize(None).dt.normalize() - pd.Timestamp(r.date)).abs()
        match = races[delta <= pd.Timedelta(days=1)]
        keys.append(int(match.session_key.iloc[0]) if len(match) == 1 else None)
        if len(match) != 1:
            issues.append(dict(table="races", check=f"{r.season} round {r.round} session match", rows=len(match), action="left unmatched"))
    calendar["session_key"] = pd.array(keys, dtype="Int64")
    out["races"] = calendar
    out["sessions"] = session
    grands_prix = set(calendar.session_key.dropna().astype(int))

    for name, frames in parts.items():
        frame = pd.concat(frames, ignore_index=True)
        for column in ("date", "date_start"):
            if column in frame:
                frame[column] = pd.to_datetime(frame[column], utc=True, format="ISO8601")
        if name == "laps":
            for column in [c for c in frame if c.startswith("segments_")]:
                frame[column] = frame[column].map(lambda v: json.dumps(v) if isinstance(v, list) else None)
        race = frame.session_key.isin(grands_prix)
        if not race.all():
            out["other_" + name] = clean(name, frame[~race].copy(), [])
            frame = frame[race]
        out[name] = clean(name, frame.copy(), issues)
    for name in OPEN_TABLES:
        if name not in out and name not in HIGH:  # nothing archived yet: an empty table, so that every query still has an answer
            out[name] = arrow(name).empty_table().to_pandas()
    out["neutral"] = neutral_windows(out["race_control"])

    out["laps"] = patch_laps(out["laps"], jol, results, calendar, out["pit"], issues)

    # Referential checks: every timed car must exist in the official classification.
    merged = out["laps"].merge(calendar[["session_key", "season", "round"]], on="session_key", how="left")
    entries = set(map(tuple, results[["season", "round", "driver_number"]].to_numpy()))
    cars = merged[["season", "round", "driver_number"]].drop_duplicates()
    orphans = [tuple(r) for r in cars.to_numpy() if tuple(r) not in entries]
    if orphans:
        issues.append(dict(table="laps", check="car not in official classification", rows=len(orphans), action=str(orphans[:6])))
    timed = merged.groupby(["season", "round", "driver_number"]).lap_number.max().rename("timed").reset_index()
    check = results.merge(timed, on=["season", "round", "driver_number"], how="left")
    off = check[(check.laps > 0) & ((check.timed.fillna(0) - check.laps).abs() > 0)]
    if len(off):
        issues.append(dict(table="laps", check="lap count differs from classification", rows=len(off),
                           action="reported; official count is authoritative"))

    for name, frame in out.items():
        temp = tables / (name + ".tmp")
        if len(frame):
            frame.to_parquet(temp, compression="zstd", index=False)
        else:  # without rows pandas cannot know the types
            pq.write_table(arrow(name).empty_table() if name in KEYS else pa.Table.from_pandas(frame, preserve_index=False), temp)
        archive.swap(temp, tables / (name + ".parquet"))
    refused = archive.failures(raw)
    if refused:  # what was asked for in vain, with the reason
        pd.DataFrame([dict(url=u, **f) for u, f in refused.items()]).to_parquet(tables / "failures.parquet", index=False)
    for file in [*tables.glob("other_*.parquet"), *tables.glob("failures.parquet")]:
        if file.stem not in out and not (refused and file.stem == "failures"):
            file.unlink()
    counts = {k: len(v) for k, v in out.items()}
    stored = high_rate(high, tables, issues)
    lap_coverage(stored, pd.concat([out["laps"], out["other_laps"]]) if "other_laps" in out else out["laps"], store)
    for name in HIGH:
        counts[name] = sum(f["rows"] for (n, _), f in stored.items() if n == name)
    pd.DataFrame(manifest).to_parquet(tables / "manifest.parquet", index=False)
    database(store)
    foreign = sorted({urlsplit(m["url"]).hostname for m in manifest} - archive.HOSTS)
    if foreign:
        (store / "SYNTHETIC.txt").write_text(f"Some answers came from {', '.join(foreign)} and not from a provider. Not Formula 1 data.\n")
    else:
        (store / "SYNTHETIC.txt").unlink(missing_ok=True)
    report = dict(version=BUILD, built_utc=datetime.now(timezone.utc).isoformat(), cached_responses=len(manifest),
                  hash_failures=0, rows=dict(sorted(counts.items())), issues=issues,
                  coverage=coverage(out, {k: f["rows"] for k, f in stored.items()}), sessions_reused=sum(bool(f.get("reused")) for f in stored.values()))
    (store / "quality.json").write_text(json.dumps(report, indent=2, default=str))
    return report


def high_rate(high, tables, issues):
    """One Parquet file per session for the large endpoints. Returns what each file says about itself."""
    stored = {}
    for (name, session), pairs in sorted(high.items()):
        facts = stored[name, session] = partition.write(name, session, [i for i, _ in pairs], tables)
        for item, row in pairs:
            row["records"] = facts["records"][item.folder.name]
    for name in HIGH:
        (tables / (name + ".parquet")).unlink(missing_ok=True)  # version 6 kept one file for all sessions
        for file in (tables / name).glob("*.parquet"):
            if (name, int(file.stem)) not in stored:
                file.unlink()
    issues += partition.join([i for f in stored.values() for i in f["issues"]])
    return stored


def lap_coverage(stored, laps, store):
    """How much of every lap was sampled, for the sessions that have telemetry. Worked out again only when the samples or the laps changed."""
    folder = store / "tables"
    sessions = sorted({session for name, session in stored if name in measured.FEEDS})
    for session in sessions:
        mine = laps[laps.session_key == session][["session_key", "driver_number", "lap_number", "date_start", "lap_duration"]]
        made_from = partition.fingerprint(mine, *(stored.get((name, session), {}).get("made_from") for name in measured.FEEDS))
        files = [folder / name / f"{session}.parquet" for name in ("telemetry_laps", "telemetry_cars")]
        if len(mine) and any(partition.about(f).get("made_from") != made_from for f in files):
            for file, frame in zip(files, measured.measure(session, mine, lambda feed, car, session=session: load(feed, store, session, car))):
                partition.keep(file, frame, made_from)
    for name in ("telemetry_laps", "telemetry_cars"):
        for file in (folder / name).glob("*.parquet"):
            if int(file.stem) not in sessions:
                file.unlink()


def database(store):
    """All tables in one DuckDB file. It is made beside the old one and swapped in, so that a failure leaves the old one working."""
    tables, new = store / "tables", store / "pitwall.duckdb.new"
    new.unlink(missing_ok=True)
    with duckdb.connect(str(new)) as con:
        con.execute("SET memory_limit = '1GB'")  # DuckDB streams from Parquet and would otherwise take most of the memory it finds
        for file in sorted(tables.glob("*.parquet")):
            con.execute(f'CREATE TABLE "{file.stem}" AS SELECT * FROM read_parquet(?)', [str(file)])
        for name in (*HIGH, "telemetry_laps", "telemetry_cars"):
            files = [str(f) for f in sorted((tables / name).glob("*.parquet"))]
            if files:
                con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM read_parquet(?)', [files])
            elif name in HIGH:
                con.register("nothing", arrow(name).empty_table())
                con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM nothing')
                con.unregister("nothing")
    archive.swap(new, store / "pitwall.duckdb")


def coverage(out, high):
    """Whether a race has any rows at all. How complete they are is told by telemetry/coverage.py."""
    rows = []
    for r in out["races"].itertuples():
        row = dict(season=int(r.season), round=int(r.round), race=r.race)
        for name in OPEN_TABLES:
            row[name] = bool(high.get((name, r.session_key)) if name in HIGH else (out[name].session_key == r.session_key).any())
        rows.append(row)
    return rows


def load(name, store=STORE, session=None, car=None):
    """One table. Live gaps, car telemetry and positions can be large: name a `session` and a `car` to read only that part."""
    file = store / "tables" / (name + ".parquet")
    only = [(c, "==", v) for c, v in (("session_key", session), ("driver_number", car)) if v is not None] or None
    if file.exists() or name not in HIGH:
        return pd.read_parquet(file, filters=only)
    files = sorted((store / "tables" / name).glob("*.parquet" if session is None else f"{session}.parquet"))
    return pd.concat([pd.read_parquet(f, filters=only) for f in files], ignore_index=True) if files else arrow(name).empty_table().to_pandas()


def outdated():
    """Why the tables of an older version are left as they are, or None when they can be made again. A rebuild from fewer downloads would lose races."""
    file = STORE / "quality.json"
    before = json.loads(file.read_text(encoding="utf8")).get("cached_responses", 0) if file.exists() else 0
    here = [i.record["url"] for i in archive.items(RAW)] if RAW.exists() else []
    now, manifest = len(here), STORE / "tables" / "manifest.parquet"
    if now < max(before, 1):
        return f"The tables were made by an older version from {before} downloads, but only {now} are here. They stay as they are."
    gone = set(pd.read_parquet(manifest, columns=["url"]).url) - set(here) if manifest.exists() else ()
    if gone:  # as many files as before, but not the same ones
        return f"{len(gone)} downloads that the tables were made from are missing. The tables stay as they are."
    kept = LOCAL / "backups" / "store-of-an-older-version"
    if not kept.exists():
        shutil.copytree(STORE, kept)
    return None


if __name__ == "__main__":
    if "--if-old" in sys.argv:
        reason = "The tables are up to date" if tables_current() else outdated()
        if reason:
            print(reason)
            sys.exit()
    summary = build()
    print(json.dumps({k: v for k, v in summary.items() if k != "coverage"}, indent=2, default=str))
