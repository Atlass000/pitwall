"""The raw archive: one folder per request, named after the SHA-256 of its URL. collect.py started this layout and it stays readable for it.

raw/<source>/<sha256 of the URL>/latest.json     url, sha256, bytes and time of the current answer
                                <sha256>.json    the answer exactly as it was sent. High-rate answers are kept as .json.gz, ten times smaller
                                history.jsonl    one line for every answer ever received, so that a later revision never hides an earlier one
raw/failures.json                                requests that were refused, had no data or kept failing
Hashes are always taken over the answer as sent, never over the compressed file.
"""
import gzip
import hashlib
import json
import os
import re
import time
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

BASE = dict(open="https://api.openf1.org/v1/", jol="https://api.jolpi.ca/ergast/f1/")
HOSTS = {urlsplit(v).hostname for v in BASE.values()}
HIGH_RATE = ("car_data", "location")  # asked for in time windows, one driver at a time


def base(source):
    """The provider, or a test server on this computer. Nothing else can be set, so the rate limits always meet the real provider."""
    test = os.getenv("PITWALL_TEST_SERVER")
    if not test:
        return BASE[source]
    if urlsplit(test).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("PITWALL_TEST_SERVER must be an address on this computer")
    return test.rstrip("/") + urlsplit(BASE[source]).path


def link(source, path, params=None):
    """The same spelling as collect.py, because the folder name is the hash of this text."""
    return base(source) + path + ("?" + urlencode(params, safe="<>") if params else "")


def tag(url):
    return hashlib.sha256(url.encode()).hexdigest()


def when(text):
    """Any provider time stamp as seconds since 1970."""
    t = datetime.fromisoformat(text)
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Item:
    """One stored answer. `window` is None when the request had no time limits."""
    source: str
    path: str
    folder: Path
    record: dict

    @property
    def endpoint(self):
        return self.path.rstrip("/").split("/")[-1]

    @property
    def query(self):
        return dict(parse_qsl(urlsplit(self.record["url"]).query))

    @property
    def session(self):
        k = self.query.get("session_key", "")
        return int(k) if k.isdigit() else None

    @property
    def driver(self):
        k = self.query.get("driver_number", "")
        return int(k) if k.isdigit() else None

    @property
    def window(self):
        text = unquote(urlsplit(self.record["url"]).query)
        low, high = re.search(r"date>=?([^&]+)", text), re.search(r"date<=?([^&]+)", text)
        return (when(low[1]) if low else 0., when(high[1]) if high else float("inf")) if low or high else None

    def body(self):
        return read(self.folder, self.record)


def items(raw):
    """Every stored answer, without opening the bodies."""
    for source in ("open", "jol"):
        folder = raw / source
        for item in sorted(folder.iterdir()) if folder.exists() else ():
            if (item / "latest.json").exists():
                record = json.loads((item / "latest.json").read_text(encoding="utf8"))
                yield Item(source, urlsplit(record["url"]).path, item, record)


def read(folder, record):
    """The answer as it was sent. A file that no longer matches its hash is refused."""
    plain, packed = (folder / (record["sha256"] + end) for end in (".json", ".json.gz"))
    try:
        body = plain.read_bytes() if plain.exists() else gzip.decompress(packed.read_bytes())
    except (EOFError, zlib.error, gzip.BadGzipFile) as e:
        raise ValueError(f"Hash mismatch for {record['url']}: the file is damaged") from e
    if hashlib.sha256(body).hexdigest() != record["sha256"]:
        raise ValueError(f"Hash mismatch for {record['url']}")
    return body


def write(path, data):
    """All or nothing: a power cut leaves the old file or the new one, never half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".part")
    with temp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    swap(temp, path)


def swap(temp, path):
    for pause in (.1, .4, 1.5, 4, None):  # on Windows a virus scanner or an open page can hold a file for a moment
        try:
            return os.replace(temp, path)
        except PermissionError:
            if pause is None:
                raise
            time.sleep(pause)


def save(raw, source, url, body, **facts):
    """Store an answer. latest.json comes last: without it the answer does not exist, so an interrupted save is simply repeated."""
    folder = raw / source / tag(url)
    digest = hashlib.sha256(body).hexdigest()
    record = dict(url=url, sha256=digest, bytes=len(body), retrieved_utc=datetime.now(timezone.utc).isoformat()) | facts
    if urlsplit(url).path.rstrip("/").split("/")[-1] in HIGH_RATE:
        write(folder / (digest + ".json.gz"), gzip.compress(body, 6, mtime=0))
    else:
        write(folder / (digest + ".json"), body)
    with (folder / "history.jsonl").open("a", encoding="utf8") as f:
        f.write(json.dumps(record) + "\n")
    write(folder / "latest.json", json.dumps(record, indent=2).encode())
    return record


def foreign(item):
    """The host, if an answer did not come from a provider. Test servers leave such answers."""
    host = urlsplit(item.record["url"]).hostname
    return None if host in HOSTS else host


def problem(item):
    """Why a stored answer cannot be trusted, or None."""
    r = item.record
    if not {"url", "sha256", "bytes", "retrieved_utc"} <= set(r):
        return "latest.json lacks a field"
    if tag(r["url"]) != item.folder.name:
        return "the folder name is not the hash of the URL"
    try:
        body = item.body()
    except FileNotFoundError:
        return "the answer itself is missing"
    except ValueError:
        return "the answer does not match its SHA-256"
    if len(body) != r["bytes"]:
        return "the size differs from the record"
    try:
        data = json.loads(body)
    except ValueError:
        return "not valid JSON"
    if not isinstance(data, list) if item.source == "open" else "MRData" not in data:
        return "not the form this provider uses"
    lines = (item.folder / "history.jsonl").read_text(encoding="utf8").splitlines() if (item.folder / "history.jsonl").exists() else []
    if not any(r["sha256"] in line for line in lines):
        return "the answer is not in its own history"
    return None


def set_aside(raw, item):
    """Move a damaged answer out of the way, keeping it, so that it is downloaded again."""
    place = raw / "damaged" / f"{item.source}-{item.folder.name}-{int(time.time())}"
    place.parent.mkdir(parents=True, exist_ok=True)
    os.replace(item.folder, place)
    return place


def aside(raw):
    """Answers that were put aside and have not been replaced yet, as (source, path, query)."""
    out = []
    for file in sorted((raw / "damaged").glob("*/latest.json")):
        source, name, _ = file.parent.name.split("-")
        if not (raw / source / name / "latest.json").exists():
            i = Item(source, "", file.parent, json.loads(file.read_text(encoding="utf8")))
            out.append((source, urlsplit(i.record["url"]).path.split("/v1/" if source == "open" else "/f1/")[1], i.query))
    return out


def failures(raw):
    file = raw / "failures.json"
    return json.loads(file.read_text(encoding="utf8")) if file.exists() else {}


def note_failure(raw, url, **facts):
    """Remember a request that gave nothing, with the evidence. Pass no facts to forget it after a success."""
    known = failures(raw)
    if not facts and url not in known:
        return
    known.pop(url, None)
    if facts:
        known[url] = facts | dict(at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    write(raw / "failures.json", json.dumps(known, indent=1).encode())
