"""Running the server: who may ask, what is logged, what is counted, and how it starts and stops.

Every answer carries an X-Request-ID, and the log line of that request carries the same id.
"""
import base64
import hashlib
import json
import logging
import logging.handlers
import os
import re
import secrets
import shutil
import socket
import threading
import time
from bisect import bisect_left
from collections import Counter
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__, limits, system
from .config import LOCAL, REPORTS, STORE

log = logging.getLogger("pitwall")
REQUEST: ContextVar[str] = ContextVar("request", default="-")
STARTED = time.time()
MAX_BODY = 64 * 1024  # the only body this app reads is a form with eight numbers
RUN = LOCAL / "run"   # START.cmd writes here which server is running, STOP.cmd asks it here to end

STRICT = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
HEADERS = {"Content-Security-Policy": STRICT, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin", "Cross-Origin-Opener-Policy": "same-origin"}


# ---------------------------------------------------------------- logs
class Lines(logging.Formatter):
    """One JSON object per line. Quotes and line breaks in a request cannot fake a line, because JSON escapes them."""

    def format(self, record: logging.LogRecord) -> str:
        row = dict(time=datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"), level=record.levelname, request=REQUEST.get(), message=record.getMessage())
        row |= getattr(record, "data", {})
        if record.exc_info:
            row["error"] = self.formatException(record.exc_info)
        return json.dumps(row, ensure_ascii=False, default=str)


def set_up_logging() -> None:
    """JSON to the screen, or to PITWALL_LOG_FILE with only warnings on the screen. Four files of 5 MB at most."""
    root, file = logging.getLogger(), os.getenv("PITWALL_LOG_FILE")
    screen = logging.StreamHandler()
    handlers: list[logging.Handler] = [screen]
    if file:
        Path(file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(file, maxBytes=5_000_000, backupCount=3, encoding="utf8"))
        screen.setLevel(logging.WARNING)
    for h in handlers:
        h.setFormatter(Lines())
    root.handlers[:] = handlers
    root.setLevel(logging.INFO)


# ---------------------------------------------------------------- numbers in the text format of Prometheus
STEPS = (.005, .01, .025, .05, .1, .25, .5, 1., 2.5, 5., 10.)


class Numbers:
    """Counts of answers and their times by route. Routes are templates such as /races/{season}/{rd}, so the table cannot grow with the requests."""

    def __init__(self) -> None:
        self.lock, self.answers, self.times, self.total = threading.Lock(), Counter[tuple[str, str, str]](), Counter[tuple[str, int]](), Counter[str]()

    def add(self, method: str, route: str, status: int, seconds: float) -> None:
        with self.lock:
            self.answers[method, route, str(status)] += 1
            self.times[route, bisect_left(STEPS, seconds)] += 1
            self.total[route] += seconds  # type: ignore[assignment]

    def text(self, gauges: dict[str, tuple[str, dict[str, float]]]) -> str:
        with self.lock:
            answers, times, total = dict(self.answers), dict(self.times), dict(self.total)
        out = ["# HELP pitwall_requests_total Answers sent.", "# TYPE pitwall_requests_total counter"]
        out += [f'pitwall_requests_total{{method="{m}",route="{r}",status="{s}"}} {n}' for (m, r, s), n in sorted(answers.items())]
        out += ["# HELP pitwall_request_seconds Time from the first byte asked to the last byte sent.", "# TYPE pitwall_request_seconds histogram"]
        for r in sorted(total):
            seen = 0
            for i, step in enumerate((*map(str, STEPS), "+Inf")):
                seen += times.get((r, i), 0)
                out.append(f'pitwall_request_seconds_bucket{{route="{r}",le="{step}"}} {seen}')
            out += [f'pitwall_request_seconds_sum{{route="{r}"}} {total[r]:.6f}', f'pitwall_request_seconds_count{{route="{r}"}} {seen}']
        for name, (about, values) in gauges.items():
            out += [f"# HELP pitwall_{name} {about}", f"# TYPE pitwall_{name} gauge", *(f"pitwall_{name}{labels} {v:g}" for labels, v in values.items())]
        return "\n".join(out) + "\n"


NUMBERS = Numbers()


def route_name(scope: Scope) -> str:
    path = getattr(scope.get("route"), "path", None)
    return path if isinstance(path, str) else "files" if "endpoint" in scope else "none"


# ---------------------------------------------------------------- the outer guard
def allowed_hosts() -> set[str]:
    return {"127.0.0.1", "localhost", "::1", "testserver", *filter(None, os.getenv("PITWALL_HOSTS", "").lower().split(","))}


def foreign(headers: Headers) -> str | None:
    """Why this request does not come from Pitwall's own pages, or None.

    Host: a page on the internet can make its own name point to this computer (DNS rebinding). The name it used gives it away.
    Origin: browsers let any page open a WebSocket to this computer and load its answers as pictures or scripts. They do say which page asked.
    Programs such as curl send no Origin. They run with the rights of the user, so there is nothing to protect from them.
    """
    host = headers.get("host", "").lower()
    if re.sub(r":\d+$", "", host).strip("[]") not in allowed_hosts():
        return "Host not allowed"
    origin = headers.get("origin")
    if origin is not None and urlsplit(origin.lower()).netloc != host:
        return "Origin not allowed"
    if headers.get("sec-fetch-site") in ("cross-site", "same-site") and headers.get("sec-fetch-mode") != "navigate":
        return "Origin not allowed"
    return None


class Guard:
    """The outermost layer, for HTTP and WebSocket alike: refuses foreign pages, limits the body, and gives every answer an id, headers, a log line and a count."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers, ident, begin = Headers(scope=scope), secrets.token_hex(4), time.perf_counter()
        token = REQUEST.set(ident)
        seen = dict(status=0, size=0)

        async def reply(message: Message) -> None:
            if message["type"] in ("http.response.start", "websocket.http.response.start"):
                seen["status"] = message["status"]
                h = MutableHeaders(scope=message)
                h["X-Request-ID"] = ident
                if scope["path"].startswith("/assets/") and message["status"] == 200:  # their names change with their content
                    h.setdefault("Cache-Control", "public, max-age=31536000, immutable")
                for name, value in HEADERS.items():
                    h.setdefault(name, value)
            elif message["type"] == "websocket.accept":
                seen["status"] = 101
            await send(message)

        async def counted() -> Message:
            message = await receive()
            seen["size"] += len(message.get("body") or b"")
            if seen["size"] > MAX_BODY:
                raise HTTPException(413, "The request body is too large.")
            return message

        try:
            why = foreign(headers)
            if why:
                await self.refuse(scope, receive, reply, 403, why)
            elif "\0" in scope["path"]:  # names no file, and older versions of the file server stumble over it
                await self.refuse(scope, receive, reply, 404, "Not Found")
            elif (announced := headers.get("content-length", "")).isdigit() and int(announced) > MAX_BODY:
                await self.refuse(scope, receive, reply, 413, "The request body is too large.")
            else:
                await self.app(scope, counted if scope["type"] == "http" else receive, reply)
        except Exception:  # the reader gets no details, the log has all of them
            log.exception("unexpected error", extra=dict(data=dict(path=scope["path"])))
            if not seen["status"]:
                await self.refuse(scope, receive, reply, 500, f"Something went wrong on the server. Its log has the details under request {ident}.")
        finally:
            seconds = time.perf_counter() - begin
            method = scope.get("method", "WS")
            NUMBERS.add(method if method in ("GET", "HEAD", "POST", "OPTIONS", "WS") else "other", route_name(scope), seen["status"], seconds)
            log.info("request", extra=dict(data=dict(method=method, path=scope["path"][:200], query=scope.get("query_string", b"").decode("latin-1")[:200], status=seen["status"], ms=round(1000 * seconds, 1))))
            REQUEST.reset(token)

    @staticmethod
    async def refuse(scope: Scope, receive: Receive, send: Send, status: int, detail: str) -> None:
        if scope["type"] == "http":
            return await JSONResponse({"detail": detail}, status)(scope, receive, send)
        if "websocket.http.response" not in scope.get("extensions", {}):
            return await send({"type": "websocket.close", "code": 1008, "reason": detail[:120]})
        body = json.dumps({"detail": detail}).encode()
        await send({"type": "websocket.http.response.start", "status": status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "websocket.http.response.body", "body": body})


# ---------------------------------------------------------------- health and numbers
router = APIRouter()


def details() -> dict[str, Any]:
    """The part of /health that needs no database."""
    from . import live, registry
    disk = shutil.disk_usage(STORE if STORE.exists() else Path.cwd())
    return dict(uptime_s=round(time.time() - STARTED), memory_mb=round(system.own_memory() / 1e6), disk_free_gb=round(disk.free / 1e9, 1), calculations=dict(running=limits.SHORT.running + limits.LONG.running, waiting=len(limits.SHORT.waiting) + len(limits.LONG.waiting)),
                replays_open=live.PLACES.taken, models=registry.active())


@router.get("/api/v1/registry", tags=["operations"])
def model_registry() -> dict[str, Any]:
    """Every stored model version with its data, scores and checksum, and the log of experiments, failed ones included."""
    from . import registry
    return dict(models=registry.read(), problems=registry.verify(), experiments=registry.experiments())


@router.get("/api/v1/drift", tags=["operations"])
def drift() -> Any:
    """How far the inputs and scores of later seasons moved away from the training races. Made by python -m pitwall.drift."""
    return json.loads((REPORTS / "drift_v7.json").read_text(encoding="utf8"))


@router.get("/metrics", include_in_schema=False)
def metrics() -> PlainTextResponse:
    from . import live
    gauges: dict[str, tuple[str, dict[str, float]]] = dict(
        info=("The running version.", {f'{{version="{__version__}"}}': 1}),
        uptime_seconds=("Seconds since the start.", {"": time.time() - STARTED}),
        memory_bytes=("Memory of the server process.", {"": system.own_memory()}),
        threads=("Threads of the server process.", {"": threading.active_count()}),
        calculations_running=("Calculations running now, by lane.", {'{lane="short"}': limits.SHORT.running, '{lane="long"}': limits.LONG.running}),
        calculations_waiting=("Calculations waiting for their turn, by lane.", {'{lane="short"}': len(limits.SHORT.waiting), '{lane="long"}': len(limits.LONG.waiting)}),
        calculations_refused=("Calculations refused since the start, by status.", {f'{{status="{k}"}}': v for k, v in limits.REFUSED.items()}),
        replays_open=("Open WebSocket replays.", {"": live.PLACES.taken}),
        cache_entries=("Remembered answers by cache.", {f'{{cache="{k}"}}': fn.cache_info().currsize for k, fn in sorted(limits.CACHES.items())}))  # type: ignore[attr-defined]
    return PlainTextResponse(NUMBERS.text(gauges), media_type="text/plain; version=0.0.4; charset=utf-8")


# ---------------------------------------------------------------- the documentation page
SWAGGER = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.36.0/"
SCRIPT = "sha384-fUpRgC19yPykTqzdrUbdAg8NTiu16NEKf9U12J+IJWCg8/1mEI8f2+PEIz60Wyd+"
STYLE = "sha384-z/AtSaOHGn5MJ5auAHXUypohywlIWLBZo1jeGmhdpVIbCnFhxAH92cwdV41oyINc"
BEGIN = "SwaggerUIBundle({ url: '/api/openapi.json', dom_id: '#api', validatorUrl: null })"


@router.get("/api/docs", include_in_schema=False)
def documentation() -> HTMLResponse:
    """The only page that loads code from elsewhere. The version is fixed, and the browser refuses the files if they differ from these checksums (taken from the npm package)."""
    begin = base64.b64encode(hashlib.sha256(BEGIN.encode()).digest()).decode()
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PITWALL API</title>
<link rel="stylesheet" href="{SWAGGER}swagger-ui.css" integrity="{STYLE}" crossorigin="anonymous">
<div id="api"><p>This page needs Swagger UI from cdn.jsdelivr.net. Without an internet connection, read <a href="/api/openapi.json">/api/openapi.json</a>.</p></div>
<script src="{SWAGGER}swagger-ui-bundle.js" integrity="{SCRIPT}" crossorigin="anonymous"></script><script>{BEGIN}</script></html>"""
    return HTMLResponse(page, headers={"Content-Security-Policy": f"default-src 'none'; script-src {SWAGGER} 'sha256-{begin}'; style-src {SWAGGER} 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"})


# ---------------------------------------------------------------- start and stop
class Running:
    """A note in local/run that says which process is the server. While it exists, a request to stop is a file next to it.

    A file works the same on Windows, where a program cannot ask another one politely to end, and it opens no door in the network.
    """

    def __init__(self, port: int, folder: Path = RUN):
        self.file, self.ident = folder / "server.json", secrets.token_hex(8)
        self.stop = folder / f"stop-{self.ident}"
        self.note = dict(pid=os.getpid(), started=system.process_start(os.getpid()), port=port, ident=self.ident, version=__version__)

    def watch(self, end: Any) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps(self.note), encoding="utf8")
        temp.replace(self.file)

        def look() -> None:
            while not self.stop.exists():
                time.sleep(.25)
            log.info("asked to stop")
            end()
        threading.Thread(target=look, daemon=True, name="stop-file").start()

    def close(self) -> None:
        self.stop.unlink(missing_ok=True)
        try:
            if json.loads(self.file.read_text(encoding="utf8"))["ident"] == self.ident:
                self.file.unlink()
        except (OSError, ValueError, KeyError):
            pass


def serve(app: ASGIApp) -> int:
    import uvicorn
    host, port = os.getenv("PITWALL_HOST", "127.0.0.1"), int(os.getenv("PITWALL_PORT", str(system.PORT)))
    set_up_logging()
    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as s:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
        except OSError:
            log.error("Port %d is in use. Pitwall may already be open. Close it, or set PITWALL_PORT to another number.", port)
            return 3
    # A page opens at most six connections. 200 leave room for 32 replays, which count twice, and stop a flood.
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, access_log=False, log_config=None, server_header=False, limit_concurrency=200, h11_max_incomplete_event_size=32_768, timeout_graceful_shutdown=5, ws_max_size=1024, ws_per_message_deflate=False))
    note = Running(port) if os.getenv("PITWALL_NOTE") else None
    if note:
        note.watch(lambda: setattr(server, "should_exit", True))
    try:
        server.run()
    except KeyboardInterrupt:  # Ctrl+C. The server has already closed its connections
        pass
    finally:
        if note:
            note.close()
    return 0 if server.started else 1
