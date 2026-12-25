"""What is missing, in which order to fetch it, and what that costs. Nothing here touches the network."""
import json
import time
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import raw as archive
from .client import LIMITS
from .raw import when

SMALL = ("stints", "pit", "race_control", "weather")  # wanted first: the models for 2023 and 2024 lack them
ALSO = ("drivers", "position")
NAMES = dict(sessions="calendar", drivers="entry list", laps="lap times", stints="tyres", pit="pit stops", weather="weather", race_control="race control", position="positions", intervals="live gaps",
             car_data="car telemetry", location="car positions")
MONACO = ((2025, 8), (2026, 6), (2024, 8), (2023, 6))  # the 78-lap benchmarks, the two that are wanted first in front
CALENDAR, DAMAGED = "Calendar and results", "Damaged answers that were put aside"
SETTLED = 6 * 3600       # a session is asked for only this long after its end, otherwise a half-finished answer would be kept for good
LATE = 14 * 86400        # an empty answer given this soon after a session is asked for again
BEFORE, AFTER = 300, 120  # seconds around a car's race: the formation lap, and the way back to the pits
STUCK = 600              # how long a car is followed after it began the lap it never finished
# Bytes per driver and minute, measured on 17 drivers for 5 minutes in Melbourne 2025: as sent, as kept (gzip), as a table (Parquet) and in the
# database. The last two were measured with the same samples repeated to two hours, because a small file is mostly overhead.
PER_MINUTE = dict(car_data=(37784, 2730, 2013, 2442), location=(29603, 2858, 2217, 2313))
SECONDS = (.3, .45)      # an answer took about 0.3 s plus 0.45 s per megabyte on the owner's computer, from the time stamps in the archive


@dataclass
class Job:
    group: str
    source: str
    path: str
    params: dict
    label: str
    size: float = 0.       # bytes as sent
    window: tuple | None = None   # seconds since 1970, for high-rate data
    refresh: bool = False
    more: dict = field(default_factory=dict)

    @property
    def url(self):
        return archive.link(self.source, self.path, self.params)


class Index:
    """What the raw folder already holds, looked up by meaning and not by spelling."""

    def __init__(self, raw, ends=None, recheck=False):
        self.whole, self.windows, self.pages, self.bytes, self.years = set(), defaultdict(list), defaultdict(dict), defaultdict(list), {}
        early = lambda i, asked: asked < (ends or {}).get(i.session, 0) + LATE  # nothing there yet is not the same as nothing there
        for i in archive.items(raw):
            asked = when(i.record["retrieved_utc"])
            if i.source == "jol":
                self.pages[i.path.split("/f1/")[1]][int(i.query.get("offset", 0))] = i
            elif i.endpoint == "sessions":
                self.years[int(i.query.get("year", 0))] = asked
            elif i.record.get("records") != 0 or not (recheck or early(i, asked)):
                self.add(i)
                self.bytes[i.endpoint].append(i.record["bytes"])
        for url, f in archive.failures(raw).items():
            i = archive.Item("open", archive.urlsplit(url).path, None, dict(url=url))
            if f["kind"] == "absent" and i.endpoint in NAMES and not (recheck or early(i, when(f["at"]))):
                self.add(i)

    def add(self, i):
        if i.window or i.driver is not None:
            self.windows[i.endpoint, i.session, i.driver].append(i.window or (0., float("inf")))
        else:
            self.whole.add((i.endpoint, i.session))

    def left(self, endpoint, session, driver, low, high):
        """The parts of a time span that no stored answer covers."""
        if (endpoint, session) in self.whole:
            return []
        return subtract((low, high), self.windows[endpoint, session, driver] + self.windows[endpoint, session, None])

    def usual(self, endpoint):
        return float(np.mean(self.bytes[endpoint])) if self.bytes[endpoint] else 30e3


def subtract(need, have):
    """The parts of the interval `need` that the intervals `have` leave open."""
    (low, high), out = need, []
    for a, b in sorted(have):
        if a > low:
            out.append((low, min(a, high)))
        low = max(low, b)
        if low >= high:
            break
    if low < high:
        out.append((low, high))
    return [(a, b) for a, b in out if b - a >= 1]


def cut(low, high, minutes):
    """Windows of at most `minutes`, on whole minutes."""
    step = 60 * minutes
    edges = np.arange(low, high, step).tolist() + [high]
    return list(zip(edges[:-1], edges[1:]))


def spans(laps, results, races):
    """For every race: lights out, and for every car the seconds of its race. All in seconds since 1970.

    Lights out is the winner's last crossing minus the official race time. The stamp of lap 1 would be simpler, but after a red flag on lap 1
    the feed stamps that lap with the restart: 40 minutes late in Monaco 2024 and 26 minutes in Japan 2024.
    """
    out = {}
    laps = laps.assign(start=epoch(laps.date_start), end=epoch(laps.date_start) + laps.lap_duration.to_numpy(float))
    by = dict(tuple(laps.groupby("session_key")))
    for r in races.dropna(subset=["session_key"]).itertuples():
        g, won = by.get(int(r.session_key)), results[(results.season == r.season) & (results["round"] == r.round)].sort_values("position").iloc[0]
        if g is None:
            continue
        timed = g[(g.driver_number == won.driver_number) & (g.lap_number <= won.laps) & g.end.notna()].sort_values("lap_number").end
        finish, official = timed.iloc[-1] if len(timed) else np.nan, won.race_time_ms / 1000
        lights = finish - official if np.isfinite(finish) and np.isfinite(official) else g.start.min()
        cars = {}
        for number, m in g.sort_values("lap_number").groupby("driver_number"):
            last = m.iloc[-1]
            cars[int(number)] = (lights, float(last.end if np.isfinite(last.end) else max(last.start, lights) + STUCK))
        out[int(r.season), int(r.round)] = dict(session=int(r.session_key), race=r.race, lights=float(lights), finish=float(finish), stamp=float(g.start.min()), cars=cars)
    return out


def epoch(column):
    """Time stamps as seconds since 1970, whatever unit pandas chose for them."""
    t = pd.to_datetime(column, utc=True)
    return ((t - pd.Timestamp(0, tz="UTC")) / pd.Timedelta(seconds=1)).to_numpy(float)


def telemetry(index, span, minutes, group, names, label):
    """Car data and positions of one session, one driver after the other, so that a stopped run leaves complete drivers behind."""
    out = []
    for car, (low, high) in sorted(span["cars"].items()):
        low, high = 60 * np.floor((low - BEFORE) / 60), 60 * np.ceil((high + AFTER) / 60)
        for endpoint in ("car_data", "location"):
            for a, b in index.left(endpoint, span["session"], car, low, high):
                for start, end in cut(a, b, minutes):
                    params = {"session_key": span["session"], "driver_number": car, "date>": archive.stamp(start), "date<": archive.stamp(end)}
                    out.append(Job(group, "open", endpoint, params, f"{label}, {names.get(car, car)}, {NAMES[endpoint]} from {archive.stamp(start)[11:16]}", PER_MINUTE[endpoint][0] * (end - start) / 60, (start, end)))
    return out


def jobs(raw, tables, races=None, small=True, high=False, intervals=False, sessions=(), window=30, recheck=False, now=None):
    """Everything that is missing, most wanted first. `tables` maps names to frames of the store. `races` limits the high-rate data."""
    now = now or time.time()
    s = tables["sessions"]
    ends = dict(zip(s.session_key.astype(int), epoch(s.date_end)))
    index = Index(raw, ends, recheck)
    calendar, results, laps = tables["races"].dropna(subset=["session_key"]), tables["results"], tables["laps"]
    title = {(int(r.season), int(r.round)): f"{r.season} {r.race}" for r in calendar.itertuples()}
    out = [Job(DAMAGED, source, path, query, f"{path} {query.get('session_key', '')}".strip(), 50e3) for source, path, query in archive.aside(raw)]
    out += catalogue(index, s, tables["races"], now)
    if small:
        for r in calendar.sort_values(["season", "round"]).itertuples():
            k, name = int(r.session_key), title[int(r.season), int(r.round)]
            wanted = [("laps", "Lap times of races without any")] + [(e, "Tyres, pit stops, race control and weather") for e in SMALL] + [(e, "Entry lists and positions") for e in ALSO]
            out += [Job(group, "open", e, dict(session_key=k), f"{name}, {NAMES[e]}", index.usual(e)) for e, group in wanted if (e, k) not in index.whole]
        out += holes(index, laps, results, calendar, title)
    if intervals:
        out += [Job("Live gaps", "open", "intervals", dict(session_key=int(r.session_key)), f"{title[int(r.season), int(r.round)]}, live gaps", index.usual("intervals"))
                for r in calendar.sort_values(["season", "round"]).itertuples() if ("intervals", int(r.session_key)) not in index.whole]
    for kind in sessions:
        out += others(index, s, kind, now)
    if high:
        every = spans(laps, results, calendar)
        codes = results.set_index(["season", "round"])
        for key in order(every) if races == "all" else [r for r in races or MONACO[:2] if r in every]:
            entry = codes.loc[key]
            out += telemetry(index, every[key], window, f"Car telemetry and positions, {title[key]}", dict(zip(entry.driver_number, entry.code)), title[key])
    first = {j.url for j in out if j.group == DAMAGED}
    out = [j for j in out if j.group == DAMAGED or j.url not in first]
    rank = {g: n for n, g in enumerate(dict.fromkeys([CALENDAR, DAMAGED, "Lap times of races without any", "Tyres, pit stops, race control and weather", "Entry lists and positions",
                                                      "Lap times from Jolpica where OpenF1 has holes", *[j.group for j in out]]))}
    return sorted(out, key=lambda j: rank[j.group])


def order(every):
    """Monaco first, then the newest race first."""
    return [k for k in MONACO if k in every] + [k for k in sorted(every, reverse=True) if k not in MONACO]


def catalogue(index, sessions, races, now):
    """Calendars and official results. A finished season is asked for once, a running one again when a race has been held since."""
    out, this = [], time.gmtime(now).tm_year
    s = sessions.assign(end=epoch(sessions.date_end))
    for year in range(2023, this + 1):
        asked, mine = index.years.get(year), s[s.year == year]
        if asked is None or (now - asked > 86400 and (mine.end.max() > asked if len(mine) else year == this)):
            out.append(Job(CALENDAR, "open", "sessions", dict(year=year), f"{year} calendar", 45e3, refresh=asked is not None))
        held = mine[(mine.session_name == "Race") & ~mine.is_cancelled.fillna(False).astype(bool) & (mine.end + SETTLED < now)]
        if len(held) > int((races.season == year).sum()) or (asked is None and year not in set(races.season)):
            for name in ("results", "driverstandings", "constructorstandings"):
                pages = index.pages.get(f"{year}/{name}/", {})
                offset = max(pages, default=0)  # the last page grows when a race is added, the earlier ones are full
                out.append(Job(CALENDAR, "jol", f"{year}/{name}/", dict(limit=100, offset=offset), f"{year} {name}", 55e3, refresh=offset in pages))
    return out


def holes(index, laps, results, calendar, title):
    """Races in which a car lacks laps that the classification counts. Jolpica may have them."""
    out = []
    group = "Lap times from Jolpica where OpenF1 has holes"
    have = laps.groupby(["session_key", "driver_number"]).lap_number.nunique()
    for r in calendar.itertuples():
        entry = results[(results.season == r.season) & (results["round"] == r.round)]
        lack = sum(max(0, int(x.laps) - int(have.get((int(r.session_key), x.driver_number), 0))) for x in entry.itertuples())
        path = f"{r.season}/{r.round}/laps/"
        if not lack:
            continue
        stored, total = index.pages.get(path, {}), int(entry.laps.sum())
        for offset in range(0, total, 100):  # at most one timing for every classified lap. The real total arrives with the first page
            if offset not in stored:
                out.append(Job(group, "jol", path, dict(limit=100, offset=offset), f"{title[int(r.season), int(r.round)]}, lap times page {offset // 100 + 1}", index_mean(index, "laps/", 6000)))
    return out


def index_mean(index, end, default):
    sizes = [i.record["bytes"] for path, pages in index.pages.items() if path.endswith(end) for i in pages.values()]
    return float(np.mean(sizes)) if sizes else default


KINDS = dict(sprint=("Sprint",), qualifying=("Qualifying", "Sprint Qualifying"), practice=("Practice 1", "Practice 2", "Practice 3"))


def others(index, sessions, kind, now):
    """The small answers of sessions that are not Grands Prix."""
    s = sessions[sessions.session_name.isin(KINDS[kind]) & ~sessions.is_cancelled.fillna(False).astype(bool)].sort_values("date_start")
    s = s[epoch(s.date_end) + SETTLED < now]
    return [Job(f"Other sessions: {kind}", "open", e, dict(session_key=int(r.session_key)), f"{r.year} {r.location} {r.session_name}, {NAMES[e]}", index.usual(e))
            for r in s.itertuples() for e in ("laps", *SMALL, *ALSO) if (e, int(r.session_key)) not in index.whole]


def cost(todo):
    """Requests, bytes as sent, bytes on disk and seconds, for a list of jobs."""
    sent, disk, seconds = sum(j.size for j in todo), 0., 0.
    for j in todo:
        disk += sum(PER_MINUTE[j.path][1:]) / PER_MINUTE[j.path][0] * j.size if j.path in PER_MINUTE else 1.3 * j.size  # plain files plus the tables made from them
    for source, limit in LIMITS.items():
        mine = [j.size for j in todo if j.source == source]
        if mine:
            seconds += limit.seconds(len(mine), SECONDS[0] + SECONDS[1] * float(np.mean(mine)) / 1e6)
    return dict(requests=len(todo), sent=sent, disk=disk, seconds=seconds)


def size(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB" if n >= 1e7 else f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{n / 1e3:.0f} kB"


def duration(s):
    return f"{s / 3600:.1f} hours" if s >= 5400 else f"{max(1, round(s / 60))} min"


def describe(todo):
    """The plan as text, with the arithmetic behind the high-rate sizes."""
    if not todo:
        return ["Nothing is missing for this selection."]
    groups, lines = defaultdict(list), []
    for j in todo:
        groups[j.group].append(j)
    width = max(map(len, groups))
    for g, js in groups.items():
        c = cost(js)
        lines.append(f"  {g:<{width}}  {c['requests']:>6} requests  {size(c['sent']):>8} sent  {size(c['disk']):>8} on disk  {duration(c['seconds']):>9}")
    c = cost(todo)
    lines.append(f"  {'Together':<{width}}  {c['requests']:>6} requests  {size(c['sent']):>8} sent  {size(c['disk']):>8} on disk  {duration(c['seconds']):>9}")
    lines += ["", "How this is worked out"]
    fast = [j for j in todo if j.window]
    if fast:
        for e in ("car_data", "location"):
            m = sum(j.window[1] - j.window[0] for j in fast if j.path == e) / 60
            sent, kept, table, base = PER_MINUTE[e]
            if m:
                lines.append(f"  {NAMES[e]}: {m:,.0f} driver-minutes x {sent:,} bytes = {size(m * sent)} sent. On disk {kept:,} (gzip) + {table:,} (Parquet) + {base:,} (database) bytes = {size(m * (kept + table + base))}")
        lines.append("  The bytes per driver-minute were measured on the archived sample: 17 drivers x 5 minutes of Melbourne 2025.")
    for source in sorted({j.source for j in todo}, reverse=True):
        n = sum(j.source == source for j in todo)
        lines.append(f"  {n:,} requests, one every {LIMITS[source].gap:.1f} s = {duration(LIMITS[source].seconds(n))}. {LIMITS[source].source}.")
    return lines


def tables_from(store, names=("sessions", "races", "results", "laps")):
    from ..etl import load
    return {n: load(n, store) for n in names}


def to_json(todo):
    return json.dumps([dict(group=j.group, url=j.url, label=j.label, bytes=round(j.size)) for j in todo], indent=1)
