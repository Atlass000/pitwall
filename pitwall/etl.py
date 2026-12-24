"""Raw provider cache -> validated Parquet tables -> DuckDB.

Reads only the hash-addressed cache written by collect.py / pitwall.collector. Every file is
re-hashed before use. Run: python -m pitwall.etl
"""
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import duckdb
import numpy as np
import pandas as pd

from .config import RAW, STORE

OPEN_TABLES = ("drivers", "laps", "stints", "pit", "weather", "race_control", "position",
               "intervals", "car_data", "location")
KEYS = {
    "drivers": ["session_key", "driver_number"],
    "laps": ["session_key", "driver_number", "lap_number"],
    "stints": ["session_key", "driver_number", "stint_number"],
    "pit": ["session_key", "driver_number", "date"],
    "weather": ["session_key", "date"],
    "race_control": ["session_key", "date", "message"],
    "position": ["session_key", "driver_number", "date"],
    "intervals": ["session_key", "driver_number", "date"],
    "car_data": ["session_key", "driver_number", "date"],
    "location": ["session_key", "driver_number", "date"],
}
# Physically plausible limits. Values outside are counted and nulled, never invented.
LIMITS = {
    "laps": {"lap_duration": (50, 4000), "st_speed": (30, 390), "i1_speed": (30, 390), "i2_speed": (30, 390)},
    "pit": {"lane_duration": (8, 4000), "stop_duration": (1.0, 4000)},
    "weather": {"air_temperature": (-5, 55), "track_temperature": (-5, 75), "humidity": (0, 100)},
    "car_data": {"speed": (0, 390), "rpm": (0, 16000), "throttle": (0, 100), "brake": (0, 100), "n_gear": (0, 8)},
}


def read_cache(raw=RAW):
    """Yield (source, endpoint path, query, record, parsed json). Raises on a corrupt file."""
    for source in ("open", "jol"):
        folder = raw / source
        if not folder.exists():
            continue
        for item in sorted(folder.iterdir()):
            latest = item / "latest.json"
            if not latest.exists():
                continue
            record = json.loads(latest.read_text())
            body = (item / (record["sha256"] + ".json")).read_bytes()
            if hashlib.sha256(body).hexdigest() != record["sha256"]:
                raise ValueError(f"Hash mismatch for {record['url']}")
            url = urlsplit(record["url"])
            yield source, url.path, parse_qs(url.query), record, json.loads(body)


def seconds(text):
    if not text:
        return np.nan
    total = 0.0
    for part in str(text).split(":"):
        total = total * 60 + float(part)
    return total


def clean(name, frame, issues):
    before = len(frame)
    frame = frame.drop_duplicates(KEYS[name], keep="last")
    if before != len(frame):
        issues.append(dict(table=name, check="duplicate key", rows=before - len(frame), action="kept last"))
    for column, (low, high) in LIMITS.get(name, {}).items():
        if column not in frame:
            continue
        values = pd.to_numeric(frame[column], errors="coerce")
        wrong = values.notna() & ~values.between(low, high)
        if wrong.any():
            issues.append(dict(table=name, check=f"{column} outside [{low}, {high}]", rows=int(wrong.sum()), action="set to null"))
        frame[column] = values.mask(wrong)
    return frame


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
                    grid=int(r["grid"]), position=int(r["position"]), classified=r["positionText"].isdigit(),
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
    parts, jol, sessions, manifest, issues = defaultdict(list), defaultdict(list), [], [], []
    for source, path, query, record, data in read_cache(raw):
        name = path.rstrip("/").split("/")[-1]
        count = len(data) if source == "open" else int(data["MRData"]["total"])
        manifest.append(dict(source=source, endpoint=name, url=record["url"], sha256=record["sha256"],
                             bytes=record["bytes"], retrieved_utc=record["retrieved_utc"], records=count))
        if source == "jol":
            jol[path].append((int(query.get("offset", ["0"])[0]), data["MRData"]))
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
            total = int(items[0][1]["total"])
            season = int(path.split("/")[-3])
            got = int((results.season == season).sum())
            if got != total:
                issues.append(dict(table="results", check=f"{season} provider total {total}", rows=got, action="review pagination"))
    out["results"] = results
    out["standings"] = pd.DataFrame(
        [row for path, items in jol.items() for kind in ("driver", "constructor")
         if path.endswith(f"/{kind}standings/") for row in standings(kind, [m for _, m in items])])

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

    for name, frames in parts.items():
        frame = pd.concat(frames, ignore_index=True)
        for column in ("date", "date_start"):
            if column in frame:
                frame[column] = pd.to_datetime(frame[column], utc=True, format="ISO8601")
        if name == "laps":
            for column in [c for c in frame if c.startswith("segments_")]:
                frame[column] = frame[column].map(lambda v: json.dumps(v) if isinstance(v, list) else None)
        if name == "intervals":  # "+1 LAP" strings are kept as laps down, seconds as numbers
            for column in ("gap_to_leader", "interval"):
                text = frame[column].astype("string")
                frame[column + "_laps"] = pd.to_numeric(text.str.extract(r"\+(\d+) LAP")[0], errors="coerce")
                frame[column] = pd.to_numeric(frame[column], errors="coerce")
        out[name] = clean(name, frame.copy(), issues)
    if "race_control" in out:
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
        frame.to_parquet(temp, compression="zstd", index=False)
        temp.replace(tables / (name + ".parquet"))
    pd.DataFrame(manifest).to_parquet(tables / "manifest.parquet", index=False)

    db = store / "pitwall.duckdb"
    db.unlink(missing_ok=True)
    with duckdb.connect(str(db)) as con:
        for file in sorted(tables.glob("*.parquet")):
            con.execute(f'CREATE TABLE "{file.stem}" AS SELECT * FROM read_parquet(?)', [str(file)])
    report = dict(built_utc=datetime.now(timezone.utc).isoformat(), cached_responses=len(manifest),
                  hash_failures=0, rows={k: len(v) for k, v in sorted(out.items())}, issues=issues,
                  coverage=coverage(out))
    (store / "quality.json").write_text(json.dumps(report, indent=2, default=str))
    return report


def coverage(out):
    rows = []
    for r in out["races"].itertuples():
        row = dict(season=int(r.season), round=int(r.round), race=r.race)
        for name in OPEN_TABLES:
            row[name] = bool(name in out and (out[name].session_key == r.session_key).any())
        rows.append(row)
    return rows


def load(name, store=STORE):
    return pd.read_parquet(store / "tables" / (name + ".parquet"))


if __name__ == "__main__":
    summary = build()
    print(json.dumps({k: v for k, v in summary.items() if k != "coverage"}, indent=2, default=str))
