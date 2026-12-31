"""Where the messages come from. Every source gives the same things, so the rest does not know which one it listens to.

`Recorded` plays a race of the private archive as a feed would have sent it. The archive does not say when a value first became public. So the delays are
assumed: 3 seconds, which OpenF1 gives as usual, plus a random part, 8 seconds at most, and messages overtake each other. With `faults` some come twice,
some lap times are wrong at first, and the connection breaks.
"""
import asyncio
import math
import random
import time
from collections.abc import Callable
from typing import Any, Protocol

import pandas as pd

from ..config import InputError
from ..telemetry.raw import when
from ..telemetry.schema import FIELDS
from .race import Event, key

DELAY, SPREAD, MOST = 3., 1., 8.  # seconds: usual delay, mean of the random part, limit
BEFORE = 90.                      # a recording begins this long before lights out
OUTAGES = ((.18, 45.), (.45, 200.), (.72, 20.))  # with `faults`: where in the race the connection breaks, and for how many seconds
SPEEDS = (1., 200.)


class Source(Protocol):
    name: str                      # recorded or openf1
    speed: float
    facts: dict[str, Any] | None   # the race, once it is known
    state: str                     # connecting, connected, lost, waiting, refused, over
    why: str                       # one sentence for the page
    steady: bool                   # False while messages are known to be missing. No forecast is made then

    def clock(self) -> float: ...  # the time of the feed, UTC
    async def next(self, wait: float) -> list[Event]: ...  # what has arrived, or an empty list after `wait` seconds
    async def close(self) -> None: ...


def plain(row: dict[str, Any]) -> dict[str, Any]:
    """A table row as the JSON of the provider: no numpy types, no NaN, times as text."""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if v is None or v is pd.NaT or (isinstance(v, float) and math.isnan(v)):
            out[k] = None
        elif isinstance(v, pd.Timestamp):
            out[k] = v.isoformat()
        else:
            out[k] = v.item() if hasattr(v, "item") else v
    return out


def whole(topic: str, d: dict[str, Any]) -> dict[str, Any]:
    """Only the fields of the provider, and whole numbers as such. Pandas makes 71.0 of 71 when a column has gaps."""
    f = FIELDS[topic]
    return {k: int(v) if f[k][0] == "i" and isinstance(v, float) else bool(v) if f[k][0] == "b" and v is not None else v for k, v in d.items() if k in f}


def happened(ask: Callable[..., pd.DataFrame], session: int) -> list[tuple[float, str, dict[str, Any]]]:
    """Every message of one archived race as (moment, topic, record). A lap is told four times: when it begins, after two sectors, and when it is over."""
    out: list[tuple[float, str, dict[str, Any]]] = []
    get = lambda name: [plain(r) for r in ask(f'SELECT * FROM "{name}" WHERE session_key = ?', session).to_dict("records")]
    laps = {(r["driver_number"], r["lap_number"]): r for r in get("laps")}
    begin = {k: when(r["date_start"]) for k, r in laps.items() if r["date_start"]}
    zero = min(begin.values())
    for (n, k), r in laps.items():
        known, after = begin.get((n, k)), begin.get((n, k + 1))
        start = known if known is not None else after if after is not None else zero
        ways = [t for t in (start + r["lap_duration"] if r["lap_duration"] and known is not None else None, after) if t is not None]
        end = min(ways) if ways else None
        base = {c: r[c] for c in ("meeting_key", "session_key", "driver_number", "lap_number", "date_start", "is_pit_out_lap")}
        out.append((start, "laps", whole("laps", base | dict(lap_duration=None))))
        t, given = start, dict(base)
        for sector, speed in (("duration_sector_1", "i1_speed"), ("duration_sector_2", "i2_speed")):
            if r[sector] or r[speed]:
                t = min(t + (r[sector] or 30.), end if end is not None else math.inf)
                given |= {sector: r[sector], speed: r[speed]}
                out.append((t, "laps", whole("laps", dict(given))))
        if end is not None:
            out.append((end, "laps", whole("laps", {c: v for c, v in r.items() if not c.startswith("segments") and c != "source"})))
    for r in get("stints"):  # the last lap of a stint is not known while it lasts, so it is left out
        start = begin.get((r["driver_number"], r["lap_start"]), zero) if (r["lap_start"] or 1) > 1 else zero - 600
        out.append((start, "stints", whole("stints", {k: v for k, v in r.items() if k != "lap_end"})))
    for topic in ("pit", "position", "race_control", "weather"):
        out += [(when(r["date"]), topic, whole(topic, r)) for r in get(topic)]
    for r in get("intervals"):
        for c in ("gap_to_leader", "interval"):
            if r[c] is None and r.get(c + "_laps"):
                r[c] = f"+{int(r[c + '_laps'])} LAP{'S' if r[c + '_laps'] > 1 else ''}"
        out.append((when(r["date"]), "intervals", whole("intervals", r)))
    out += [(zero - 3600, "drivers", whole("drivers", r)) for r in get("drivers")]
    return sorted(out, key=lambda x: x[0])


def arrivals(told: list[tuple[float, str, dict[str, Any]]], seed: int = 1, faults: bool = False) -> list[tuple[float, Event]]:
    """The same messages in the order in which a reader would get them. The numbers follow the moments, as the provider's do."""
    rng, out, after = random.Random(seed), [], len(told) + 1
    for i, (at, topic, d) in enumerate(told, 1):
        got = at + min(DELAY + rng.expovariate(1 / SPREAD), MOST)
        luck = rng.random() if faults else 1.
        if luck < .02:
            out.append((got + rng.uniform(0, 20), Event(topic, d, i)))
        elif luck < .03 and topic == "laps" and d.get("lap_duration"):  # a wrong time at first, the right one follows
            out.append((got, Event(topic, d | dict(lap_duration=round(d["lap_duration"] + rng.uniform(-2, 2), 3)), i)))
            got, i, after = got + rng.uniform(4, 40), after, after + 1
        out.append((got, Event(topic, d, i)))
    return sorted(out, key=lambda x: x[0])


def names(ask: Callable[..., pd.DataFrame], season: int, rd: int) -> tuple[dict[str, Any], pd.DataFrame]:
    """What is known about a race before it starts, and the results of the races before it."""
    from ..features import scheduled
    e = ask('SELECT * FROM races WHERE season = ? AND "round" = ?', season, rd)
    if e.empty:
        raise InputError("No such race in the archive.")
    r = e.iloc[0]
    if not len(ask("SELECT 1 FROM drivers WHERE session_key = ? LIMIT 1", int(r.session_key))):
        raise InputError("This race has no messages in the archive. Choose one of 2025 or 2026.")
    past = ask('SELECT * FROM results WHERE season < ? OR (season = ? AND "round" < ?)', season, season, rd)
    return dict(session_key=int(r.session_key), season=season, round=rd, race=str(r.race), circuit=str(r.circuit), date=str(r.date), total=scheduled(r.circuit, r.get("planned"))), past


class Recorded:
    name = "recorded"

    @classmethod
    def of(cls, ask: Callable[..., pd.DataFrame], season: int, rd: int, *more: Any) -> "Recorded":
        facts, past = names(ask, season, rd)
        return cls(facts, past, happened(ask, facts["session_key"]), *more)

    def __init__(self, facts: dict[str, Any], past: pd.DataFrame, told: list[tuple[float, str, dict[str, Any]]], speed: float = 1., lap: int = 0, faults: bool = False, begun: float | None = None) -> None:
        """`begun` is the moment, by the clock on the wall, at which the recording was started. A server that starts again goes on where the race is by now."""
        self.facts: dict[str, Any] | None = facts
        self.past = past
        self.speed, self.faults = min(max(speed, SPEEDS[0]), SPEEDS[1]), faults
        starts = sorted(when(d["date_start"]) for _, t, d in told if t == "laps" and d["date_start"] and d["lap_number"] == max(lap, 0) + 1)
        zero = min(when(d["date_start"]) for _, t, d in told if t == "laps" and d["date_start"])
        self.origin = starts[0] - 5 if lap and starts else zero - BEFORE
        self.queue = arrivals(told, seed=facts["season"] * 100 + facts["round"], faults=faults)
        self.end = self.queue[-1][0]
        length = max(t for t, topic, _ in told if topic == "laps") - zero
        self.breaks = [(zero + a * length, zero + a * length + s) for a, s in OUTAGES] if faults else []
        self.wall = begun if begun is not None else time.time()
        self.at, self.state, self.why, self.steady = 0, "connected", "", True
        self.missed: dict[tuple[Any, ...], Event] = {}

    def clock(self) -> float:
        return self.origin + (time.time() - self.wall) * self.speed

    def cut(self, clock: float) -> bool:
        return any(a <= clock < b for a, b in self.breaks)

    def take(self, clock: float) -> list[Event]:
        """What has arrived by now. Messages sent while the connection was broken are lost. After it, the archive of the provider is asked for the newest version of each."""
        out, wall = [], time.time()
        while self.at < len(self.queue) and self.queue[self.at][0] <= clock:
            got, e = self.queue[self.at]
            e.wall = wall
            self.at += 1
            if self.cut(got):
                self.missed[e.topic, key(e.topic, e.data)] = e
            else:
                out.append(e)
        if self.cut(clock):
            self.state, self.steady, self.why = "lost", False, "The connection to the feed is broken. Pitwall tries again."
        elif self.at >= len(self.queue):
            self.state, self.steady, self.why = "over", True, "The recording has ended."
        else:
            self.state, self.steady, self.why = "connected", True, ""
        if self.steady and self.missed:
            fill, self.missed = list(self.missed.values()), {}
            out = [*fill, *out]
        return out

    async def next(self, wait: float) -> list[Event]:
        await asyncio.sleep(wait)
        return self.take(self.clock())

    async def close(self) -> None:
        self.queue = []


