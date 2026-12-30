"""Polite downloads: one request at a time, inside the provider's limits, with retries that know when to stop.

What an answer means
  again       408, 425, 429, 5xx, a cut connection, a timeout, half an answer. Wait and ask again, longer every time
  absent      404 or 410: the provider has nothing there. Remembered, and not asked again
  refused     401, 402, 403, 407, 451: needs a login, a subscription or another network. Remembered, never worked around
  too big     413, 422 for a time window: ask for a shorter one
  unexpected  a form this program does not know. Not stored
"""
import gzip
import json
import random
import time
import zlib
from collections import deque
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from http.client import HTTPException, IncompleteRead
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .raw import HOSTS

AGAIN, ABSENT, REFUSED, TOO_BIG = {408, 425, 429, 500, 502, 503, 504}, {404, 410}, {401, 402, 403, 407, 451}, {413, 422}
TRIES, FIRST, LONGEST = 6, 2., 120.  # attempts per request, first and longest pause in seconds
PATIENCE = 15 * 60  # a provider that asks for a longer break ends the run instead of keeping a window open for hours
RESERVE = .9  # share of each limit that is used
AGENT = "Pitwall-academic/7"


@dataclass(frozen=True)
class Limit:
    rules: tuple  # (requests, seconds), as the provider states them
    source: str

    @property
    def used(self):
        """What this program allows itself."""
        return [(max(1, int(n * RESERVE)), s) for n, s in self.rules]

    @property
    def gap(self):
        """Seconds between two requests. Rules over a minute are spread evenly, longer ones only cap the total."""
        return max((s / n for n, s in self.used if s <= 60), default=0.)

    def seconds(self, requests, each=0.):
        """How long this many requests take, when an answer takes `each` seconds."""
        return requests * max(self.gap, each) + sum((requests - 1) // n * max(0., s - n * max(self.gap, each)) for n, s in self.used if s > 60)


LIMITS = {
    "open": Limit(((3, 1), (30, 60)), "OpenF1 free tier: 3 requests a second and 30 a minute, read on 2026-12-23, see docs/DATA_SOURCES.md. Live data need the paid tier and are never asked for"),
    "jol": Limit(((1, 1.5), (400, 3600)), "Jolpica keeps its limits in a guide that was not read. These values are slower than the pace that worked for the 59 answers in the archive, one every 1.3 s"),
}


class Trouble(Exception):
    """A request that gave nothing. `kind`: absent, refused, too big, unexpected, failed (every attempt used up) or later (a long break was asked for)."""

    def __init__(self, kind, detail, http=None, attempts=1, wait=None):
        super().__init__(detail)
        self.kind, self.detail, self.http, self.attempts, self.wait = kind, detail, http, attempts, wait


class Pace:
    """Waits for the next free slot. Requests are spread evenly instead of in bursts, and the history is kept in a file,
    so that stopping and starting again does not forget the last hour."""

    def __init__(self, limit, file=None, clock=time.time, sleep=time.sleep):
        self.rules, self.gap = (limit.used, limit.gap) if limit else ([], 0.)
        self.clock, self.sleep, self.file = clock, sleep, file
        self.longest = max((s for _, s in self.rules), default=0.)
        self.past = deque(maxlen=max((n for n, _ in self.rules), default=1))
        if file and self.rules and file.exists():
            try:
                self.past.extend(t for t in json.loads(file.read_text()) if 0 <= clock() - t < self.longest)
            except (ValueError, TypeError):
                pass  # half a file after a power cut only costs the memory of the last minutes

    def due(self):
        """The first moment at which one more request keeps every rule."""
        t = self.past[-1] + self.gap if self.past else 0.
        return max([t, *(self.past[-n] + s for n, s in self.rules if len(self.past) >= n)])

    def wait(self):
        if not self.rules:
            return
        while (pause := self.due() - self.clock()) > 0:
            self.sleep(min(pause, self.longest))
        self.past.append(self.clock())
        if self.file:
            self.file.write_text(json.dumps(list(self.past)))

    def slower(self):
        """The provider said that this is too fast, so believe it for the rest of the run."""
        self.gap = min(self.gap * 1.5, 30.)


def patience(headers, clock=time.time):
    """Retry-After in seconds. It may be a number or a date. None when absent or unreadable."""
    text = (headers.get("Retry-After") or "").strip()
    if not text:
        return None
    try:
        return max(0., float(text))
    except ValueError:
        pass
    try:
        return max(0., parsedate_to_datetime(text).timestamp() - clock())
    except (ValueError, TypeError):
        return None


def ask(url, timeout=90):
    """One request. Returns status, headers and body. A broken connection raises OSError or HTTPException."""
    if not url.startswith(("https://", "http://127.0.0.1", "http://localhost", "http://[::1]")):
        raise ValueError("Only https is used outside this computer")
    r = Request(url, headers={"User-Agent": AGENT, "Accept": "application/json", "Accept-Encoding": "gzip"})  # noqa: S310 - checked above
    try:
        with urlopen(r, timeout=timeout) as answer:  # noqa: S310 - checked above  # nosec B310
            if urlsplit(answer.url).hostname != urlsplit(url).hostname:
                return 451, answer.headers, b"sent on to another site: " + answer.url.encode()[:200]
            body = answer.read()
            return answer.status, answer.headers, gzip.decompress(body) if answer.headers.get("Content-Encoding") == "gzip" else body
    except HTTPError as e:
        with e:
            return e.code, e.headers, e.read(500)


def reason(e):
    """A broken connection in plain words."""
    if isinstance(e, IncompleteRead):
        return "the connection was cut in the middle of the answer"
    inner = getattr(e, "reason", None) or e
    if isinstance(inner, TimeoutError):
        return "no answer in time"
    return f"no connection ({type(inner).__name__}: {str(inner)[:120]})"


class Client:
    def __init__(self, folder=None, say=print, clock=time.time, sleep=time.sleep, seed=None):
        self.folder, self.say, self.clock, self.sleep, self.rng = folder, say, clock, sleep, random.Random(seed)
        self.paces = {}

    def pace(self, source, url):
        """Test servers on this computer have no limit. A real provider always has one."""
        if source not in self.paces:
            limit = LIMITS[source] if urlsplit(url).hostname in HOSTS or urlsplit(url).scheme == "https" else None
            self.paces[source] = Pace(limit, self.folder and self.folder / f"pace-{source}.json", self.clock, self.sleep)
        return self.paces[source]

    def pause(self, attempt, asked=None):
        """Doubling pauses, shortened at random by up to a half so that many users do not come back in step. Never shorter than the provider asked for."""
        longest = min(LONGEST, FIRST * 2 ** attempt)
        return max(self.rng.uniform(longest / 2, longest), asked or 0.)

    def get(self, source, url, check):
        """The body, the parsed data and some facts for the record. `check(data)` returns what is wrong or None."""
        pace = self.pace(source, url)
        for attempt in range(TRIES):
            pace.wait()
            begin, asked, http = self.clock(), None, None
            try:
                http, headers, body = ask(url)
            except (URLError, OSError, HTTPException, EOFError, zlib.error) as e:
                why = reason(e)
                if "Tunnel connection failed: 40" in why:  # the proxy of this network does not allow the provider
                    raise Trouble("refused", why, 403, attempt + 1) from e
            else:
                text = body[:200].decode("utf8", "replace").strip()
                if http == 200:
                    try:
                        data = json.loads(body)
                    except ValueError:
                        if text.startswith("<"):
                            raise Trouble("unexpected", "a web page instead of data", http, attempt + 1) from None
                        why = "only a part of the answer arrived"
                    else:
                        if error := check(data):
                            raise Trouble("unexpected", error, http, attempt + 1)
                        return body, data, dict(seconds=round(self.clock() - begin, 2), attempts=attempt + 1)
                elif http in AGAIN:
                    why, asked = f"HTTP {http}", patience(headers, self.clock)
                    if http == 429:
                        pace.slower()
                        asked = 60. if asked is None and pace.rules else asked
                else:
                    kind = "absent" if http in ABSENT else "refused" if http in REFUSED else "too big" if http in TOO_BIG else "unexpected"
                    raise Trouble(kind, f"HTTP {http}: {text}"[:200], http, attempt + 1)
            if attempt == TRIES - 1:
                raise Trouble("failed", why, http, TRIES)
            pause = self.pause(attempt, asked)
            if pause > PATIENCE:
                raise Trouble("later", f"{why}, and the provider asks for a break of {pause / 60:.0f} minutes", http, attempt + 1, pause)
            self.say(f"    {why}. Trying again in {pause:.0f} s, attempt {attempt + 2} of {TRIES}")
            self.sleep(pause)
