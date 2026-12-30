"""Make a separate database of SYNTHETIC races, to stress lengths and grids that no real race has. Never mix it with the archive.

python scripts/make_synthetic.py <empty folder>        then start the app with PITWALL_STORE=<that folder>

Every number is drawn at random. The files exist to test the software and say nothing about Formula 1.
"""
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

# laps, cars, what happens. The race name says SYNTHETIC on every page.
CASES = ((90, 22, "full distance"), (100, 20, "red flag and restart"), (150, 26, "endurance, retirements"), (44, 20, "short"), (78, 22, "stopped after 51 laps"))
TYRES = ("SOFT", "MEDIUM", "HARD")


def race(rd, laps, cars, story, seed=0):
    rng = np.random.default_rng(1000 * seed + rd)
    key, zero = 900000 + rd, pd.Timestamp("2026-01-01T12:00:00Z") + pd.Timedelta(days=7 * rd)
    planned, run = laps, 51 if "stopped after" in story else laps
    red = 60 if "red flag" in story else None
    pace = 80 + np.sort(rng.normal(0, .5, cars))
    rows, stints, pits, ends = [], [], [], {}
    out_after = {c: int(rng.integers(3, run - 2)) for c in rng.choice(cars, cars // 5, replace=False) if c > 2} if "retirements" in story else {}
    start = np.arange(cars) * .3
    crossings = np.full((cars, run + 1), np.nan)
    for c in range(cars):
        t, age, number = start[c], int(rng.integers(0, 4)), c + 1
        stops = sorted(rng.choice(np.arange(8, run - 5), max(1, run // 45), replace=False).tolist())
        first, stint = 1, 1
        for lap in range(1, run + 1):
            if lap > out_after.get(c, 999):
                break
            slow = 1.4 if lap in (30, 31, 32) else 1.
            d = pace[c] * slow + .03 * age + rng.normal(0, .25) + (4 if lap == 1 else 0) + (22 if lap - 1 in stops else 0)
            if red and lap == red:
                d += 1500
            rows.append(dict(session_key=key, driver_number=number, lap_number=lap, date_start=zero + pd.Timedelta(seconds=float(t)), lap_duration=round(float(d), 3), is_pit_out_lap=lap - 1 in stops,
                             duration_sector_1=round(d * .3, 3), duration_sector_2=round(d * .4, 3), duration_sector_3=round(d - round(d * .3, 3) - round(d * .4, 3), 3), st_speed=float(rng.integers(280, 330)), source="synthetic"))
            t += d
            crossings[c, lap] = t
            age += 1
            if lap in stops:
                stints.append(dict(session_key=key, driver_number=number, stint_number=stint, lap_start=first, lap_end=lap, compound=TYRES[(c + stint) % 3], tyre_age_at_start=0))
                pits.append(dict(session_key=key, driver_number=number, lap_number=lap, date=zero + pd.Timedelta(seconds=float(t)), pit_duration=22.))
                first, stint, age = lap + 1, stint + 1, 0
        done = min(run, out_after.get(c, run))
        stints.append(dict(session_key=key, driver_number=number, stint_number=stint, lap_start=first, lap_end=done, compound=TYRES[(c + stint) % 3], tyre_age_at_start=0))
        ends[c] = t
    # The race ends when the first car completes the distance. Everybody else finishes the lap they are on.
    flag = np.nanmin(crossings[:, run])
    done = {c: int(min(run, np.sum(crossings[c, 1:] < flag) + 1) if c not in out_after else out_after[c]) for c in range(cars)}
    rows = [r for r in rows if r["lap_number"] <= done[r["driver_number"] - 1]]
    order = sorted(range(cars), key=lambda c: (c in out_after, -done[c], crossings[c, done[c]]))
    points = (25, 18, 15, 12, 10, 8, 6, 4, 2, 1)
    results = [dict(season=2026, round=rd, race=f"SYNTHETIC {laps} laps, {story}", date=str(zero.date()), circuit="synthetic", position=k + 1, driver_number=c + 1, code="S" + chr(65 + c // 26) + chr(65 + c % 26), driver=f"Synthetic {c + 1}", driver_id=f"s{c}",
                    constructor=f"Team {c // 2 + 1}", constructor_id=f"t{c // 2}", grid=c + 1, laps=done[c], race_time_ms=float("nan"), status="Retired" if c in out_after else "Finished" if done[c] == run else "Lapped", points=float(points[k]) if k < 10 and c not in out_after else 0., classified=c not in out_after) for k, c in enumerate(order)]
    lead = np.nanmin(crossings, 0)
    say = lambda s, category, text, flag=None: dict(session_key=key, date=zero + pd.Timedelta(seconds=float(s)), driver_number=None, lap_number=None, category=category, flag=flag, scope=None, sector=None, message=text)
    messages = [say(0, "SessionStatus", "SESSION STARTED"), say(lead[29] + 5, "SafetyCar", "SAFETY CAR DEPLOYED"), say(lead[32] + 5, "SafetyCar", "SAFETY CAR IN THIS LAP")]
    if red:
        messages += [say(lead[red - 1] + 20, "SessionStatus", "SESSION ABORTED"), say(lead[red - 1] + 20, "Other", "RED FLAG - RACE SUSPENDED"), say(lead[red - 1] + 1400, "SessionStatus", "SESSION STARTED")]
    messages.append(say(lead[run], "Flag", "CHEQUERED FLAG", "CHEQUERED"))
    weather = [dict(session_key=key, date=zero + pd.Timedelta(minutes=m), air_temperature=20., track_temperature=30., humidity=50., rainfall=0, wind_speed=2.) for m in range(0, int(lead[run] / 60), 5)]
    drivers = [dict(session_key=key, driver_number=c + 1, team_colour=f"{(c * 40503) % 0xFFFFFF:06x}") for c in range(cars)]
    session = dict(session_key=key, session_type="Race", session_name="Race", date_start=zero, date_end=(zero + pd.Timedelta(hours=3)).isoformat(), meeting_key=key, location="Nowhere", year=2026, is_cancelled=False)
    return dict(sessions=[session], laps=rows, results=results, stints=stints, pit=pits, race_control=messages, weather=weather, drivers=drivers,
                races=[dict(season=2026, round=rd, race=results[0]["race"], date=results[0]["date"], circuit="synthetic", session_key=key, planned=planned)])


def main(folder, cases=CASES):
    from pitwall.config import RULE
    from pitwall.etl import neutral_windows
    from pitwall.features import dataset
    from pitwall.publish import live_rows
    folder = Path(folder)
    (folder / "tables").mkdir(parents=True, exist_ok=True)
    (folder / "published").mkdir(exist_ok=True)
    tables = {}
    for rd, case in enumerate(cases, 1):
        for name, rows in race(rd, *case).items():
            tables.setdefault(name, []).extend(rows)
    tables = {k: pd.DataFrame(v) for k, v in tables.items()}
    tables["neutral"] = neutral_windows(tables["race_control"])
    empty = {"position": ["session_key", "date", "driver_number", "position"], "intervals": ["session_key", "date", "driver_number", "interval", "gap_to_leader"],
             "car_data": ["session_key", "date", "driver_number", "speed", "throttle", "brake", "n_gear", "rpm"], "location": ["session_key", "date", "driver_number", "x", "y", "z"], "standings": ["kind", "season", "through_round", "entrant", "position", "points", "wins"], "manifest": ["source", "endpoint", "url", "sha256", "bytes", "retrieved_utc", "records"]}
    for name, columns in empty.items():
        tables[name] = pd.DataFrame({c: pd.Series(dtype="datetime64[ns, UTC]" if c == "date" else "object" if c in ("source", "endpoint", "url", "sha256", "retrieved_utc", "kind", "entrant") else "float64") for c in columns})
    for name, frame in tables.items():
        frame.to_parquet(folder / "tables" / f"{name}.parquet", index=False)
    (folder / "pitwall.duckdb").unlink(missing_ok=True)
    with duckdb.connect(str(folder / "pitwall.duckdb")) as con:
        for file in sorted((folder / "tables").glob("*.parquet")):
            con.execute(f'CREATE TABLE "{file.stem}" AS SELECT * FROM read_parquet(?)', [str(file)])
    (folder / "quality.json").write_text('{"synthetic": true, "rows": {}, "issues": [], "coverage": []}')
    live_rows(dataset(folder, rule=RULE)).to_parquet(folder / "published" / "forecasts.parquet", index=False)
    (folder / "SYNTHETIC.txt").write_text("Random numbers made by scripts/make_synthetic.py. Not Formula 1 data.\n")
    print(f"{len(cases)} synthetic races in {folder}")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    main(sys.argv[1])
