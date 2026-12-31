"""OpenF1's live access: a token, a stream of messages, and the ordinary API for what was missed.

It is off unless the owner of a paid OpenF1 account writes local/openf1.json: {"username": "...", "password": "..."}. An entry "laps" may give the planned
distance of a new circuit. The two secrets are sent to https://api.openf1.org/token only. They are never logged, shown or stored by Pitwall.

Read on 2026-12-31: https://openf1.org/auth.html (token, addresses, message format) and https://openf1.org (limits, what counts as live). See docs/LIVE.md.
This part was tested against an imitation of the service on this computer. It has never run against the real one.
"""
import asyncio
import contextlib
import json
import logging
import ssl
import struct
import time
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import pandas as pd

from ..config import LOCAL, InputError
from ..telemetry.client import AGENT, Limit, Pace
from ..telemetry.raw import when
from .race import TOPICS, Event

log = logging.getLogger("pitwall")
API, STREAM = "https://api.openf1.org", "wss://mqtt.openf1.org:8084/mqtt"
FILE = "openf1.json"
LIMIT = Limit(((6, 1), (60, 60)), "OpenF1 sponsor tier: 6 requests a second and 60 a minute, read on 2026-12-31")
AROUND = 30 * 60  # OpenF1 counts a session as live from 30 minutes before its start until 30 minutes after its end
RENEW = 50 * 60   # a token lasts one hour
ALIVE, SILENT = 25., 60.  # seconds between two signs of life, and without any answer until the connection counts as broken
PAUSES = (1., 2., 5., 10., 20., 30.)
OFF = f"Live access is off, because there is no file local/{FILE}. Live data from OpenF1 cost money and need your own account. docs/LIVE.md says what to write into the file."
UNREAD = f"The file local/{FILE} cannot be read. It must hold a username and a password as JSON, see docs/LIVE.md."


class Refused(Exception):
    """The service says no. Asking again would not help."""


class Login:
    """The two secrets. Printing it shows nothing."""
    __slots__ = ("_name", "_word", "laps")

    def __init__(self, name: str, word: str, laps: int | None = None) -> None:
        self._name, self._word, self.laps = name, word, laps

    def __repr__(self) -> str:
        return "Login(hidden)"

    def form(self) -> bytes:
        return urlencode(dict(username=self._name, password=self._word)).encode()


def login(folder: Path | None = None) -> Login | None:
    """What the owner wrote, None without a file. The text of a broken file is not repeated."""
    file = (folder or LOCAL) / FILE
    if not file.exists():
        return None
    try:
        d = json.loads(file.read_text(encoding="utf-8-sig"))
        name, word, laps = d["username"], d["password"], d.get("laps")
        if not (isinstance(name, str) and name and isinstance(word, str) and word) or not (laps is None or isinstance(laps, int) and 1 <= laps <= 200):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise InputError(UNREAD) from None
    return Login(name, word, laps)


# ---------------------------------------------------------------- questions over HTTPS
class Stay(HTTPRedirectHandler):
    """An answer that points to another address is an error here. The token must not travel on."""

    def redirect_request(self, *_: Any) -> None:
        return None


def home(url: str) -> bool:
    return urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1")


def ask(url: str, token: str | None = None, form: bytes | None = None) -> tuple[Any, float | None]:
    """The JSON of an answer and the time by the server's clock."""
    if not url.startswith("https://") and not home(url):
        raise Refused("Only https is used outside this computer.")
    r = Request(url, data=form, headers={"User-Agent": AGENT, "Accept": "application/json"} | ({"Authorization": f"Bearer {token}"} if token else {}))  # noqa: S310 - checked above
    try:
        with build_opener(Stay).open(r, timeout=20) as answer:
            sent = answer.headers.get("Date")
            return json.loads(answer.read()), parsedate_to_datetime(sent).timestamp() if sent else None
    except HTTPError as e:
        code = e.code
        e.close()
    except (URLError, HTTPException, OSError, ValueError):
        raise ConnectionError("OpenF1 does not answer.") from None
    if code == 404 and not form:
        return [], None  # nothing recorded yet
    if code in (400, 401, 403) and form:
        raise Refused(f"OpenF1 did not accept the user name and password in local/{FILE} (answer {code}).")
    if code in (401, 402, 403):
        raise Refused(f"OpenF1 refuses live data for this account (answer {code}).")
    raise ConnectionError(f"OpenF1 answered with the error {code}.")


# ---------------------------------------------------------------- the few MQTT 3.1.1 messages that a reader needs
def packet(kind: int, body: bytes) -> bytes:
    size, head = len(body), bytearray([kind])
    while True:
        size, digit = divmod(size, 128)
        head.append(digit | (128 if size else 0))
        if not size:
            return bytes(head) + body


def text(value: str) -> bytes:
    raw = value.encode()
    return struct.pack(">H", len(raw)) + raw


def hello(token: str) -> bytes:
    """CONNECT with a clean session. OpenF1 takes any user name and the token as the password."""
    return packet(0x10, text("MQTT") + bytes([4, 0xC2]) + struct.pack(">H", 60) + text(f"pitwall-{time.time_ns():x}"[:23]) + text("pitwall") + text(token))


def subscribe(topics: tuple[str, ...]) -> bytes:
    return packet(0x82, struct.pack(">H", 1) + b"".join(text(f"v1/{t}") + b"\0" for t in topics))


def unpack(buffer: bytearray) -> list[tuple[int, bytes]]:
    """The complete packets at the start of the buffer, which keeps the rest. A packet may lie across two frames, and a frame may hold several."""
    out: list[tuple[int, bytes]] = []
    while len(buffer) >= 2:
        size = shift = 0
        for i in range(1, 5):
            if i >= len(buffer):
                return out
            size |= (buffer[i] & 127) << shift
            shift += 7
            if not buffer[i] & 128:
                break
        else:
            raise ConnectionError("The feed sent something that is not MQTT.")
        if size > 1_000_000:
            raise ConnectionError("The feed sent a message that is too long.")
        if len(buffer) < i + 1 + size:
            return out
        out.append((buffer[0], bytes(buffer[i + 1:i + 1 + size])))
        del buffer[:i + 1 + size]
    return out


def published(head: int, body: bytes) -> tuple[str, bytes]:
    """Topic and content of a PUBLISH packet. Only quality 0 was asked for, but a packet number is skipped if there is one."""
    n = struct.unpack(">H", body[:2])[0]
    return body[2:2 + n].decode("utf8", "replace"), body[2 + n + (2 if head & 6 else 0):]


# ---------------------------------------------------------------- the source
class OpenF1:
    name, speed = "openf1", 1.

    def __init__(self, archive: Callable[[dict[str, Any]], tuple[dict[str, Any], pd.DataFrame | None]], folder: Path | None = None, api: str = API, stream: str = STREAM, limit: Limit = LIMIT, pauses: tuple[float, ...] = PAUSES) -> None:
        """`archive` turns a session of the provider into the facts and the results before it."""
        if login(folder) is None:
            raise InputError(OFF)
        self.archive, self.folder, self.api, self.stream, self.pauses = archive, folder, api, stream, pauses
        self.facts: dict[str, Any] | None = None
        self.past: pd.DataFrame | None = None
        self.state, self.why, self.steady = "connecting", "Connecting to OpenF1.", False
        self.inbox: asyncio.Queue[Event] = asyncio.Queue()
        self.pace, self.token, self.renew = Pace(limit), "", 0.
        self.skew, self.id, self.seen = 0., 0, ""  # server clock minus ours, highest message number, time of the newest gap
        self.until = 0.
        self.reconnects = 0
        self.task = asyncio.ensure_future(self.run())

    def clock(self) -> float:
        return time.time() + self.skew

    async def next(self, wait: float) -> list[Event]:
        await asyncio.sleep(wait)  # messages come in bursts, one step takes them together
        return [self.inbox.get_nowait() for _ in range(self.inbox.qsize())]

    async def close(self) -> None:
        self.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.task

    # ------------------------------------------------------------ connection
    async def run(self) -> None:
        tries = 0
        while True:
            try:
                await self.enter()
                if self.facts is None and not await self.find():
                    await asyncio.sleep(min(600., max(self.until - self.clock(), 5.)))
                    continue
                async for _ in self.listen():
                    tries = 0
                self.state, self.steady, self.why = "over", True, "The session is over, so the live feed was closed."
                return
            except Refused as e:
                self.state, self.steady, self.why = "refused", False, str(e)
                return
            except InputError as e:
                self.state, self.steady, self.why = "refused", False, e.text
                return
            except Exception as e:  # any fault of the network or of the other side: wait and begin again
                reason = str(e) if isinstance(e, ConnectionError) and str(e) else "The connection to OpenF1 broke."
                log.warning("live feed: %s (%s)", reason, type(e).__name__)  # the text of other errors stays out, it could hold an address with secrets
                self.state, self.steady, self.why = "lost", False, reason + " Pitwall tries again."
            self.reconnects += 1
            await asyncio.sleep(self.pauses[min(tries, len(self.pauses) - 1)])
            tries += 1

    async def enter(self) -> None:
        """A token, new when the old one is about to end."""
        if self.token and time.monotonic() < self.renew:
            return
        who = login(self.folder)
        if who is None:
            raise Refused(OFF)
        answer, now = await asyncio.to_thread(ask, self.api + "/token", None, who.form())
        token = answer.get("access_token") if isinstance(answer, dict) else None
        if not isinstance(token, str) or not token:
            raise ConnectionError("OpenF1 gave no token.")
        self.token, self.renew = token, time.monotonic() + min(RENEW, max(60., .8 * float(answer.get("expires_in") or 3600)))
        if now is not None and abs(now - time.time()) > 2:  # the clock of this computer is wrong. Ages and cuts follow the server
            self.skew = now - time.time()

    async def get(self, topic: str, **query: Any) -> list[dict[str, Any]]:
        await asyncio.to_thread(self.pace.wait)
        url = f"{self.api}/v1/{topic}?" + urlencode(query)
        answer, _ = await asyncio.to_thread(ask, url, self.token)
        if not isinstance(answer, list):
            raise ConnectionError("OpenF1 sent an answer that is not a list.")
        return [d for d in answer if isinstance(d, dict)]

    async def find(self) -> bool:
        """The race that is on now. Between races it says when the next one begins."""
        now = self.clock()
        year = datetime.fromtimestamp(now, timezone.utc).year
        races = [s for s in await self.get("sessions", year=year, session_name="Race") if not s.get("is_cancelled") and s.get("date_start") and s.get("date_end")]
        races.sort(key=lambda s: when(s["date_start"]))
        on = next((s for s in races if when(s["date_start"]) - AROUND <= now <= when(s["date_end"]) + 3 * 3600), None)
        if on is None:
            later = next((s for s in races if when(s["date_start"]) > now), None)
            self.until = when(later["date_start"]) - AROUND if later else now + 600
            self.state, self.steady = "waiting", True
            self.why = f"No race is on now. The next one is {later.get('location') or 'not named'}, {when_text(later['date_start'])}." if later else "No race is on now, and OpenF1 lists no later one this year."
            return False
        facts, self.past = await asyncio.to_thread(self.archive, on)
        who = login(self.folder)
        self.facts = facts | (dict(total=who.laps) if who and who.laps else {})
        return True

    async def listen(self) -> AsyncIterator[None]:
        """The stream first, then what was missed, then what came meanwhile. Yields once the connection stands."""
        from websockets.asyncio.client import connect
        assert self.facts is not None
        key, safe = self.facts["session_key"], self.stream.startswith("wss://")
        if not safe and not home(self.stream):
            raise Refused("Only an encrypted connection is used outside this computer.")
        async with connect(self.stream, subprotocols=["mqtt"], ssl=ssl.create_default_context() if safe else None, proxy=None if home(self.stream) else True, max_size=2_000_000, open_timeout=20) as ws:  # type: ignore[list-item]
            buffer = bytearray()

            async def packets() -> list[tuple[int, bytes]]:
                raw = await asyncio.wait_for(ws.recv(), SILENT)
                buffer.extend(raw if isinstance(raw, bytes) else raw.encode())
                return unpack(buffer)

            async def reply(kind: int) -> bytes:
                while True:
                    for head, body in await packets():
                        if head >> 4 == kind:
                            return body
            await ws.send(hello(self.token))
            code = (await reply(2))[1]
            if code:
                self.token = ""  # nosec B105 empty, not a password. Perhaps it ended early, so the next try asks for a new one
                if code in (4, 5) and self.reconnects > 5:
                    raise Refused(f"The live feed of OpenF1 refuses this account (code {code}).")
                raise ConnectionError(f"The live feed of OpenF1 said no (code {code}).")
            await ws.send(subscribe(TOPICS))
            if 128 in (await reply(9))[2:]:
                raise Refused("OpenF1 does not give this account the live messages.")
            held: list[Event] | None = []
            fill = asyncio.ensure_future(self.missed(key))
            alive = asyncio.ensure_future(self.signs(ws))
            begun = asyncio.ensure_future(packets())
            try:
                while True:
                    await asyncio.wait({begun} | ({fill} if held is not None else set()), return_when=asyncio.FIRST_COMPLETED)
                    if held is not None and fill.done():
                        for one in [*fill.result(), *held]:
                            self.inbox.put_nowait(one)
                        held = None
                        self.state, self.steady, self.why = "connected", True, ""
                        yield
                    if begun.done():
                        for head, body in begun.result():
                            if head >> 4 == 3 and (e := self.message(head, body, key)):
                                self.inbox.put_nowait(e) if held is None else held.append(e)
                        begun = asyncio.ensure_future(packets())
                    if self.clock() > self.finish():
                        return
            finally:
                for task in (fill, alive, begun):
                    task.cancel()
                await asyncio.gather(fill, alive, begun, return_exceptions=True)

    def finish(self) -> float:
        assert self.facts is not None
        return float(self.facts["until"])

    @staticmethod
    async def signs(ws: Any) -> None:
        while True:
            await asyncio.sleep(ALIVE)
            await ws.send(b"\xc0\0")

    def message(self, head: int, body: bytes, key: int) -> Event | None:
        """One message of this race. The two extra fields of the stream are taken off, so that it looks like a record of the API."""
        topic, raw = published(head, body)
        topic = topic.removeprefix("v1/")
        try:
            d = json.loads(raw)
            if topic not in TOPICS or not isinstance(d, dict) or d.get("session_key") != key:
                return None
            number = int(d.pop("_id"))
        except (ValueError, TypeError, KeyError):
            return None
        d.pop("_key", None)
        self.id = max(self.id, number)
        if topic == "intervals" and isinstance(d.get("date"), str):
            self.seen = max(self.seen, d["date"])
        return Event(topic, d, number, time.time())

    async def missed(self, key: int) -> list[Event]:
        """Everything of this race so far. These records have no number, so they get the highest one seen before the question: newer messages win, older ones lose.
        Gaps are many, so after a short break only the new ones are asked for."""
        number, since, out = self.id, self.seen, []
        for topic in TOPICS:
            more = {"date>": since[:19]} if topic == "intervals" and since else {}
            rows = await self.get(topic, session_key=key, **more)
            if topic == "intervals" and rows:
                self.seen = max([self.seen, *(str(d.get("date") or "") for d in rows)])
            out += [Event(topic, d, number, time.time()) for d in rows]
        return out


def when_text(date: str) -> str:
    return datetime.fromtimestamp(when(date), timezone.utc).strftime("%d %B %Y at %H:%M UTC")
