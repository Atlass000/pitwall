"""The state of a race, built from messages as they arrive, and the forecast after each lap of the leader.

A message is a full or partial record of one thing, for example lap 12 of car 44. It is filed under the key of that thing, so a repeated message changes
nothing, a corrected one replaces the old values, and the order of arrival does not matter. The provider numbers its messages, and a lower number never
overwrites a higher one.

The forecast after lap k is made with the inputs and the models of the replay pages: `features.frames`, the frozen network, `publish.rows` with its late-race
rule. It reads only what had happened by the cut, 30 seconds after the leader finished the lap. A forecast is made once and never changed afterwards.
"""
import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from .. import publish, serving, state
from ..features import DELAY, FEATURES, form_table, frames
from ..predict import GRUNet, read
from ..telemetry.raw import when
from ..telemetry.schema import LIMITS, wrong

TOPICS = ("drivers", "laps", "stints", "pit", "position", "intervals", "race_control", "weather")
WAIT = 10.   # seconds after the cut in which messages may still arrive. OpenF1 states a delay of about 3 s
QUIET = 75.  # a forecast waits this long after the cut for any sign that the feed is alive. The weather comes once a minute, also under a red flag
AHEAD = 60.  # a message from further in the future has a wrong time
FRESH, LATE = 15., 60.  # seconds. Older than that is late, then stale
TEAMS = {"Red Bull Racing": "red_bull", "Racing Bulls": "rb", "Kick Sauber": "sauber", "Haas F1 Team": "haas"}  # the others only need lower case, see `team`
STOP, STALE = FEATURES.index("stops"), FEATURES.index("stale")
SHOWN = ("win", "podium", "points", "position", "baseline_win")


@dataclass(slots=True)
class Event:
    topic: str
    data: dict[str, Any]
    id: int          # rises with every message of the provider
    wall: float = 0  # when it reached this computer


def team(name: str | None) -> str:
    """The archive's id of a team. A new team gets a new id, which has no past results, as it should be."""
    return TEAMS.get(name or "", (name or "unknown").strip().lower().replace(" ", "_"))


def key(topic: str, d: dict[str, Any]) -> tuple[Any, ...]:
    if topic == "drivers":
        return (d["driver_number"],)
    if topic == "laps":
        return d["driver_number"], d["lap_number"]
    if topic == "stints":
        return d["driver_number"], d["stint_number"]
    if topic == "race_control":
        return d["date"], d.get("message"), d.get("driver_number")
    return (d["date"],) if topic == "weather" else (d["driver_number"], d["date"])


class Race:
    def __init__(self, facts: dict[str, Any], results: pd.DataFrame | None, bundle: dict[str, Any] | None, stopping: Any = None) -> None:
        """`facts`: session_key, season, round, race, circuit, date, total (laps planned, None if unknown). `results`: races before this one, for the form of the drivers.
        `stopping`: a pit model for the comparison with the stored forecasts. The app has none on file, so it shows no pit chance."""
        self.facts, self.results, self.bundle, self.stopping = facts, results, bundle, stopping
        self.rows: dict[str, dict[tuple[Any, ...], tuple[int, dict[str, Any]]]] = {t: {} for t in TOPICS}
        self.count: Counter[str] = Counter()  # what happened to the messages
        self.heard: dict[int, list[float]] = {}     # times of the gap messages of each car
        self.last: dict[str, dict[int, tuple[float, dict[str, Any]]]] = {"position": {}, "intervals": {}}
        self.newest, self.id = -math.inf, 0
        self.ends: dict[int, dict[int, float]] = {}  # lap -> car -> second at which it ended, UTC
        self.laps: dict[int, dict[str, Any]] = {}  # finished snapshots by lap
        self.over = False
        self._form: tuple[Any, pd.DataFrame] | None = None
        self._lights: tuple[float | None] | None = None

    # ------------------------------------------------------------ messages
    def apply(self, events: Iterable[Event], clock: float, again: bool = False) -> None:
        """`again`: a server that started anew reads everything a second time. Its old forecasts had these messages in time."""
        for e in events:
            what = self.take(e, clock)
            self.count["new" if again and what == "too late for a forecast" else what] += 1

    def take(self, e: Event, clock: float) -> str:
        """File one message. Returns what became of it."""
        if e.topic not in TOPICS:
            return "other"
        d = e.data
        try:
            if wrong(e.topic, dict(session_key=self.facts["session_key"]), [d]):
                return "refused"
            date = d.get("date_start" if e.topic == "laps" else "date")
            at = when(str(date)) if date else None
        except (ValueError, TypeError, OverflowError):
            return "refused"
        if at is not None and (at > clock + AHEAD or not math.isfinite(at)):
            return "refused"
        self.id = max(self.id, e.id)
        table, k = self.rows[e.topic], key(e.topic, d)
        old = table.get(k)
        if old and e.id < old[0]:
            return "overtaken"
        new = {**old[1], **d} if old else d
        if old and new == old[1]:
            table[k] = e.id, new
            return "repeated"
        if e.topic == "laps":
            limits: Any = LIMITS["laps"]
            low, high = limits["lap_duration"]
            if new.get("lap_duration") is not None and not low <= new["lap_duration"] <= high:
                new = new | dict(lap_duration=None)  # the archive drops impossible lap times too
        if e.topic == "intervals":  # one every four seconds from every car, so only the last is kept
            times = self.heard.setdefault(d["driver_number"], [])
            if at in times[-50:]:
                return "repeated"
            times.append(float(at or 0))
        else:
            table[k] = e.id, new
        if e.topic in self.last and at is not None and at >= self.last[e.topic].get(d["driver_number"], (-math.inf,))[0]:
            self.last[e.topic][d["driver_number"]] = at, d
        late = False
        if e.topic == "laps":
            self._lights = None
            late = self.timed(*k)
            end, made = self.ends.get(k[1], {}).get(k[0], math.inf), max(self.laps, default=0)
            # The time of a lap is an input too, also when the start of the next lap had already ended it.
            late |= bool(made and end <= self.laps[made]["cut_utc"] and (old is None or any(old[1].get(c) != new.get(c) for c in ("lap_duration", "is_pit_out_lap"))))
            at = at + new["lap_duration"] if at is not None and new.get("lap_duration") and at + new["lap_duration"] <= clock + AHEAD else at
        if at is not None:
            self.newest = max(self.newest, at)
        return "too late for a forecast" if late else "corrected" if old else "new"

    def timed(self, car: int, lap: int) -> bool:
        """Work out again when this lap and the one before it ended. True if a finished forecast would have used it."""
        made, late = max(self.laps, default=0), False
        for k in (lap - 1, lap):
            row = self.rows["laps"].get((car, k))
            if not row or k < 1:
                continue
            later = self.rows["laps"].get((car, k + 1))
            ways = [when(later[1]["date_start"])] if later and later[1].get("date_start") else []
            if row[1].get("date_start") and row[1].get("lap_duration"):
                ways.append(when(row[1]["date_start"]) + row[1]["lap_duration"])
            before = self.ends.get(k, {}).pop(car, None)
            if ways:
                self.ends.setdefault(k, {})[car] = min(ways)
            late |= bool(made and before != (min(ways) if ways else None) and min([before or math.inf, *ways]) <= self.laps[made]["cut_utc"])
        return late

    # ------------------------------------------------------------ what follows from them
    @property
    def lights(self) -> float | None:
        """The start of the first lap. Before it, nothing can be measured against it."""
        if self._lights is None:
            self._lights = (min((when(d["date_start"]) for _, d in self.rows["laps"].values() if d.get("date_start")), default=None),)
        return self._lights[0]

    def first(self, lap: int) -> float | None:
        return min(self.ends[lap].values()) if self.ends.get(lap) else None

    def told(self, until: float) -> list[tuple[float, str, str]]:
        """Race control so far, in seconds from lights out."""
        zero = self.lights or when(self.facts["date"])
        rows = sorted((when(d["date"]) - zero, d.get("category") or "", d.get("message") or "") for _, d in self.rows["race_control"].values())
        return [m for m in rows if -4 * 3600 < m[0] <= until - zero]

    def distance(self, until: float) -> int | None:
        total = self.facts["total"]
        return state.distance(total, self.told(until)).known((until - self.lights) if self.lights else 0.) if total else None

    def ended(self, lap: int, cut: float) -> bool:
        """Was this lap the last one? The planned distance is reached, or the chequered flag is out."""
        known = self.distance(cut)
        return bool(known and lap >= known) or any("CHEQUERED FLAG" in m.upper() for _, _, m in self.told(cut))

    def due(self, clock: float) -> int | None:
        """The next lap whose forecast can be made now."""
        lap = max(self.laps, default=0) + 1
        end = self.first(lap)
        if self.over or end is None or clock < end + DELAY + WAIT or (self.newest < end + DELAY and clock < end + DELAY + QUIET):
            return None
        return lap

    def entries(self, cut: float | None = None) -> pd.DataFrame:
        """Who takes part, as the model needs it. The grid is the last order before lights out. With a cut, cars that never started are left out."""
        numbers = sorted({n for n, in self.rows["drivers"]} | {n for n, _ in self.rows["laps"]})
        zero, grid = self.lights, {}
        for (n, _), (_, d) in sorted(self.rows["position"].items(), key=lambda x: when(x[1][1]["date"])):
            if zero is None or when(d["date"]) <= zero:
                grid[n] = d["position"]
        rows = []
        for n in numbers if cut is None else [n for n in numbers if n not in self.absent(cut)]:
            d = self.rows["drivers"].get((n,), (0, {}))[1]  # a number that nobody announced still gets a place
            code = d.get("name_acronym") or f"#{n}"
            rows.append(dict(driver_number=n, code=code, driver=d.get("full_name") or f"Car {n}", constructor=d.get("team_name") or "", constructor_id=team(d.get("team_name")), grid=grid.get(n, 0),
                             driver_id=self.known(code), colour=d.get("team_colour")))
        return pd.DataFrame(rows, columns=["driver_number", "code", "driver", "constructor", "constructor_id", "grid", "driver_id", "colour"])

    def known(self, code: str) -> str:
        """The archive's id of a driver. Someone without an earlier race gets a new one and starts with the form of the team."""
        past = self.results[self.results.code == code].driver_id if self.results is not None else pd.Series(dtype=str)
        return str(past.iloc[-1]) if len(past) else f"new {code}"

    def absent(self, cut: float) -> set[int]:
        """Cars that did not start: no gap was measured between lights out and the first cut, and there is no sector, speed or finished lap. The feed has no word for it."""
        zero, one = self.lights, self.first(1)
        if zero is None or one is None or not any(zero < t <= one + DELAY for ts in self.heard.values() for t in ts):
            return set()
        out = set()
        for n in {n for n, in self.rows["drivers"]} | {n for n, _ in self.rows["laps"]}:
            moved = any(zero < t <= one + DELAY for t in self.heard.get(n, ())) or any(e.get(n, math.inf) <= cut for e in self.ends.values())
            lap = self.rows["laps"].get((n, 1), (0, {}))[1]
            if not moved and not any(lap.get(c) for c in ("duration_sector_1", "duration_sector_2", "i1_speed", "i2_speed")):
                out.add(n)
        return out

    def form(self, entries: pd.DataFrame) -> pd.DataFrame:
        """The form of the drivers before this race. The race itself is added with an empty result, because the table wants a row for everybody in it."""
        assert self.results is not None
        same = tuple(zip(entries.driver_id, entries.constructor_id))
        if self._form is None or self._form[0] != same:
            now = entries.assign(season=9999, round=1, position=1)
            f = form_table(pd.concat([self.results[["season", "round", "driver_id", "constructor_id", "position", "grid"]], now[["season", "round", "driver_id", "constructor_id", "position", "grid"]]], ignore_index=True))
            self._form = same, f[f.order == 9999 * 100 + 1]
        return self._form[1]

    def table(self, cut: float) -> pd.DataFrame:
        """The laps as they stood at the cut: none that began later, and no time of a lap that ended later."""
        rows = []
        for (n, k), (_, d) in sorted(self.rows["laps"].items()):
            start = when(d["date_start"]) if d.get("date_start") else None
            if start is None or start <= cut:
                rows.append((n, k, d.get("date_start"), d.get("lap_duration") if self.ends.get(k, {}).get(n, math.inf) <= cut else None, bool(d.get("is_pit_out_lap"))))
        t = pd.DataFrame(rows, columns=["driver_number", "lap_number", "date_start", "lap_duration", "is_pit_out_lap"])
        return t.assign(date_start=pd.to_datetime(t.date_start, utc=True, format="ISO8601"), lap_duration=t.lap_duration.astype(float))

    def why_no_forecast(self) -> str | None:
        if self.bundle is None or self.results is None:
            return "There is no forecast, because the race archive or the model file is missing on this computer."
        return None if self.facts["total"] else "There is no forecast, because the planned number of laps is not known. The model counts the laps to go."

    # ------------------------------------------------------------ one lap
    def snapshot(self, lap: int, clock: float) -> dict[str, Any]:
        """The race after `lap`: order, gaps, stops, and what the model makes of them."""
        end = self.first(lap)
        assert end is not None and self.lights is not None
        cut, entries, total = end + DELAY, self.entries(end + DELAY), self.facts["total"]
        flag, zero = self.ended(lap, cut), self.lights
        if self.results is not None:
            form = self.form(entries)
        else:
            form = entries[["driver_id"]].assign(form_driver=.4, form_team=.4, form_grid=.4, form_missing=1.)
        d = frames(entries, self.table(cut), self.facts["circuit"], form, upto=cut - zero + 1e-3, total=total or 9999, rule=publish.RULE)
        if len(d["X"]) != lap:
            raise ValueError(f"{len(d['X'])} laps can be rebuilt, {lap} were expected")
        first = [f - zero for k in range(1, lap + 1) if (f := self.first(k)) is not None]
        row = state.timeline(first, self.told(cut), total or 9999, finished=flag)["rows"][-1]
        x = d["X"][-1]
        out = dict(lap=lap, cut=round(cut - zero, 1), cut_utc=cut, made_utc=clock, state=str(row["state"]), distance=row["distance"] if total or flag else None, laps_to_go=row["laps_to_go"] if total or flag else None,
                   flag=flag, codes=d["codes"], order=d["order"][-1].astype(int).tolist(), gap=[round(float(v), 2) for v in x[:, 1]], running=d["alive"][-1].tolist(), stops=x[:, STOP].astype(int).tolist(),
                   absent=[e.get("name_acronym") or f"#{n}" for n in sorted(self.absent(cut)) for e in [self.rows["drivers"].get((n,), (0, {}))[1]]], quiet=self.newest < cut, forecast=None)
        if not flag and not self.why_no_forecast():
            out["forecast"] = self.predict(d)
        self.laps[lap] = out
        self.over = flag
        return out

    def predict(self, d: dict[str, Any]) -> dict[str, Any]:
        """The last row of what `publish.live_rows` gives for the race so far. The network runs without PyTorch, as in serving.py."""
        assert self.bundle is not None
        name, T = self.bundle["chosen"], self.bundle["temperature"]
        model, base = self.bundle["models"][name], self.bundle["models"]["RankGap"]
        now = dict(d, season=self.facts["season"], round=self.facts["round"], **{k: d[k][-1:] for k in ("X", "alive", "order", "cut")})
        if isinstance(model, GRUNet):
            z = ((model.scale(d["X"]) - model.mean) / model.std).clip(-5, 5).astype(np.float32)
            p = read(np.mean([serving.outputs(z, d["alive"], s)[-1:] for s in model.states], 0), now["alive"])
        else:
            p = {k: v[-1:] for k, v in model.predict(d).items()}
        stop = self.stopping.predict(d)[-1:] if self.stopping else np.zeros(now["alive"].shape)
        rows = publish.rows(now, p, T[name], base.predict(now), T["RankGap"], stop, f"{name}, trained on {self.bundle['trained_on']}")
        return dict(kind="predicted", model=rows.model.iloc[0], **{h: rows[h].astype(float).round(5).tolist() for h in (*SHOWN, *(["pit"] if self.stopping else []))})

    # ------------------------------------------------------------ the picture of this moment
    def situation(self, clock: float) -> tuple[str, int, int | None]:
        """State, laps finished by the leader and the distance, as known now."""
        done = 0
        while (end := self.first(done + 1)) is not None and end <= clock:
            done += 1
        total, zero = self.facts["total"], self.lights
        if zero is None:
            told = [m for _, _, m in self.told(clock) if m.upper().startswith(("EXTRA FORMATION LAP", "FORMATION LAP(S) BEHIND"))]
            return ("FORMATION_LAP" if told else "PRE_RACE"), 0, self.distance(clock)
        first = [f - zero for k in range(1, done + 1) if (f := self.first(k)) is not None]
        flag = self.over or bool(done and self.ended(done, clock))
        m = state.follow(first, self.told(clock), state.distance(total or 9999, self.told(clock)), flag)
        return str(m.state), done, self.distance(clock)

    def board(self) -> list[dict[str, Any]]:
        """One row per car with the newest measured values. The forecast is not in it, because it belongs to the last snapshot."""
        cars, lap = self.entries(), max(self.laps, default=0)
        seen = self.laps.get(lap)
        stage: dict[str, tuple[int, bool]] = {c: (o, r) for c, o, r in zip(seen["codes"], seen["order"], seen["running"])} if seen else {}
        absent = set(seen["absent"]) if seen else set()
        by: dict[int, list[dict[str, Any]]] = {}
        for _, (_, d) in sorted(self.rows["laps"].items()):
            by.setdefault(d["driver_number"], []).append(d)
        out = []
        for c in cars.itertuples():
            n, laps = c.driver_number, by.get(c.driver_number, [])
            done = max((d["lap_number"] for d in laps if n in self.ends.get(d["lap_number"], {})), default=0)
            place, gap = self.last["position"].get(n), self.last["intervals"].get(n)
            behind = gap[1].get("gap_to_leader") if gap and self.lights and gap[0] > self.lights else None
            tyre, age = self.tyre(n, laps, done)
            now = "absent" if c.code in absent else "out" if c.code in stage and not stage[c.code][1] else "running"
            time = next((d.get("lap_duration") for d in reversed(laps) if d["lap_number"] == done), None)
            out.append(dict(code=c.code, number=int(n), driver=c.driver, team=c.constructor, colour=c.colour, grid=int(c.grid) or None, place=place[1]["position"] if place else stage.get(c.code, (None,))[0], gap=behind,
                            laps=done, last=time, stops=sum(bool(d.get("is_pit_out_lap")) and d["lap_number"] > 1 for d in laps), tyre=tyre, age=age, now=now))
        rank = {"running": 0, "out": 1, "absent": 2}
        return sorted(out, key=lambda r: (rank[r["now"]], r["place"] or 99, r["number"]))

    def tyre(self, car: int, laps: list[dict[str, Any]], done: int) -> tuple[str | None, int | None]:
        """The set on the car. One record in seven begins a lap before the stop, so a new set counts from the lap that left the pits next to it, and not before it."""
        out = {d["lap_number"] for d in laps if d.get("is_pit_out_lap")}
        begun = max((d["lap_number"] for d in laps), default=0)
        now: tuple[str | None, int | None] = None, None
        for (n, _), (_, s) in sorted(self.rows["stints"].items()):
            if n != car or s.get("lap_start") is None:
                continue
            start = 1 if now[0] is None else next((k for k in (s["lap_start"], s["lap_start"] + 1, s["lap_start"] - 1) if k in out), s["lap_start"] + 2)
            if start <= max(begun, 1):
                now = s.get("compound"), max(done - start + 1, 0) + (s.get("tyre_age_at_start") or 0)
        return now

    def control(self) -> list[dict[str, Any]]:
        zero = self.lights
        rows = sorted((d for _, d in self.rows["race_control"].values()), key=lambda d: (when(d["date"]), d.get("message") or ""))
        return [dict(date=d["date"], at=round(when(d["date"]) - zero) if zero else None, flag=d.get("flag"), message=d.get("message") or "") for d in rows]

    def weather(self) -> dict[str, Any] | None:
        rows = [d for _, d in self.rows["weather"].values()]
        return {k: max(rows, key=lambda d: when(d["date"])).get(k) for k in ("date", "air_temperature", "track_temperature", "rainfall", "wind_speed")} if rows else None

    def freshness(self, clock: float, speed: float = 1.) -> dict[str, Any]:
        """How old the newest measured value is. A recording that plays fast gets the half second between two steps of the server on top."""
        if not math.isfinite(self.newest):
            return dict(newest=None, age=None, data="none")
        age = max(clock - self.newest, 0.)
        slack = (speed - 1) / 2
        return dict(newest=self.newest, age=round(age, 1), data="fresh" if age <= FRESH + slack else "late" if age <= LATE + slack else "stale")
