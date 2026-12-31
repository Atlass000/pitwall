"""What is publicly known about one race weekend, gathered into local/next/<season>-<round>/state.json. The form is in docs/CONTRACT_V72.md

python -m pitwall.weekend                         gather for the next race
python -m pitwall.weekend --season 2027 --round 1 gather for one race
python -m pitwall.weekend --plan                  what would be asked, and of whom. Asks nobody
python -m pitwall.weekend --status                what is stored, how old it is and what is missing. Asks nobody

--feeds formula1,sky   also reads news sources that are off, because their terms do not clearly allow it. See docs/NEWS.md first.
A source that fails or refuses changes nothing: what it said earlier stays, and the state says how old it is.
Exit codes: 0 done, 1 a source failed or refused, 2 wrong option or no such race.
"""
import argparse
import inspect
import json
import os
import sys
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from . import collector, news
from .config import LOCAL, RAW, STORE, InputError
from .telemetry import raw as archive
from .telemetry import schema
from .telemetry.client import Client, Limit, Pace, Trouble

NEXT = LOCAL / "next"
HERE = Path(__file__).resolve().parent
METEO = "https://api.open-meteo.com/v1/forecast"
CREDIT = "Weather data by Open-Meteo.com, CC BY 4.0"
GENTLE = Limit(((1, 1), (5000, 3600)), "Open-Meteo allows 600 calls a minute, 5,000 an hour and 10,000 a day without a key for non-commercial use, read on 2026-12-31")
SETTLE = timedelta(minutes=45)  # OpenF1 is free from 30 minutes after a session on. A quarter of an hour is added
FINAL = timedelta(hours=36)  # a result read this long after its session is not asked for again
AHEAD = timedelta(days=15)  # how far the weather forecast reaches
LENGTH = dict(race=3., fp1=1., fp2=1., fp3=1., qualifying=1.25, sprint=1., sprint_qualifying=.75)  # hours a session is given when its end is not known
NAMES = {"Practice 1": "fp1", "Practice 2": "fp2", "Practice 3": "fp3", "Sprint Qualifying": "sprint_qualifying", "Sprint Shootout": "sprint_qualifying", "Sprint": "sprint", "Qualifying": "qualifying", "Race": "race"}
JOLPICA = dict(FirstPractice="fp1", SecondPractice="fp2", ThirdPractice="fp3", SprintQualifying="sprint_qualifying", SprintShootout="sprint_qualifying", Sprint="sprint", Qualifying="qualifying")
PLACES = dict(albert_park="melbourne", villeneuve="montreal", red_bull_ring="spielberg", spa="spa-francorchamps", americas="austin", rodriguez="mexico-city", vegas="las-vegas", losail="lusail")  # Jolpica ids that differ from F1DB by more than a sign
KEYS = {63: "bahrain", 149: "jeddah", 10: "melbourne", 46: "suzuka", 49: "shanghai", 151: "miami", 23: "montreal", 22: "monaco", 2: "silverstone", 19: "spielberg", 7: "spa-francorchamps", 4: "hungaroring", 39: "monza", 153: "madring",
        144: "baku", 61: "marina-bay", 9: "austin", 65: "mexico-city", 14: "interlagos", 152: "las-vegas", 150: "lusail", 70: "yas-marina"}  # OpenF1 circuit keys, from the sessions of 2023 to 2026 in the archive
State = dict[str, Any]


def time_of(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text).astimezone(timezone.utc) if text else None


# ---------------------------------------------------------------- the season and the stored states
@lru_cache(maxsize=4)
def calendar(season: int) -> dict[str, Any]:
    file = HERE / f"season_{season}.json"
    if not file.exists():
        raise InputError(f"There is no calendar of {season} in this version.")
    return json.loads(file.read_text(encoding="utf8"))


def planned(season: int, rd: int) -> dict[str, Any]:
    race = next((r for r in calendar(season)["races"] if r["round"] == rd), None)
    if not race:
        raise InputError(f"The calendar of {season} has no round {rd}.")
    return race


def folder(season: int, rd: int) -> Path:
    return NEXT / f"{season}-{rd:02}"


def load(season: int, rd: int) -> State | None:
    """The stored state, or None. A damaged file counts as none, and the next run writes a new one."""
    try:
        s = json.loads((folder(season, rd) / "state.json").read_text(encoding="utf8"))
        return s if s["season"] == season and s["round"] == rd else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def upcoming(now: datetime) -> tuple[int, int]:
    """The first race that is not over. A date that moved counts from the stored state."""
    for file in sorted(HERE.glob("season_*.json")):
        season = int(file.stem.split("_")[1])
        for r in calendar(season)["races"]:
            s = load(season, r["round"]) or {}
            if any(x["name"] == "race" and x["state"] == "cancelled" for x in s.get("sessions", ())):
                continue
            start = time_of(s.get("race_utc") or r["race_utc"]) or datetime.fromisoformat(r["date"]).replace(tzinfo=timezone.utc) + timedelta(days=1)
            if start + timedelta(hours=LENGTH["race"]) > now:
                return season, r["round"]
    raise InputError("No race is left in the calendars of this version.")


# ---------------------------------------------------------------- who is who
@lru_cache(maxsize=4)
def drivers_known(store: str, season: int) -> tuple[dict[str, tuple[str, str]], dict[str, tuple[str, str]]]:
    """From the history: everybody by full name, and those of the last three seasons by family name. Empty without the history."""
    place = Path(store) / "history"
    if not (place / "drivers.parquet").exists() or not (place / "results.parquet").exists():
        return {}, {}
    import pandas as pd
    d = pd.read_parquet(place / "drivers.parquet", columns=["id", "name", "full_name"])
    r = pd.read_parquet(place / "results.parquet", columns=["year", "driver_id"])
    recent = set(r.driver_id[r.year >= season - 3])
    full = {news.simple(n): (i, name) for i, name, whole in d.itertuples(index=False) for n in (whole, name) if isinstance(n, str)}
    family: dict[str, list[tuple[str, str]]] = {}
    for i, name, _ in d[d.id.isin(recent)].itertuples(index=False):
        family.setdefault(news.surname(name), []).append((i, name))
    return full, {k: v[0] for k, v in family.items() if len(v) == 1}


def identify(number: int | None, code: str | None, name: str | None, entries: list[dict[str, Any]], season: int) -> dict[str, Any] | None:
    """The driver behind a number, a code and a name. Somebody new gets an id in the style of F1DB. Never guessed from the number alone."""
    if not name:
        return None
    last = news.surname(name)
    for e in entries:
        if news.surname(e["name"]) == last and (e["code"] == code or e["number"] == number):
            return dict(driver_id=e["driver_id"], name=e["name"], new=e["new"])
    known = drivers_known(str(STORE), season)[0].get(news.simple(name))
    return dict(driver_id=known[0], name=known[1], new=False) if known else dict(driver_id=news.slug(name), name=" ".join(w.capitalize() if w.isupper() else w for w in name.split()), new=True)


def team_of(name: str | None, teams: list[str]) -> str | None:
    found = [t for t in teams if t.replace("-", " ") in news.simple(name or "")]
    return found[0] if len(found) == 1 else None


# ---------------------------------------------------------------- asking
class Desk:
    """Asks the providers, keeps every answer, and writes down how each of them did. After a failure or a refusal a provider is left alone for this run."""

    def __init__(self, now: datetime, old: State | None, client: Client | None, say: Callable[[str], None]):
        self.now, self.say = now, say
        self.client = client or Client(RAW, say=say)  # the pace is shared with the collector, so that both together keep the limits
        self.before = {s["name"]: s for s in (old or {}).get("sources", ())}
        self.report: dict[str, dict[str, Any]] = {}
        self.down: set[str] = set()

    def note(self, name: str, url: str, state: str, note: str = "") -> None:
        kept = self.before.get(name, {}).get("read_utc")
        if state != "ok":
            note += f". What it said on {kept[:16].replace('T', ' ')} UTC is kept" if kept else ". It has not been read before"
        self.report[name] = dict(name=name, url=url, read_utc=news.utc(self.now) if state == "ok" else kept, state=state, note=note)

    def get(self, source: str, url: str, check: Callable[[Any], str | None]) -> Any:
        """The parsed answer, or None. An answer without data is None too, and is no failure."""
        name, home = dict(open=("OpenF1", "https://openf1.org"), jol=("Jolpica", "https://api.jolpi.ca/ergast/f1/"), meteo=("Open-Meteo", "https://open-meteo.com/"))[source]
        if source in self.down:
            return None
        if source == "meteo":  # not one of the collector's sources, so its limit is set here
            self.client.paces.setdefault("meteo", Pace(GENTLE if url.startswith("https://") else None, None, self.client.clock, self.client.sleep))
        try:
            body, data, facts = self.client.get(source, url, check)
        except Trouble as e:
            if e.kind != "absent":
                self.down.add(source)
                self.note(name, home, "refused" if e.kind == "refused" else "failed", e.detail)
                self.say(f"  {name}: {e.kind}, {e.detail}")
            elif name not in self.report:
                self.note(name, home, "ok", "")
            return None
        archive.save(NEXT / "raw", source, url, body, **facts)  # the same form as the archive of races, but apart from it: the database is built from every answer in there
        self.note(name, home, "ok", CREDIT if source == "meteo" else "")
        return data

    def open(self, endpoint: str, **query: int) -> list[dict[str, Any]] | None:
        text = {k: str(v) for k, v in query.items()}
        check = (lambda d: schema.wrong(endpoint, text, d)) if endpoint in schema.FIELDS else (lambda d: wrong_result(d, query.get("session_key")))
        return self.get("open", archive.link("open", endpoint, query), check)

    def jolpica(self, path: str) -> list[dict[str, Any]] | None:
        query = dict(limit=100, offset=0)
        data = self.get("jol", archive.link("jol", path, query), lambda d: wrong_races({k: str(v) for k, v in query.items()}, d))
        return data["MRData"]["RaceTable"]["Races"] if data else None


def whole(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def wrong_result(data: Any, key: int | None) -> str | None:
    """The form of `session_result` and `starting_grid`, from the documentation of OpenF1. No real answer was seen while this was written."""
    if not isinstance(data, list):
        return "not a list of records"
    for r in data:
        if not isinstance(r, dict) or not whole(r.get("driver_number")) or r.get("session_key") != key or not (r.get("position") is None or whole(r["position"])):
            return "a record without a driver, a place or the session that was asked for"
    return None


def wrong_races(query: dict[str, str], data: Any) -> str | None:
    if error := schema.wrong_page(query, data):
        return error
    races = data["MRData"].get("RaceTable", {}).get("Races")
    return None if isinstance(races, list) and all(isinstance(r, dict) and "round" in r and "Circuit" in r and "date" in r for r in races) else "not a list of races"


def wrong_weather(data: Any) -> str | None:
    h = data.get("hourly") if isinstance(data, dict) else None
    if not isinstance(h, dict) or not isinstance(h.get("time"), list):
        return "no hourly forecast"
    if (data.get("hourly_units") or {}).get("wind_speed_10m") != "m/s":
        return "the wind is not in metres per second"
    return None if all(isinstance(h.get(k), list) and len(h[k]) == len(h["time"]) for k in HOURLY) else "a value is missing in the hourly forecast"


HOURLY = ("temperature_2m", "precipitation", "precipitation_probability", "wind_speed_10m")


# ---------------------------------------------------------------- the parts of a state
def meeting(rows: list[dict[str, Any]], race: dict[str, Any], start: datetime) -> list[dict[str, Any]]:
    """The sessions of this weekend: those at the same circuit, else those in the days before the planned race. Tests have no race and never fit."""
    groups: dict[int, list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(r["meeting_key"], []).append(r)
    away = {k: abs((time_of(next(r["date_start"] for r in g if r["session_name"] == "Race")) or start) - start) for k, g in groups.items() if any(r["session_name"] == "Race" for r in g)}
    same = [k for k in away if KEYS.get(groups[k][0].get("circuit_key") or 0) == race["circuit_id"]]
    near = [k for k in away if away[k] <= timedelta(days=2) and (groups[k][0].get("circuit_key") or 0) not in KEYS]
    chosen = min(same or near, key=lambda k: away[k], default=None)
    return [] if chosen is None else sorted((r for r in groups[chosen] if r["session_name"] in NAMES), key=lambda r: r["date_start"])


def schedule(desk: Desk, race: dict[str, Any], old: State | None, notes: list[str]) -> tuple[list[dict[str, Any]], dict[str, int], bool]:
    """Sessions with the newest known times, their OpenF1 keys, and whether it is a sprint weekend. OpenF1 beats Jolpica, and both beat the calendar file."""
    season, start = race["season"], time_of(race["race_utc"]) or datetime.fromisoformat(race["date"]).replace(tzinfo=timezone.utc)
    kept = {s["name"]: s for s in (old or {}).get("sessions", ())}
    sessions = [dict(name=s["name"], start_utc=s["start_utc"], end=None, cancelled=False) for s in race["sessions"]]
    if kept:
        sessions = [dict(name=n, start_utc=s["start_utc"], end=None, cancelled=s["state"] == "cancelled") for n, s in kept.items()]
    keys = dict((old or {}).get("session_keys", {}))
    races = desk.jolpica(f"{season}/races/")
    if races:
        here = [r for r in races if PLACES.get(r["Circuit"].get("circuitId", ""), r["Circuit"].get("circuitId", "").replace("_", "-")) == race["circuit_id"]]
        if here:
            r = min(here, key=lambda r: abs(datetime.fromisoformat(r["date"]).replace(tzinfo=timezone.utc) - start))
            times = {n: r[k] for k, n in JOLPICA.items() if isinstance(r.get(k), dict)} | dict(race=r)
            stamp = {n: f"{t['date']}T{t['time']}" if t.get("time") else None for n, t in times.items() if t.get("date")}
            race["jolpica_round"] = int(r["round"])  # a cancelled race can move the numbers of those after it
            if r["date"] != (sessions[-1]["start_utc"] or "")[:10]:
                sessions = [s | dict(start_utc=None) for s in sessions]  # the old times are wrong now, so those without a new one are unknown
            if r["date"] != start.date().isoformat():
                notes.append(f"Jolpica gives {r['date']} as the date of the race. The calendar said {start.date()}.")
            for s in sessions:
                if t := time_of(stamp.get(s["name"])):
                    s["start_utc"] = news.utc(t)
        else:
            notes.append("The race is not in the calendar of Jolpica. It may have been cancelled.")
    rows = desk.open("sessions", year=season) if not live(desk, sessions) else None
    if found := meeting(rows or [], race, start):
        sessions = [dict(name=NAMES[r["session_name"]], start_utc=news.utc(time_of(r["date_start"]) or start), end=r["date_end"], cancelled=bool(r.get("is_cancelled"))) for r in found]
        keys = {NAMES[r["session_name"]]: r["session_key"] for r in found}
        day = sessions[-1]["start_utc"][:10]
        if day != start.date().isoformat() and not any(day in n for n in notes):
            notes.append(f"OpenF1 gives {day} as the date of the race. The calendar said {start.date()}.")
        missing = {s["name"] for s in race["sessions"]} - keys.keys()
        if missing and "race" in keys and len(found) < 5:
            sessions = sorted(sessions + [s | dict(end=None, cancelled=False) for s in race["sessions"] if s["name"] in missing], key=lambda s: s["start_utc"] or "")
    out = []
    for s in sessions:
        begin = time_of(s["start_utc"])
        end = time_of(s["end"]) or (begin + timedelta(hours=LENGTH[s["name"]]) if begin else None)
        out.append(dict(name=s["name"], start_utc=s["start_utc"], state="cancelled" if s["cancelled"] else "unknown" if end is None else "done" if desk.now >= end else "waiting", end=end))
    return out, keys, any(s["name"] in ("sprint", "sprint_qualifying") for s in out)


def live(desk: Desk, sessions: list[dict[str, Any]]) -> bool:
    """During a session, and half an hour around it, OpenF1 serves paying users only. It is not even asked then."""
    for s in sessions:
        begin = time_of(s["start_utc"])
        if begin and begin - timedelta(minutes=30) <= desk.now <= begin + timedelta(hours=LENGTH[s["name"]]) + SETTLE and not s.get("cancelled"):
            desk.down.add("open")
            desk.note("OpenF1", "https://openf1.org", "failed", f"not asked, because {s['name'].replace('_', ' ')} is running or has just ended and live data are not free")
            return True
    return False


def ms(v: Any) -> int | None:
    """A lap time in seconds, or as 1:23.456, in milliseconds."""
    if isinstance(v, str):
        try:
            minutes, _, seconds = v.rpartition(":")
            v = 60 * int(minutes or 0) + float(seconds)
        except ValueError:
            return None
    return round(1000 * v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 30 < v < 600 else None


def results(desk: Desk, sessions: list[dict[str, Any]], keys: dict[str, int], race: dict[str, Any], entries: list[dict[str, Any]], old: State | None, notes: list[str]) -> tuple[dict[str, Any], dict[str, str], list[dict[str, Any]]]:
    """Results of the finished sessions, when each was read, and the drivers of the newest session in which the race drivers take part."""
    out, read = dict((old or {}).get("results", {})), dict((old or {}).get("results_read", {}))
    lineup, season = list((old or {}).get("lineup", [])), race["season"]
    teams = list(dict.fromkeys(e["constructor_id"] for e in entries))
    for s in sessions:
        name = s["name"]
        if s["state"] != "done" or desk.now < s["end"] + SETTLE or (name in read and name in out and (time_of(read[name]) or desk.now) > s["end"] + FINAL):
            continue
        if name in keys:
            who = {}
            for d in desk.open("drivers", session_key=keys[name]) or []:
                if person := identify(d["driver_number"], d.get("name_acronym"), d.get("full_name"), entries, season):
                    who[d["driver_number"]] = person | dict(number=d["driver_number"], code=d.get("name_acronym") or "", constructor_id=team_of(d.get("team_name"), teams))
            rows = desk.open("session_result", session_key=keys[name]) if who else None
            if who and not rows and name.startswith("fp") and "open" not in desk.down:  # no result yet, so the best lap of each car is taken from the laps
                rows = best_laps(desk.open("laps", session_key=keys[name]) or [])
            table = [row(name, r, who[r["driver_number"]]["driver_id"]) for r in rows or [] if r["driver_number"] in who]
            if lost := len(rows or []) - len(table):
                notes.append(f"{lost} cars of {name} have a number that OpenF1 does not explain. They are left out.")
            if table:
                out[name], read[name] = table, news.utc(desk.now)
            if len(who) >= 18 and not name.startswith("fp") and all(w["constructor_id"] for w in who.values()):
                lineup = [w | dict(session=name, since=s["start_utc"]) for w in who.values()]
        if name in ("qualifying", "race"):
            for r in desk.jolpica(f"{season}/{race['jolpica_round']}/{'results' if name == 'race' else name}/") or []:
                table = []
                for q in r.get("Results" if name == "race" else "QualifyingResults", []):
                    d = q["Driver"]
                    person = identify(int(q["number"]) if str(q.get("number")).isdigit() else None, d.get("code"), f"{d.get('givenName', '')} {d.get('familyName', '')}", entries, season)
                    if person and str(q.get("position")).isdigit():
                        table.append(dict(driver_id=person["driver_id"], position=int(q["position"])) | (dict(laps=int(q.get("laps") or 0)) if name == "race" else dict(q1_ms=ms(q.get("Q1")), q2_ms=ms(q.get("Q2")), q3_ms=ms(q.get("Q3")))))
                if table and r["date"] == (sessions[-1]["start_utc"] or race["date"])[:10]:
                    if name in out and out[name] and table[0]["driver_id"] != out[name][0]["driver_id"]:
                        notes.append(f"OpenF1 and Jolpica name different leaders of {name}. Jolpica is used.")
                    out[name], read[name] = table, news.utc(desk.now)
    return out, read, lineup


def best_laps(laps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cars: dict[int, list[dict[str, Any]]] = {}
    for lap in laps:
        cars.setdefault(lap["driver_number"], []).append(lap)
    rows = [dict(driver_number=n, number_of_laps=len(v), duration=min((x["lap_duration"] for x in v if x.get("lap_duration") and not x.get("is_pit_out_lap")), default=None)) for n, v in cars.items()]
    return sorted(rows, key=lambda r: r["duration"] or 1e9)


def row(name: str, r: dict[str, Any], driver_id: str) -> dict[str, Any]:
    best = r.get("duration")
    if "qualifying" in name:
        q = best if isinstance(best, list) and len(best) == 3 else [None] * 3
        return dict(driver_id=driver_id, position=r.get("position"), q1_ms=ms(q[0]), q2_ms=ms(q[1]), q3_ms=ms(q[2]))
    if name in ("sprint", "race"):
        return dict(driver_id=driver_id, position=r.get("position"), laps=r.get("number_of_laps"))
    return dict(driver_id=driver_id, best_ms=ms(best), laps=r.get("number_of_laps"))


def drivers_now(entries: list[dict[str, Any]], lineup: list[dict[str, Any]], facts: list[news.Fact], race: dict[str, Any]) -> list[dict[str, Any]]:
    """Who is expected to race: the entry list of the season, then who really drove in this weekend's qualifying, then stand-ins from usable news that is newer."""
    out, since = [dict(e) for e in entries], ""
    if lineup:
        out, since = [{k: w[k] for k in ("driver_id", "constructor_id", "number", "code", "name", "new")} | dict(source=f"OpenF1, drivers of {w['session'].replace('_', ' ')}") for w in lineup], lineup[0]["since"]
    moves = [f for f in facts if f["usable"] and f["kind"] == "substitution" and (f["published_utc"] or "") > since]
    seat = {f["replaces"]: next((e for e in out if e["driver_id"] == f["replaces"]), None) for f in moves}
    known = {e["driver_id"]: e for e in entries}
    for f in moves:
        place = seat[f["replaces"]]
        if place is None:
            continue
        who, name = f["stand_in"]
        out = [e for e in out if e["driver_id"] != who and e is not place]
        own = known.get(who, {})
        out.append(dict(driver_id=who, constructor_id=place["constructor_id"], number=own.get("number"), code=own.get("code") or news.surname(name)[:3].upper(), name=name, new=own.get("new", False), source=f"{f['source']['name']}, {f['published_utc'][:10]}"))
    return sorted(out, key=lambda e: [x["constructor_id"] for x in entries].index(e["constructor_id"]))


def starting(desk: Desk, sessions: list[dict[str, Any]], keys: dict[str, int], tables: dict[str, Any], entries: list[dict[str, Any]], facts: list[news.Fact], old: State | None, notes: list[str]) -> list[dict[str, Any]] | None:
    """The grid from OpenF1. Its documentation does not say whether it belongs to the race or to qualifying, so both are asked.

    A grid that is just the qualifying order, while a penalty is known, was made too early and is not taken for the official one."""
    kept, q = (old or {}).get("grid"), next((s for s in sessions if s["name"] == "qualifying"), None)
    if not q or q["state"] != "done" or desk.now < q["end"] + SETTLE:
        return kept
    who = {e["number"]: e["driver_id"] for e in entries if e["number"] is not None}
    for name in ("race", "qualifying"):
        rows = [r for r in (desk.open("starting_grid", session_key=keys[name]) if name in keys else None) or [] if r.get("position") is not None and r["driver_number"] in who]
        grid = sorted((dict(driver_id=who[r["driver_number"]], position=r["position"]) for r in rows), key=lambda g: g["position"])
        if len(grid) < 15 or len({g["position"] for g in grid}) < len(grid):
            continue
        order = [r["driver_id"] for r in sorted(tables.get("qualifying", ()), key=lambda r: r["position"] or 99)]
        if [g["driver_id"] for g in grid] == order[:len(grid)] and any(f["kind"] == "grid_penalty" and not f["why_not"] for f in facts):
            notes.append("OpenF1 shows the qualifying order as the grid although a penalty is known. It is not taken for the official grid.")
            return kept
        return grid
    return kept


def weather(desk: Desk, race: dict[str, Any], start: datetime | None, old: State | None, notes: list[str]) -> dict[str, Any] | None:
    """The hours of the race. Rain of an hour is the sum of the 60 minutes before its time stamp."""
    kept = (old or {}).get("weather")
    if start is None or desk.now >= start:
        return kept
    if start - desk.now > AHEAD:
        notes.append("The weather forecast reaches 15 days ahead, so there is none yet.")
        return None
    first = start.replace(minute=0, second=0, microsecond=0)
    query = dict(latitude=race["lat"], longitude=race["lon"], hourly=",".join(HOURLY), wind_speed_unit="ms", timezone="GMT", start_date=first.date().isoformat(), end_date=(first + timedelta(hours=3)).date().isoformat())
    test = os.getenv("PITWALL_TEST_SERVER")
    archive.base("open")  # refuses a test server that is not on this computer
    data = desk.get("meteo", (test.rstrip("/") + "/v1/forecast" if test else METEO) + "?" + urlencode(query, safe=","), wrong_weather)
    if not data:
        moved = kept and time_of(kept.get("race_utc", (old or {}).get("race_utc"))) != start
        return None if moved else kept  # a forecast for another day is worse than none
    hours = {t: k for k, t in enumerate(data["hourly"]["time"])}
    at = lambda name, shift: [data["hourly"][name][hours[t]] for k in shift if (t := (first + timedelta(hours=k)).strftime("%Y-%m-%dT%H:%M")) in hours and data["hourly"][name][hours[t]] is not None]
    air, wind, rain, chance = at("temperature_2m", range(3)), at("wind_speed_10m", range(3)), at("precipitation", range(1, 3)), at("precipitation_probability", range(1, 3))
    mean = lambda v: round(sum(v) / len(v), 1) if v else None
    return dict(source=CREDIT, read_utc=news.utc(desk.now), race_utc=news.utc(start), race=dict(rain_chance=max(chance) / 100 if chance else None, rain_mm=round(sum(rain), 1) if rain else None, air_c=mean(air), wind_ms=mean(wind)))


def headlines(desk: Desk, old: State | None, also: tuple[str, ...], feeds: tuple[news.Feed, ...], start: datetime | None) -> list[dict[str, Any]]:
    """Titles read now, and those behind the facts of earlier runs, because a feed forgets after some days."""
    kept = [{k: f[k] for k in ("title", "source", "published_utc", "read_utc", "status")} for f in (old or {}).get("facts", ())]
    if start and desk.now >= start:
        return kept
    items, report = news.gather(desk.now, also, feeds, desk.client.sleep, desk.say)
    for r in report:
        desk.note(r["name"], r["url"], r["state"], r["note"])
    first = {i["source"]["url"]: i for i in kept}
    return kept + [i for i in items if (i["title"], i["published_utc"]) != (first.get(i["source"]["url"], {}).get("title"), first.get(i["source"]["url"], {}).get("published_utc"))]


# ---------------------------------------------------------------- the whole
def local_feeds() -> tuple[news.Feed, ...]:
    """With a test server set, no real news source may be asked."""
    test = os.getenv("PITWALL_TEST_SERVER")
    return tuple(news.Feed(f.key, f.name, f"{test.rstrip('/')}/feeds/{f.key}", f.status, f.on, f.note, f.form, 0., f.url) for f in news.FEEDS) if test else news.FEEDS


def collect(season: int, rd: int, *, now: datetime | None = None, client: Client | None = None, also: tuple[str, ...] = (), feeds: tuple[news.Feed, ...] | None = None, say: Callable[[str], None] = print) -> State:
    """Ask every source, merge with what is stored, write state.json in one step and return it."""
    race = planned(season, rd) | dict(season=season, jolpica_round=rd)
    now, old, base, notes = (now or datetime.now(timezone.utc)).astimezone(timezone.utc), load(season, rd), calendar(season), list[str]()
    entries = [dict(e) for e in base["entries"]]
    desk = Desk(now, old, client, say)
    file = f"pitwall/season_{season}.json"
    desk.report[file] = dict(name="Calendar and entry list of the season", url=base["sources"][0]["url"], read_utc=base["read_utc"], state="ok", note=f"{file}, taken from the sources it lists")
    sessions, keys, sprint = schedule(desk, race, old, notes)
    last = next(s for s in sessions if s["name"] == "race")
    start = time_of(last["start_utc"])
    over = last["state"] == "cancelled"
    tables, read, lineup = results(desk, sessions, keys, race, entries, old, notes)
    items = headlines(desk, old, also, local_feeds() if feeds is None else feeds, now if over else start)
    about = race | dict(date=(last["start_utc"] or race["date"])[:10], race_utc=last["start_utc"])
    people = entries + [w for w in lineup if w["driver_id"] not in {e["driver_id"] for e in entries}]
    reserves = drivers_known(str(STORE), season)[1]
    facts = news.judge(items, about, people, reserves)
    grid = starting(desk, sessions, keys, tables, drivers_now(entries, lineup, [], race), facts, old, notes) if not over else (old or {}).get("grid")
    facts = news.judge(items, about, people, reserves, grid, tables.get("qualifying"))
    expected = drivers_now(entries, lineup, facts, race)
    here = {e["driver_id"] for e in expected}
    for f in facts:
        if f["usable"] and f["driver_id"] and f["driver_id"] not in here:
            f |= dict(usable=False, why_not="the driver is no longer in the entry list")
    if len(expected) != len(entries):
        notes.append(f"{len(expected)} drivers are expected, the entry list of the season has {len(entries)}.")
    if over:
        notes.append("The race is cancelled.")
    sky = None if over else weather(desk, race, start, old, notes)
    order = {name: None for name in (file, "OpenF1", "Jolpica", "Open-Meteo")}
    sources = {name: desk.report.get(name) or desk.before.get(name) for name in [*order, *desk.report, *desk.before] if name != "Calendar and entry list of the season"}
    state = dict(season=season, round=rd, name=race["name"], circuit_id=race["circuit_id"], race_utc=last["start_utc"], sprint=sprint, read_utc=news.utc(now), sessions=[{k: s[k] for k in ("name", "start_utc", "state")} for s in sessions],
                 entries=expected, results=tables, grid=grid, weather=sky, facts=facts, sources=[s for s in sources.values() if s], notes=notes, results_read=read, session_keys=keys, lineup=lineup)
    archive.write(folder(season, rd) / "state.json", json.dumps(state, ensure_ascii=False, indent=1).encode())
    return state


def lock(state: State, say: Callable[[str], None] = print) -> None:
    """Let the model write its forecast into the chain, if this version has the model. It may refuse, for example after the start."""
    try:
        from . import nextrace  # type: ignore[attr-defined, unused-ignore]
    except ImportError:
        return say("  Tahmin modeli bu sürümde yok, yalnızca bilgiler toplandı.\n  This version has no forecast model, so only the information was gathered.")
    first = next(iter(inspect.signature(nextrace.lock).parameters), "")
    try:
        nextrace.lock(state) if first == "state" else nextrace.lock(state["season"], state["round"])
        say("  Tahmin kaydedildi.\n  The forecast was locked.")
    except Exception as e:  # the gathered information is safe already, so the reason is shown and nothing is lost
        say(f"  Tahmin kaydedilmedi: {e}\n  The forecast was not locked: {e}")


def show(s: State, say: Callable[[str], None] = print) -> None:
    say(f"{s['season']}, {s['round']}. {s['name']}: {s['race_utc'] or 'saat bilinmiyor / time not known'}")
    say(f"  Okundu / read: {s['read_utc']}")
    say("  Seanslar / sessions: " + ", ".join(f"{x['name']} {x['state']}" for x in s["sessions"]))
    say(f"  Sürücü / drivers: {len(s['entries'])}, sonuç / results: {', '.join(s['results']) or '-'}, grid: {'var / known' if s['grid'] else 'yok / not known'}, hava / weather: {'var / known' if s['weather'] else 'yok / not known'}")
    say(f"  Haber / news: {len(s['facts'])}, kullanılabilir / usable: {sum(f['usable'] for f in s['facts'])}")
    for f in s["facts"]:
        say(f"    {'+' if f['usable'] else '-'} {f['title']} [{f['source']['name']}]" + (f" ({f['why_not']})" if f["why_not"] else ""))
    for x in s["sources"]:
        say(f"  {x['name']}: {x['state']}" + (f", {x['note']}" if x["note"] else ""))
    for n in s["notes"]:
        say(f"  ! {n}")


def plan(season: int, rd: int, also: tuple[str, ...], now: datetime, say: Callable[[str], None] = print) -> None:
    race, s = planned(season, rd), load(season, rd)
    done = [x["name"] for x in (s or {}).get("sessions", race["sessions"]) if (t := time_of(x["start_utc"])) and t + timedelta(hours=LENGTH[x["name"]]) + SETTLE <= now]
    say(f"{season}, {rd}. {race['name']}\n  Hiçbir şey indirilmedi. Sorulacak olanlar:\n  Nothing was downloaded. What would be asked:")
    say("  OpenF1: sessions" + "".join(f", {n}" for n in done))
    say("  Jolpica: calendar" + "".join(f", {n}" for n in done if n in ("qualifying", "race")))
    start = time_of((s or race)["race_utc"])
    say("  Open-Meteo: " + ("race hours" if start and now < start <= now + AHEAD else "nothing, the race is over or more than 15 days away"))
    for f in news.FEEDS:
        say(f"  {f.name}: " + ("titles" if f.on or f.key in also else f"off, {f.note}"))


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(prog="python -m pitwall.weekend", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--season", type=int)
    ap.add_argument("--round", type=int)
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--feeds", default="", help="news sources that are off, separated by commas")
    a = ap.parse_args(argv)
    also = tuple(k for k in a.feeds.split(",") if k)
    if set(also) - {f.key for f in news.FEEDS}:
        ap.error("--feeds takes " + ", ".join(f.key for f in news.FEEDS))
    now = datetime.now(timezone.utc)
    try:
        if (a.season is None) != (a.round is None):
            raise InputError("Give --season and --round together.")
        season, rd = (a.season, a.round) if a.season is not None else upcoming(now)
        planned(season, rd)
        if a.plan:
            plan(season, rd, also, now)
            return 0
        if a.status:
            s = load(season, rd)
            if s:
                show(s)
            else:
                print(f"{season}, {rd}: henüz bilgi toplanmadı. NEXT_RACE.cmd dosyasını çalıştırın.\n{season}, {rd}: nothing was gathered yet. Run NEXT_RACE.cmd.")
            return 0
        print("Yarış bilgileri toplanıyor.\nGathering what is known about the race.", flush=True)
        with collector.only_one():
            s = collect(season, rd, also=also, say=lambda t: print(t, flush=True))
        show(s)
        if s["race_utc"] and now < (time_of(s["race_utc"]) or now):
            lock(s)
    except InputError as e:
        print(f"[!] {e.text}")
        return 2
    return int(any(x["state"] != "ok" for x in s["sources"]))


if __name__ == "__main__":
    sys.exit(main())
