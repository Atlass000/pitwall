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

AT_ONCE = max(1, min(2, (os.cpu_count() or 2) - 1))  # always leaves a core for the pages
LINE = 16         # a reader has one or two calculations open. A longer line means that something is wrong
PATIENCE = 30.    # seconds in the line before giving up
BURST, REFILL = 120., 1.  # seconds of calculation an address may use at once, and wins back every second. A replay at full speed uses about half a second per second


class Busy(Exception):
    """Too much work at the moment. `after` is a fair number of seconds to wait."""
    def __init__(self, status: int, detail: str, after: float):
        super().__init__(detail)
        self.status, self.detail, self.after = status, detail, after


class Gate:
    """A fixed number of calculations at a time, first come, first served. Whoever hangs up while waiting is dropped, so old slider steps cost nothing."""

    def __init__(self, at_once: int = AT_ONCE, line: int = LINE, patience: float = PATIENCE):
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


GATE, BUDGET = Gate(), Budget()
REFUSED = {429: 0, 503: 0}


async def turn(request: Request) -> AsyncIterator[None]:
    who = request.client.host if request.client else "unknown"
    try:
        BUDGET.check(who)
        await GATE.enter(request.is_disconnected)
    except Busy as e:
        REFUSED[e.status] += 1
        raise HTTPException(e.status, e.detail, {"Retry-After": str(max(1, round(e.after)))}) from None
    begin = time.perf_counter()
    try:
        yield
    finally:
        GATE.leave()
        BUDGET.charge(who, time.perf_counter() - begin)


# Put this on every endpoint that calculates. "function" frees the place when the answer is ready, not when a slow reader has fetched it.
costly = Depends(turn, scope="function")

CACHES: dict[str, Callable] = {}


def shared(size: int) -> Callable:
    """lru_cache in which parallel callers of the same key wait for one calculation. A plain lru_cache would start it once for each of them."""
    def wrap(fn: Callable) -> Callable:
        cached = lru_cache(maxsize=size)(fn)
        guard, busy = threading.Lock(), {}  # type: ignore[var-annotated]

        @wraps(fn)
        def inner(*key):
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
