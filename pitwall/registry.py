"""Which model files are in use, where they came from, and the way back. And a log of experiments that can only grow.

python -m pitwall.registry list                  what is in use
python -m pitwall.registry verify                every file against its checksum
python -m pitwall.registry rollback race_frozen  back to the version before. A number after the name picks another version
python -m pitwall.registry experiments           the log, checked line by line

The model in use is models/<name>. Versions that were replaced are kept in models/versions, so going back needs no training.
"""
import contextlib
import hashlib
import json
import os
import subprocess  # every call below has a fixed command and no shell  # nosec B404
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def write(path: Path, raw: bytes) -> None:
    """All or nothing: a stop halfway leaves the old file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".part")
    temp.write_bytes(raw)
    temp.replace(path)


# ---------------------------------------------------------------- models
def read() -> dict[str, Any]:
    file = config.MODELS / "registry.json"
    return dict(json.loads(file.read_text(encoding="utf8"))) if file.exists() else {}


def _file(name: str) -> str:
    return name if name.endswith(".pkl") else name + ".pkl"


def _kept(name: str, version: int) -> Path:
    return config.MODELS / "versions" / f"{name.removesuffix('.pkl')}-{version}.pkl"


def _version(entry: dict[str, Any], number: int) -> dict[str, Any]:
    found: dict[str, Any] = next(v for v in entry["versions"] if v["version"] == number)
    return found


def _switch(book: dict[str, Any], name: str, raw: bytes, number: int, why: str) -> None:
    """Put a version in use. The model and its checksum are two files. If the power fails between them they disagree, and the app then refuses to load, which is the safe side."""
    sums = config._sums() | {name: digest(raw)}
    write(config.MODELS / name, raw)
    write(config.MODELS / "SHA256SUMS", "".join(f"{h}  {n}\n" for n, h in sorted(sums.items())).encode())
    book[name]["active"] = number
    book[name].setdefault("switches", []).append(dict(at=now(), version=number, why=why))
    write(config.MODELS / "registry.json", (json.dumps(book, indent=1, ensure_ascii=False) + "\n").encode())


def _known(book: dict[str, Any], name: str) -> dict[str, Any]:
    """The entry of a model. A file from before the registry becomes version 1."""
    if name not in book:
        book[name] = dict(active=None, versions=[], switches=[])
        file = config.MODELS / name
        if file.exists():
            raw = file.read_bytes()
            book[name] = dict(active=1, versions=[dict(version=1, sha256=digest(raw), bytes=len(raw), created_utc=None, data=None, scores=None, note="In use before the registry.")], switches=[])
    return dict(book[name])


def add(name: str, raw: bytes, data: str | None = None, scores: dict[str, Any] | None = None, note: str = "") -> dict[str, Any]:
    """Store a new version and put it in use. The same file twice is one version."""
    name, book = _file(name), read()
    entry = _known(book, name)
    same = next((v for v in entry["versions"] if v["sha256"] == digest(raw)), None)
    if same is None:
        same = dict(version=max((v["version"] for v in entry["versions"]), default=0) + 1, sha256=digest(raw), bytes=len(raw), created_utc=now(), data=data, scores=scores, note=note, code=commit())
        entry["versions"].append(same)
    _keep_current(entry, name)
    _switch(book, name, raw, same["version"], note or "saved by training")
    return same


def _keep_current(entry: dict[str, Any], name: str) -> None:
    file, active = config.MODELS / name, entry["active"]
    if active and file.exists() and digest(file.read_bytes()) == _version(entry, active)["sha256"]:  # a damaged file is not worth keeping
        write(_kept(name, active), file.read_bytes())


def rollback(name: str, to: int | None = None) -> dict[str, Any]:
    """Go back to the version before the present one, or to version `to`."""
    name, book = _file(name), read()
    if name not in book:
        raise LookupError(f"No model called {name}. Known: {', '.join(sorted(book)) or 'none'}")
    entry = book[name]
    numbers = [v["version"] for v in entry["versions"]]
    target = to if to is not None else max((n for n in numbers if n < entry["active"]), default=None)
    if target is None or target not in numbers:
        raise LookupError(f"{name} has the versions {', '.join(map(str, numbers))}. Version {entry['active']} is in use" + (", and there is none before it" if to is None else ""))
    wanted = _version(entry, target)
    if wanted.get("retired"):
        raise LookupError(f"{name} version {target} is no longer kept: {wanted['retired']}")
    kept = _kept(name, target)  # a switch that was interrupted leaves the good copy here, also of the version that counts as active
    raw = next((r for r in (f.read_bytes() for f in (kept, config.MODELS / name) if f.exists()) if digest(r) == wanted["sha256"]), None)
    if raw is None and kept.exists():
        raise RuntimeError(f"{kept} was changed since it was stored, so it is not used")
    if raw is None:
        raise LookupError(f"The file of {name} version {target} is not here: {kept}")
    config.open_model(raw)
    _keep_current(entry, name)
    _switch(book, name, raw, target, "rollback")
    return dict(wanted)


def active() -> dict[str, dict[str, Any]]:
    """Version and state of the models in use, for /health. The files are hashed again only when they change."""
    out = {}
    book, sums = read(), config._sums()
    for file in sorted(config.MODELS.glob("*.pkl")):
        known = book.get(file.name)
        ok = sums.get(file.name) == _hash(str(file), file.stat().st_mtime_ns, file.stat().st_size)
        out[file.stem] = dict(version=known["active"] if known else None, checksum_ok=ok)
    return out


_hashes: dict[tuple[str, int, int], str] = {}


def _hash(path: str, changed: int, size: int) -> str:
    key = (path, changed, size)
    if key not in _hashes:
        if len(_hashes) > 50:
            _hashes.clear()
        _hashes[key] = digest(Path(path).read_bytes())
    return _hashes[key]


def verify() -> list[str]:
    """Everything that is wrong with the stored models. Empty means that all is well."""
    book, sums, bad = read(), config._sums(), []
    for name, entry in book.items():
        for v in entry["versions"]:
            used = v["version"] == entry["active"]
            if v.get("retired") and not used:
                continue
            file = config.MODELS / name if used else _kept(name, v["version"])
            if not file.exists():
                bad.append(f"{name} version {v['version']}: the file is missing")
            elif digest(file.read_bytes()) != v["sha256"]:
                bad.append(f"{name} version {v['version']}: the file was changed")
            elif used and sums.get(name) != v["sha256"]:
                bad.append(f"{name}: SHA256SUMS does not agree with the registry")
    return bad + [f"{f.name}: not in the registry" for f in config.MODELS.glob("*.pkl") if f.name not in book]


# ---------------------------------------------------------------- experiments
def commit() -> str | None:
    """The commit of the code, or None outside a Git checkout."""
    try:
        r = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=config.ROOT, capture_output=True, text=True, timeout=10, check=False)  # noqa: S607  # a fixed command  # nosec B603 B607
        return r.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def data_id(store: Path | None = None) -> str | None:
    """One short name for the exact race data, made from all tables. Two runs with the same name saw the same data."""
    files = sorted(((store or config.STORE) / "tables").glob("*.parquet"))
    return digest("".join(f"{f.name}{digest(f.read_bytes())}" for f in files).encode())[:16] if files else None


def log_file() -> Path:
    return config.REPORTS / "experiments.jsonl"


def experiments(file: Path | None = None) -> list[dict[str, Any]]:
    """All entries, oldest first. Every line holds the checksum of the line before, so a changed or removed line shows."""
    file, out, last = file or log_file(), [], ""
    for n, line in enumerate(file.read_text(encoding="utf8").splitlines() if file.exists() else [], 1):
        row = json.loads(line)
        if row.get("before") != last:
            raise RuntimeError(f"{file.name}, line {n}: the entry before it was changed or removed")
        out.append(row)
        last = digest(line.encode())[:16]
    return out


def record(name: str, result: str, scores: dict[str, Any], settings: dict[str, Any] | None = None, data: str | None = None, note: str = "", at: str | None = None, code: str | None = None, file: Path | None = None) -> dict[str, Any]:
    """Add one experiment to the end of the log. Failed ones belong here too. `result` says in one line what came out.

    `at` and `code` are only for entries made later than the run itself. Say so in `note`."""
    file = file or log_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    lock = file.with_suffix(".lock")
    for attempt in range(100):  # two trainings may finish at the same moment
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except FileExistsError:
            with contextlib.suppress(OSError):  # the other writer may finish between the two lines
                if time.time() - lock.stat().st_mtime > 60:  # left by a program that was stopped
                    lock.unlink(missing_ok=True)
            time.sleep(.1)
    else:
        raise RuntimeError(f"{lock} is still there. Delete it if no training is running")
    try:
        old = experiments(file)
        last = file.read_text(encoding="utf8").splitlines()[-1] if old else ""
        row = dict(n=len(old) + 1, at=at or now(), name=name, result=result, scores=scores, settings=settings or {}, data=data, code=code if at else commit(), note=note, before=digest(last.encode())[:16] if old else "")
        with file.open("a", encoding="utf8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row
    finally:
        lock.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    task = argv[0] if argv else "list"
    if task == "list":
        for name, e in sorted(read().items()):
            v = _version(e, e["active"])
            print(f"{name:20} version {e['active']} of {len(e['versions'])}   {v['created_utc'] or 'date unknown'}   {v['data'] or ''}   {json.dumps(v['scores']) if v['scores'] else ''}")
    elif task == "verify":
        bad = verify()
        print("\n".join(bad) or "All model files match the registry.")
        return int(bool(bad))
    elif task == "rollback" and len(argv) > 1:
        try:
            v = rollback(argv[1], int(argv[2]) if len(argv) > 2 else None)
        except (LookupError, RuntimeError, ValueError) as e:
            print(e)
            return 1
        print(f"Version {v['version']} is in use now. Restart Pitwall to load it.")
    elif task == "experiments":
        for row in experiments():
            print(f"{row['n']:3}  {row['at'][:10]}  {row['name']}: {row['result']}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
