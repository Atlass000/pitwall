"""An archived race as a stream over a WebSocket, one numbered message per lap. This replays the archive. It is not live timing.

The pages do not use it: they load a race once and play it themselves, which is simpler. It is kept small, and settles the rules an authorised live feed would
need: a snapshot, then changes, a number on every message, and going on after a lost connection.

  /api/v1/live/2025/8                   snapshot before the start, then every lap up to the flag
  /api/v1/live/2025/8?lap=40&speed=120  snapshot after lap 40, then on at 120 times race speed
  /api/v1/live/2025/8?after=57          go on after message 57. The missed ones come first, exactly as they were

The number of a message is its lap, so the server has to remember nothing about a reader who left.
"""
import asyncio
import json
import statistics
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from .checks import Round, Season, deny
from .limits import shared

router = APIRouter()
MOST = 32       # open replays. Each holds one socket and a few kB, and nobody watches more windows than that
SLOW = 20.      # seconds a reader may leave a message waiting
LONGEST = 3.    # a red flag stops a race for up to an hour. The replay waits three usual laps at most
NOTE = "A replay of the archive, not live timing."
PREDICTED = ("win", "podium", "points", "position", "baseline_win", "pit")


class Places:
    def __init__(self) -> None:
        self.taken = 0


PLACES = Places()


def story(race: dict[str, Any]) -> list[dict[str, Any]]:
    """One message per row of the timeline, from the grid to the flag. Each holds only what was known at its own moment, 30 s after the leader finished the lap."""
    forecast = race["forecast"]
    out, before = [], float("-inf")
    for row in race["timeline"]["rows"]:
        lap, now = row["lap"], row["at"] if row["at"] is not None else 0.
        said = [m for m in race["messages"] if before < m["date"] <= now]
        weather = next((w for w in reversed(race["weather"]) if w["date"] <= now), None)
        m = dict(type="lap", seq=lap, kind="measured", **{k: row[k] for k in ("lap", "at", "state", "distance", "laps_to_go")}, messages=said, weather=weather)
        if row["forecast"]:
            t = lap - 1  # no tyres here: their records count a car's own laps, and one in ten would show a set before the stop
            m |= dict(order=race["order"][t], gap=race["gap"][t], running=race["alive"][t], stops=race["stops"][t], untimed=[c for k, c in race["untimed"] if k == lap])
            if forecast:
                m["forecast"] = dict(kind="predicted", model=forecast["model"], **{h: forecast[h][t] for h in PREDICTED})
        elif lap:  # the order at the flag is a result, and results have their own address
            m |= dict(type="flag", result=f"/api/v1/races/{race['season']}/{race['round']}/result")
        out.append(m)
        before = now
    return out


def opening(race: dict[str, Any], messages: list[dict[str, Any]], lap: int) -> dict[str, Any]:
    """The snapshot: who is in the race, and everything known after `lap`."""
    grid = [dict(code=e["code"], driver=e["driver"], constructor=e["constructor"], number=e["driver_number"], grid=e["grid"], colour=e["team_colour"]) for e in race["entrants"]]
    return messages[lap] | dict(type="snapshot", archive=True, note=NOTE, season=race["season"], round=race["round"], race=race["race"], circuit=race["circuit"], scheduled=race["timeline"]["scheduled"], codes=race["codes"], entrants=grid,
                                messages=[m for one in messages[:lap + 1] for m in one["messages"]])


@shared(8)  # a race takes about 0.4 MB here. Eight cover four windows and the races just left
def script(season: int, rd: int) -> tuple[dict[str, Any], list[dict[str, Any]], list[str], list[float]]:
    from .api import race_json
    race = json.loads(race_json(season, rd))
    messages = story(race)
    at = [m["at"] for m in messages[1:]]
    laps = [b - a for a, b in zip(at, at[1:])]
    usual = statistics.median(laps) if laps else 90.
    waits = [0., usual, *(min(v, LONGEST * usual) for v in laps)]
    return race, messages, [json.dumps(m, separators=(",", ":")) for m in messages], waits


async def hear(ws: WebSocket) -> str:
    """Wait until the reader leaves or says something. This stream only talks."""
    return "left" if (await ws.receive())["type"] == "websocket.disconnect" else "spoke"


@router.websocket("/api/v1/live/{season}/{rd}")
async def replay(ws: WebSocket, season: Season, rd: Round, lap: Annotated[int | None, Query(ge=0)] = None, after: Annotated[int | None, Query(ge=0)] = None, speed: Annotated[float, Query(ge=1, le=10_000)] = 60.) -> None:
    """`speed` 60 shows a lap of 75 seconds in 1.25 seconds."""
    if PLACES.taken >= MOST:
        return await deny(ws, 503, f"{MOST} replays are open, which is the limit. Close one and try again.")
    PLACES.taken += 1
    listener = None
    try:
        try:
            race, messages, texts, waits = await run_in_threadpool(script, season, rd)
        except HTTPException as e:
            return await deny(ws, e.status_code, str(e.detail))
        last = len(messages) - 1
        if lap is not None and after is not None:
            return await deny(ws, 422, "Give lap for a new replay or after to go on with an old one, not both.")
        if max(lap or 0, after or 0) > last:
            return await deny(ws, 422, f"Choose a lap from 0 to {last}.")
        await ws.accept()
        listener = asyncio.ensure_future(hear(ws))
        now = after if after is not None else lap or 0
        if after is None:
            await asyncio.wait_for(ws.send_text(json.dumps(opening(race, messages, now), separators=(",", ":"))), SLOW)
        for k in range(now + 1, last + 1):
            # Waiting for the clock and for the reader at once, so that a closed window ends here and not a lap later.
            if (await asyncio.wait({listener}, timeout=waits[k] / speed))[0]:
                break
            # There is no queue: the next message is made only when this one is taken. A reader who stops reading is let go.
            await asyncio.wait_for(ws.send_text(texts[k]), SLOW)
        if listener.done() and listener.result() == "left":
            return
        await ws.close(1008 if listener.done() else 1000, "This stream only sends." if listener.done() else "The race is over.")
    except (WebSocketDisconnect, TimeoutError):
        pass  # the reader left, or did not read. Either may come back with `after`
    finally:
        if listener:
            listener.cancel()
        PLACES.taken -= 1
