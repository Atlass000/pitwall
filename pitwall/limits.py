"""How much is calculated at once, how much one address may calculate, and what is remembered.

A simulation keeps one processor core busy for one to four seconds, and a page asks for a new one at every step of a slider. Without limits a few impatient
clicks would start dozens of them, and pages would wait behind them.
"""
import asyncio
import os
import threading
import time
from collections import OrderedDict, deque
from collections.abc import AsyncIterator, Callable
from functools import lru_cache, wraps

from fastapi import Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response

LONG_ONES = max(1, min(2, (os.cpu_count() or 2) - 1))  # always leaves a core for the pages
SHORT_ONES = 2
LINE = 16         # a reader has one or two calculations open. A longer line means that something is wrong
PATIENCE = 30.    # seconds in the line before giving up
BURST = float(os.getenv("PITWALL_BUDGET", "300"))  # seconds of calculation an address may use at once. A replay of 78 laps uses about four
REFILL = 1.       # seconds it wins back every second


class Busy(Exception):
    """Too much work at the moment. `after` is a fair number of seconds to wait."""
    def __init__(self, status: int, detail: str, after: float):
        super().__init__(detail)
        self.status, self.detail, self.after = status, detail, after


class Gate:
    """A fixed number of calculations at a time, first come, first served. Whoever hangs up while waiting is dropped, so old slider steps cost nothing."""

    def __init__(self, at_once: int, line: int = LINE, patience: float = PATIENCE):
        self.free, self.line, self.patience = at_once, line, patience
        self.waiting: deque[asyncio.Future] = deque()
        self.running = 0

    async def enter(self, gone: Callable) -> None:
        if self.free and not self.waiting:
            self.free -= 1
            self.running += 1
            return
        if len(self.waiting) >= self.line:
            raise Busy(503, "Pitwall is busy with other calculations. Try again in a few seconds.", 5)
        turn = asyncio.get_running_loop().create_future()
        self.waiting.append(turn)
        end = time.monotonic() + self.patience
        try:
            while not (await asyncio.wait({turn}, timeout=min(.2, self.patience)))[0]:
                if await gone():
                    raise Busy(503, "The request was withdrawn.", 0)
                if time.monotonic() > end:
                    raise Busy(503, "Pitwall is busy with other calculations. Try again in a few seconds.", 5)
        except BaseException:
            if turn.done():  # the place came at the last moment, so pass it on
                self.leave()
            else:
                turn.cancel()
                self.waiting.remove(turn)
            raise

    def leave(self) -> None:
        self.running -= 1
        while self.waiting:
            turn = self.waiting.popleft()
            if not turn.done():
                self.running += 1
                turn.set_result(None)
                return
        self.free += 1


class Budget:
    """Seconds of calculation per address. Counting seconds and not requests lets a replay ask fifty cheap questions, and still stops a script that never pauses."""

    def __init__(self, burst: float = BURST, refill: float = REFILL, keep: int = 256):
        self.burst, self.refill, self.keep = burst, refill, keep
        self.left: OrderedDict[str, tuple[float, float]] = OrderedDict()

    def now(self, who: str) -> float:
        left, at = self.left.get(who, (self.burst, time.monotonic()))
        return min(self.burst, left + (time.monotonic() - at) * self.refill)

    def check(self, who: str) -> None:
        left = self.now(who)
        if left <= 0:
            raise Busy(429, "Too many calculations in a short time. Wait a moment and try again.", 1 - left / self.refill)

    def charge(self, who: str, seconds: float) -> None:
        self.left[who] = (self.now(who) - seconds, time.monotonic())
        self.left.move_to_end(who)
        while len(self.left) > self.keep:
            self.left.popitem(last=False)


BUDGET, REFUSED = Budget(), {429: 0, 503: 0}
# Two lanes. A replay asks at every lap why a chance moved, which takes 0.04 s. In one line with simulations it would wait seconds for them.
SHORT, LONG = Gate(SHORT_ONES), Gate(LONG_ONES)


def lane(gate: Gate) -> Callable:
    async def turn(request: Request) -> AsyncIterator[None]:
        who = request.client.host if request.client else "unknown"
        try:
            BUDGET.check(who)
            await gate.enter(request.is_disconnected)
        except Busy as e:
            REFUSED[e.status] += 1
            raise HTTPException(e.status, e.detail, {"Retry-After": str(max(1, round(e.after)))}) from None
        begin = time.perf_counter()
        try:
            yield
        finally:
            gate.leave()
            BUDGET.charge(who, time.perf_counter() - begin)
    return turn


# One of these belongs on every endpoint that calculates. "function" frees the place when the answer is ready, not when a slow reader has fetched it.
brief = Depends(lane(SHORT), scope="function")
costly = Depends(lane(LONG), scope="function")

CACHES: dict[str, Callable] = {}


def shared(size: int) -> Callable:
    """lru_cache in which parallel callers of the same key wait for one calculation. A plain lru_cache would start it once for each of them."""
    def wrap(fn: Callable) -> Callable:
        cached = lru_cache(maxsize=size)(fn)
        guard, busy = threading.Lock(), {}  # type: ignore[var-annotated]

        @wraps(fn)
        def inner(*key: object) -> object:
            with guard:
                entry = busy.setdefault(key, [threading.Lock(), 0])
                entry[1] += 1
            try:
                with entry[0]:
                    return cached(*key)
            finally:
                with guard:
                    entry[1] -= 1
                    if not entry[1]:
                        del busy[key]
        inner.cache_info, inner.cache_clear = cached.cache_info, cached.cache_clear  # type: ignore[attr-defined]
        if fn.__module__ != "__main__":
            CACHES[f"{fn.__module__.removeprefix('pitwall.')}.{fn.__name__}"] = inner
        return inner
    return wrap


def remembered(size: int) -> Callable:
    """For an endpoint whose answer cannot change while the server runs, because the archive is only read. Keeps the finished text of `size` answers.

    The text is ten times smaller than the same lists in Python, and sending it again needs no work. `plain` is the function itself, for other modules."""
    def wrap(fn: Callable) -> Callable:
        @shared(size)
        @wraps(fn)
        def body(*items: tuple[str, object]) -> bytes:
            return bytes(JSONResponse(jsonable_encoder(fn(**dict(items)))).body)

        @wraps(fn)
        def endpoint(**given: object) -> Response:
            return Response(body(*sorted(given.items())), media_type="application/json")
        endpoint.plain = fn  # type: ignore[attr-defined]
        return endpoint
    return wrap
