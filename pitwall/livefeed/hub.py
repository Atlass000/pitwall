"""One race at a time, followed by the server and sent to every open page.

  GET  /api/v1/raceday          which sources there are, and what runs
  POST /api/v1/raceday          start: {"source": "recorded", "season": 2025, "round": 8, "speed": 20} or {"source": "openf1"}
  POST /api/v1/raceday/stop     stop
  WS   /api/v1/raceday/stream   the picture, then numbered changes. ?stream=ID&after=N goes on after change N

The number belongs to a stream, and a new start of the server begins a new stream. A page that comes back gets the changes it missed. If the server no longer
has them, or if the stream is another one, it gets the whole picture again. Either way nothing is left out.

What is running is written to local/live/now.json, and every forecast to a file beside it. A server that was killed reads both and goes on. The forecasts
that it had made stay as they were.
"""
import asyncio
import contextlib
import json
import logging
import secrets
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Annotated, Any, Literal

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from ..checks import deny
from ..config import LOCAL, InputError, inside
from ..telemetry.raw import when
from . import openf1
from .race import DELAY, WAIT, Race
from .sources import SPEEDS, Recorded, Source

log = logging.getLogger("pitwall")
MOST = 32        # open pages
SLOW = 20.       # seconds a reader may leave a message waiting
TICK = .25       # seconds between two looks at the source
BEAT = 1.        # seconds between two signs of life to the pages
KEEP = 2000      # changes that a page can catch up on. A race has about 20,000 ticks at normal speed, so this is eight minutes
OLD = 12 * 3600  # a run that began longer ago is not taken up again
FILES = 20
WHO = {"recorded": "Recording from the private archive", "openf1": "OpenF1 live access"}


class Hub:
    """Follows one source. `changes` holds what happened, each with its number. `whole` is the sum of all of them."""

    def __init__(self, source: Source, make: Callable[[dict[str, Any], Any], Race], record: Path | None = None) -> None:
        self.source, self.make, self.record = source, make, record
        self.race: Race | None = None
        self.stream, self.seq = secrets.token_hex(6), 0
        self.changes: deque[str] = deque(maxlen=KEEP)
        self.whole: dict[str, Any] = dict(feed=dict(state=source.state, why=source.why), board=[], control=[], laps=[])
        self.news = asyncio.Event()
        self.waits: list[float] = []  # seconds between a message reaching this computer and its change being ready
        self.trouble: str | None = None
        self.again = False  # until the first messages after a restart are read
        self.task = asyncio.ensure_future(self.run())

    async def run(self) -> None:
        while True:
            events = await self.source.next(TICK)
            try:
                if self.race is None and self.source.facts:
                    self.race = await asyncio.to_thread(self.make, self.source.facts, getattr(self.source, "past", None))
                    self.restore()
                if self.race:
                    clock = self.source.clock()
                    await asyncio.to_thread(self.race.apply, events, clock, self.again)
                    self.again &= not events
                    while self.source.steady and (lap := self.race.due(clock)):
                        row = await asyncio.to_thread(self.race.snapshot, lap, clock)
                        self.keep(row)
                        await self.publish(events)  # after a long break the laps appear one by one
                        events, clock = [], self.source.clock()
                    if self.race.over and self.race.facts.get("until"):
                        self.race.facts["until"] = min(self.race.facts["until"], self.race.newest + 1800)
                self.trouble = None
            except Exception:  # one bad message must not end the race for everybody
                if not self.trouble:
                    log.exception("live race: a step failed")
                self.trouble = "A step of the live race failed. The server log has the details. The measured values may stand still."
            await self.publish(events)

    # ------------------------------------------------------------ what pages get
    def picture(self) -> dict[str, Any]:
        race, clock = self.race, self.source.clock()
        out: dict[str, Any] = dict(feed=dict(state=self.source.state, why=self.trouble or self.source.why))
        if race:
            now, lap, distance = race.situation(clock)
            f = race.facts
            # The state is of this moment, the forecast is of the last cut.
            out |= dict(race={k: f[k] for k in ("season", "round", "race", "circuit", "date", "total")} | dict(lights=race.lights, no_forecast=race.why_no_forecast(), form_until=f.get("form_until")),
                        now=dict(state=now, lap=lap, distance=distance, over=race.over), board=race.board(), control=race.control(), weather=race.weather(), laps=[self.lean(row) for _, row in sorted(race.laps.items())],
                        messages=dict(race.count))
        return out

    @staticmethod
    def lean(row: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in row.items() if k not in ("cut_utc", "made_utc")} | dict(waited=round(row["made_utc"] - row["cut_utc"], 1))

    async def publish(self, events: list[Any]) -> None:
        """Compare with what the pages have and send the difference: rows of the table that changed, new messages of race control, new laps."""
        new = await asyncio.to_thread(self.picture)
        old = self.whole
        change: dict[str, Any] = {}
        for k, v in new.items():
            if k == "board":
                before = {r["code"]: r for r in old["board"]}
                rows = [r for r in v if before.get(r["code"]) != r]
                if rows or [r["code"] for r in v] != [r["code"] for r in old["board"]]:
                    change |= dict(board=rows, line=[r["code"] for r in v])
            elif k == "laps":
                if len(v) > len(old["laps"]):
                    change["laps"] = v[len(old["laps"]):]
            elif k == "control":
                if v[:len(old["control"])] == old["control"]:
                    if len(v) > len(old["control"]):
                        change["control"] = v[len(old["control"]):]
                else:  # a late message belongs between older ones
                    change |= dict(control=v, control_again=True)
            elif k != "messages" and v != old.get(k):
                change[k] = v
        self.whole = new
        self.whole.setdefault("board", [])
        self.whole.setdefault("control", [])
        self.whole.setdefault("laps", [])
        if not change:
            return
        self.seq += 1
        first = min((e.wall for e in events if e.wall), default=None)
        ready = time.time()
        if first:
            self.waits = [*self.waits[-4999:], ready - first]
        self.changes.append(json.dumps(dict(type="change", seq=self.seq, got=first, ready=ready, **change), separators=(",", ":"), allow_nan=False))
        self.news.set()
        self.news = asyncio.Event()

    def opening(self) -> str:
        s = self.source
        about = dict(name=s.name, label=WHO[s.name], recording=s.name == "recorded", speed=s.speed, faults=getattr(s, "faults", False), delay=DELAY, wait=WAIT)
        return json.dumps(dict(type="snapshot", stream=self.stream, seq=self.seq, source=about, **self.whole), separators=(",", ":"), allow_nan=False)

    def beat(self) -> str:
        clock = self.source.clock()
        f = self.race.freshness(clock, self.source.speed) if self.race else dict(newest=None, age=None, data="none")
        if self.source.state in ("over", "refused") or (self.race and self.race.over):
            f["data"] = "stopped"
        elif self.source.state == "lost" and f["data"] == "fresh":
            f["data"] = "late"  # whatever its age, more is known to be missing
        return json.dumps(dict(type="beat", seq=self.seq, clock=clock, **f), separators=(",", ":"))

    def after(self, seq: int) -> list[str] | None:
        """The changes behind this number, or None when they are no longer all here."""
        missing = self.seq - seq
        if not 0 <= missing <= len(self.changes):
            return None
        return list(self.changes)[len(self.changes) - missing:]

    # ------------------------------------------------------------ the record on disk
    def keep(self, row: dict[str, Any]) -> None:
        if self.record:
            with self.record.open("a", encoding="utf8", newline="\n") as f:
                f.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")

    def restore(self) -> None:
        """Forecasts made before a restart. They are read, not made again. Half a line at the end is what a killed server leaves."""
        assert self.race
        if not self.record or not self.record.exists():
            return
        good: list[str] = []
        self.again = True
        for line in self.record.read_text(encoding="utf8").splitlines():
            try:
                row = json.loads(line)
                if row["lap"] != len(good) + 1:
                    break
            except (ValueError, KeyError, TypeError):
                break
            good.append(line)
            self.race.laps[row["lap"]] = row
            self.race.over = bool(row["flag"])
        self.record.write_text("".join(g + "\n" for g in good), encoding="utf8", newline="\n")

    async def close(self) -> None:
        self.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.task
        await self.source.close()


# ---------------------------------------------------------------- what runs on this server
class Stage:
    hub: Hub | None = None
    readers = 0
    lock: asyncio.Lock | None = None


STAGE = Stage()


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["recorded", "openf1"]
    season: int | None = Field(None, ge=2023, le=2100)
    round: int | None = Field(None, ge=1, le=40)
    speed: float = Field(1., ge=SPEEDS[0], le=SPEEDS[1])
    lap: int = Field(0, ge=0, le=200)
    faults: bool = False


def folder() -> Path:
    return LOCAL / "live"


def model(facts: dict[str, Any], past: Any) -> Race:
    from ..api import bundle
    try:
        b = bundle()
    except (OSError, RuntimeError):
        b = None
    if past is not None and len(past):
        last = past.sort_values(["season", "round"]).iloc[-1]
        facts["form_until"] = f"{last.race} {last.season}"
    return Race(facts, past if past is not None and len(past) else None, b)


def archive(session: dict[str, Any]) -> tuple[dict[str, Any], pd.DataFrame | None]:
    """The facts of a live session. The circuit and the results before the race come from the archive on this computer."""
    from ..api import DB, query
    from ..features import NOMINAL
    begin = when(session["date_start"])
    facts = dict(session_key=int(session["session_key"]), season=int(session["year"]), round=0, race=f"Race in {session.get('location') or 'an unnamed place'}", circuit="", date=session["date_start"], total=None, until=begin + 4 * 3600)
    if not DB.exists():
        return facts, None
    c = query("SELECT r.circuit FROM sessions s JOIN races r ON r.session_key = s.session_key WHERE s.circuit_key = ? LIMIT 1", int(session.get("circuit_key") or -1))
    if len(c):
        facts |= dict(circuit=str(c.circuit[0]), total=NOMINAL.get(str(c.circuit[0])))
    past = query("SELECT * FROM results WHERE CAST(date AS DATE) < CAST(? AS DATE)", session["date_start"][:10])
    facts["round"] = int(past[past.season == facts["season"]]["round"].max()) + 1 if (past.season == facts["season"]).any() else 1
    return facts, past


async def begin(start: Start, begun: float | None = None, record: str | None = None) -> Hub:
    from ..api import query
    if start.source == "openf1":
        source: Source = openf1.OpenF1(archive)
    else:
        if start.season is None or start.round is None:
            raise InputError("Choose a season and a round for a recording.")
        season, rd = start.season, start.round
        source = await run_in_threadpool(lambda: Recorded.of(query, season, rd, start.speed, start.lap, start.faults, begun))
    folder().mkdir(parents=True, exist_ok=True)
    begun = begun if begun is not None else getattr(source, "wall", time.time())
    record = record or f"{start.source}-{time.strftime('%Y%m%d-%H%M%S', time.gmtime(begun))}-{secrets.token_hex(2)}.jsonl"
    note = folder() / "now.json"
    part = note.with_suffix(".part")
    part.write_text(json.dumps(dict(start=start.model_dump(), begun=begun, record=record)), encoding="utf8")
    part.replace(note)
    for file in sorted(folder().glob("*.jsonl"), key=lambda f: f.stat().st_mtime)[:-FILES]:
        file.unlink(missing_ok=True)
    return Hub(source, model, inside(folder(), record))


async def change(start: Start | None, **more: Any) -> None:
    """Start or stop, one at a time."""
    STAGE.lock = STAGE.lock or asyncio.Lock()
    async with STAGE.lock:
        new = await begin(start, **more) if start else None  # if this fails, the old one goes on
        old, STAGE.hub = STAGE.hub, new
        if old:
            await old.close()
            old.news.set()
        if not start:
            (folder() / "now.json").unlink(missing_ok=True)


@contextlib.asynccontextmanager
async def life(_: Any) -> AsyncIterator[None]:
    """Take up what ran before the server ended."""
    note = folder() / "now.json"
    try:
        n = json.loads(note.read_text(encoding="utf8"))
        if time.time() - n["begun"] < OLD and Path(n["record"]).name == n["record"]:
            await change(Start(**n["start"]), begun=n["begun"], record=n["record"])
    except FileNotFoundError:
        pass
    except Exception as e:  # the pages must open even if the race cannot go on
        log.warning("the live race of before could not go on: %s", type(e).__name__)
    yield
    hub, STAGE.hub, STAGE.lock = STAGE.hub, None, None
    if hub:
        await hub.close()  # now.json stays, so the next start goes on


router = APIRouter(prefix="/api/v1/raceday", tags=["race day"], lifespan=life)


def sources() -> dict[str, Any]:
    from ..api import DB, NO_TIMING
    try:
        off = None if openf1.login() else openf1.OFF
    except InputError as e:
        off = e.text
    return dict(recorded=dict(ready=DB.exists(), why=None if DB.exists() else NO_TIMING), openf1=dict(ready=off is None, why=off, tested="against an imitation only, never against the real service"))


@router.get("")
def status() -> dict[str, Any]:
    hub = STAGE.hub
    now = None
    if hub:
        waits = sorted(hub.waits)
        now = dict(source=hub.source.name, recording=hub.source.name == "recorded", speed=hub.source.speed, race=hub.source.facts and {k: hub.source.facts[k] for k in ("season", "round", "race")}, state=hub.source.state, why=hub.trouble or hub.source.why, stream=hub.stream, seq=hub.seq,
                   laps=len(hub.whole["laps"]), messages=dict(hub.race.count) if hub.race else {}, server_ms=dict(median=round(1000 * waits[len(waits) // 2], 1), p95=round(1000 * waits[int(.95 * len(waits))], 1), changes=len(waits)) if waits else None)
    return dict(sources=sources(), running=now, readers=STAGE.readers, most_readers=MOST)


def here(request: Request) -> None:
    """Only this computer starts and stops a race. Everybody who can open the page can watch."""
    if not request.client or request.client.host not in ("127.0.0.1", "::1", "testclient"):
        raise HTTPException(403, "A race is started and stopped on the computer that runs Pitwall. This page can only watch.")


@router.post("")
async def begin_race(body: Start, request: Request) -> dict[str, Any]:
    here(request)
    if body.source == "openf1" and (why := sources()["openf1"]["why"]):
        raise HTTPException(409, why)
    await change(body)
    return await run_in_threadpool(status)


@router.post("/stop")
async def stop_race(request: Request) -> dict[str, Any]:
    here(request)
    await change(None)
    return await run_in_threadpool(status)


async def left(ws: WebSocket) -> None:
    while (await ws.receive())["type"] != "websocket.disconnect":
        pass  # a page has nothing to say here


@router.websocket("/stream")
async def stream(ws: WebSocket, stream: Annotated[str | None, Query(max_length=20)] = None, after: Annotated[int | None, Query(ge=0)] = None) -> None:
    """The picture or the missed changes, then every new one, and a beat each second. There is no queue per reader: whoever is slow reads from the shared list."""
    if STAGE.readers >= MOST:
        return await deny(ws, 503, f"{MOST} pages are open, which is the limit. Close one and try again.")
    STAGE.readers += 1
    gone = None
    try:
        await ws.accept()
        gone = asyncio.ensure_future(left(ws))
        send = lambda text: asyncio.wait_for(ws.send_text(text), SLOW)
        beat, name, seq = 0., stream or "", after if after is not None else -1
        while not gone.done():
            hub = STAGE.hub
            if hub is None:
                if name != "none":
                    await send(json.dumps(dict(type="none")))
                    name = "none"
                await asyncio.wait({gone}, timeout=BEAT)
                await send(json.dumps(dict(type="beat", seq=0, data="none", clock=time.time(), newest=None, age=None)))
                continue
            news = hub.news
            missed = hub.after(seq) if name == hub.stream and seq >= 0 else None
            if missed is None:
                text = hub.opening()
                name, seq = hub.stream, hub.seq
                await send(text)
            for text in missed or ():
                await send(text)
                seq += 1
            if time.monotonic() - beat >= BEAT:
                beat = time.monotonic()
                await send(hub.beat())
            if seq < hub.seq or hub is not STAGE.hub:
                continue
            fresh = asyncio.ensure_future(news.wait())
            await asyncio.wait({gone, fresh}, timeout=max(0., beat + BEAT - time.monotonic()), return_when=asyncio.FIRST_COMPLETED)
            fresh.cancel()
    except (WebSocketDisconnect, TimeoutError, RuntimeError):
        pass  # the reader left, or did not read. It may come back with its number
    finally:
        if gone:
            gone.cancel()
        STAGE.readers -= 1
