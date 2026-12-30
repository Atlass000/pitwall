"""What a request may ask for, and how a refusal is worded.

Seasons come from the archive at hand, laps and cars from the race itself (`api.lap_state`, `api.car_state`). A longer race, a bigger grid or a new season
needs no change here.
"""
from collections.abc import Sequence
from typing import Annotated

from fastapi import Request, WebSocket
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError, WebSocketRequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import AfterValidator, Field
from starlette.exceptions import HTTPException

from . import history
from .config import InputError

FIRST_TIMED = 2023  # the provider of the lap times has nothing older


def timed_seasons() -> tuple[int, int]:
    """First and last season with lap times. Without the private archive, the last one is the last season with official results."""
    from . import api
    return api.archive_seasons() if api.DB.exists() else (FIRST_TIMED, history_years()[1])


def history_years() -> tuple[int, int]:
    from .routes_history import store
    if not history.DB.exists():
        import datetime
        return 1950, datetime.date.today().year
    years = store()[0]["races"].year
    return int(years.min()), int(years.max())


def between(value: int, limits: tuple[int, int], what: str = "season") -> int:
    first, last = limits
    if not first <= value <= last:
        raise InputError(f"Choose a {what} from {first} to {last}." if first < last else f"This archive holds only the {what} {first}.")
    return value


Season = Annotated[int, AfterValidator(lambda v: between(v, timed_seasons()))]
Year = Annotated[int, AfterValidator(lambda v: between(v, history_years()))]
Round = Annotated[int, Field(ge=1, le=40)]  # a race every weekend from March to early December makes 40. Whether a round exists is for the archive to say
Code = Annotated[str, Field(pattern="^[A-Z]{3}$")]
Codes = Annotated[str, Field(pattern="^[A-Z]{3}(,[A-Z]{3})*$", max_length=400)]

NAMES = dict(rd="round", q="search text", out="driver to leave out")
HINTS = dict(code="A driver code has three capital letters, for example VER.", codes="Driver codes have three capital letters with commas between them, for example VER,NOR.",
             out="A driver to leave out is written as in the list, for example VER or max-verstappen.", stops="Stops are lap numbers with commas between them, for example 20,45.",
             name="That name is not valid.")


def sentence(error: dict) -> str:
    """One plain sentence for one refused value. The value is never repeated, because it can be anything."""
    place = [str(p) for p in error["loc"] if p not in ("path", "query", "body")]
    field, kind, given = place[-1] if place else "", str(error["type"]), error.get("ctx") or {}
    name = NAMES.get(field, field).replace("_", " ") or "The request body"
    name = name[0].upper() + name[1:]
    if isinstance(given.get("error"), InputError):
        return str(given["error"])
    if kind == "missing":
        return f"{name} is missing."
    if kind.startswith("int_"):
        return f"{name} must be a whole number."
    if kind.startswith(("float_", "finite")):
        return f"{name} must be a number."
    if kind.startswith("bool_"):
        return f"{name} must be true or false."
    if kind in ("greater_than_equal", "less_than_equal"):
        return f"{name} must be {given['ge']:g} or more." if "ge" in given else f"{name} must be {given['le']:g} or less."
    if kind == "literal_error":
        return f"{name} must be {given['expected']}."
    if kind == "string_too_long":
        return f"{name} may have at most {given['max_length']} characters."
    if kind == "json_invalid":
        return "The request body is not valid JSON."
    if kind == "extra_forbidden":
        return "The request has a field that does not exist."
    if not place:
        return "The request body must be a JSON object."
    return HINTS.get(field, f"{name} is not valid.")


def wording(errors: Sequence[dict]) -> str:
    return " ".join(dict.fromkeys(sentence(e) for e in errors[:3]))


async def refused(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    return JSONResponse({"detail": wording(error.errors())}, 422)


async def refused_body(request: Request, error: Exception) -> Response:
    """A body that breaks the JSON reader, for example with thousands of open brackets, is worded like any other bad value."""
    assert isinstance(error, HTTPException)
    return JSONResponse({"detail": "The request body is not valid JSON."}, 422) if error.status_code == 400 else await http_exception_handler(request, error)


async def refused_socket(ws: WebSocket, error: Exception) -> None:
    assert isinstance(error, WebSocketRequestValidationError)
    await deny(ws, 422, wording(error.errors()))


async def deny(ws: WebSocket, status: int, detail: str) -> None:
    """Answer a WebSocket request with a normal HTTP error, which says why. Without that extension the socket closes with a reason."""
    if "websocket.http.response" in ws.scope.get("extensions", {}):
        await ws.send_denial_response(JSONResponse({"detail": detail}, status))
    else:
        await ws.close(1008, detail[:120])
