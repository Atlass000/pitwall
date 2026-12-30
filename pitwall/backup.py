"""Backup, check and restore. Standard library only.

python -m pitwall.backup create [--raw] [--to FOLDER]   store and models into local/backups. --raw adds the original downloads
python -m pitwall.backup verify FILE                    compare every file with the list inside the backup
python -m pitwall.backup restore FILE                   put the content back. What was there is kept beside it, never deleted

A backup is a normal ZIP with a list of checksums. Restoring unpacks into a new folder first, checks every file, and only then changes places.
"""
import argparse
import hashlib
import json
import os
import shutil
import stat
import struct
import sys
import tempfile
import zipfile
import zlib
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from . import __version__, config

LIST = "BACKUP.json"
MOST_FILES, MOST_BYTES = 20_000, 20_000_000_000  # far above any real backup. They stop a small ZIP that unpacks into a full disk
CHUNK = 1024 * 1024


DAMAGE = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, OSError, UnicodeDecodeError, struct.error)  # what reading a broken ZIP can raise


class BackupError(RuntimeError):
    """Written for the user and may be shown."""


def parts(raw: bool = False) -> dict[str, Path]:
    """What belongs in a backup, by its folder name inside the ZIP."""
    return {"store": config.STORE, "models": config.MODELS} | ({"raw": config.RAW} if raw else {})


def _files(folder: Path) -> Iterator[Path]:
    for f in sorted(folder.rglob("*")):
        if f.is_file() and not f.is_symlink() and not f.name.endswith((".part", ".tmp", ".wal")):
            yield f


def _copy(source: Any, target: Any) -> tuple[str, int]:
    h, size = hashlib.sha256(), 0
    while block := source.read(CHUNK):
        h.update(block)
        target.write(block)
        size += len(block)
    return h.hexdigest(), size


def create(raw: bool = False, to: Path | None = None, tell: Callable[[str], None] = print) -> Path:
    folder = to or config.LOCAL / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    found = {name: list(_files(path)) for name, path in parts(raw).items() if path.exists()}
    size = sum(f.stat().st_size for files in found.values() for f in files)
    if not size:
        raise BackupError("There is nothing to back up yet.")
    if shutil.disk_usage(folder).free < size * 1.1:
        raise BackupError(f"Not enough disk space: the backup needs up to {size / 1e6:.0f} MB in {folder}.")
    stamp = datetime.now(timezone.utc)
    target = folder / f"pitwall-{stamp:%Y%m%d-%H%M%S}.zip"
    part = target.with_suffix(".part")
    listed: dict[str, dict[str, Any]] = {}
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            for name, files in found.items():
                tell(f"{name}: {len(files)} files")
                for f in files:
                    inside = f"{name}/{f.relative_to(parts(raw)[name]).as_posix()}"
                    with f.open("rb") as source, z.open(inside, "w", force_zip64=True) as out:
                        digest, length = _copy(source, out)
                    listed[inside] = dict(sha256=digest, bytes=length)
            z.writestr(LIST, json.dumps(dict(format=1, created_utc=stamp.isoformat(timespec="seconds"), version=__version__, files=listed), indent=1))
        problems = verify(part)
        if problems:
            raise BackupError("The new backup is damaged: " + "; ".join(problems[:3]))
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    tell(f"{target}: {len(listed)} files, {target.stat().st_size / 1e6:.1f} MB, checked")
    return target


def checked_members(z: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """The files of a ZIP, after refusing every name that could land outside the target folder."""
    seen, out, total = set(), [], 0
    for i in z.infolist():
        name = i.filename
        path = PurePosixPath(name)
        if not name or "\\" in name or ":" in name or "\0" in name or path.is_absolute() or ".." in path.parts or path.as_posix() != name.rstrip("/"):
            raise BackupError(f"Unsafe name in the ZIP: {name[:80]!r}")
        if stat.S_ISLNK(i.external_attr >> 16):
            raise BackupError(f"Link in the ZIP: {name[:80]!r}")
        if name.casefold() in seen:  # Windows would write both to the same file
            raise BackupError(f"Two entries with one name in the ZIP: {name[:80]!r}")
        seen.add(name.casefold())
        total += i.file_size
        if len(seen) > MOST_FILES or total > MOST_BYTES:
            raise BackupError("The ZIP is far larger than any backup of this project.")
        if not i.is_dir():
            out.append(i)
    return out


def _listed(z: zipfile.ZipFile) -> dict[str, dict[str, Any]]:
    try:
        content = json.loads(z.read(LIST))
        files = content["files"]
        if content["format"] != 1 or not all(set(v) == {"sha256", "bytes"} for v in files.values()):
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError, *DAMAGE):
        raise BackupError("This ZIP is not a Pitwall backup.") from None
    return dict(files)


def verify(file: Path) -> list[str]:
    """Everything that is wrong with a backup. Empty means that every file is as it was."""
    try:
        with zipfile.ZipFile(file) as z:
            members, listed = {i.filename: i for i in checked_members(z)}, _listed(z)
            bad = [f"{n}: missing" for n in listed if n not in members] + [f"{n}: not in the list" for n in members if n not in listed and n != LIST]
            for name in listed.keys() & members.keys():
                try:
                    with z.open(name) as f, open(os.devnull, "wb") as nowhere:
                        same = _copy(f, nowhere) == (listed[name]["sha256"], listed[name]["bytes"])
                except DAMAGE:
                    same = False
                if not same:
                    bad.append(f"{name}: damaged")
            return sorted(bad)
    except BackupError as e:
        return [str(e)]
    except DAMAGE:
        return [f"{file.name}: not a readable ZIP file"]


def restore(file: Path, tell: Callable[[str], None] = print) -> dict[str, Path]:
    """Put a backup back. Returns where the previous content of each part was moved."""
    try:
        archive = zipfile.ZipFile(file)
    except DAMAGE as e:
        raise BackupError(f"{file} cannot be read as a ZIP file.") from e
    with archive as z:
        members, listed = checked_members(z), _listed(z)
        targets = {name: path for name, path in parts(True).items() if any(n.startswith(name + "/") for n in listed)}
        if set(listed) != {i.filename for i in members} - {LIST} or not all(n.split("/")[0] in targets for n in listed):
            raise BackupError("The files in the ZIP do not match its own list.")
        need = sum(i.file_size for i in members)
        config.LOCAL.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(config.LOCAL).free < need * 1.1:
            raise BackupError(f"Not enough disk space: {need / 1e6:.0f} MB are needed.")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        fresh: dict[str, Path] = {}
        moved: dict[str, Path] = {}
        try:
            for name, path in targets.items():  # next to its target, so that changing places is one step on one disk
                path.parent.mkdir(parents=True, exist_ok=True)
                fresh[name] = Path(tempfile.mkdtemp(prefix=f".{path.name}-new-", dir=path.parent))
            for i in members:
                if i.filename == LIST:
                    continue
                name, inside = i.filename.split("/", 1)
                to = fresh[name] / inside
                to.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with to.open("xb") as out, z.open(i) as source:
                        same = _copy(source, out) == (listed[i.filename]["sha256"], listed[i.filename]["bytes"])
                except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError):
                    same = False
                if not same:
                    raise BackupError(f"{i.filename} is damaged in the backup. Nothing was changed.")
            tell(f"{len(listed)} files unpacked and checked")
            for name, path in targets.items():
                if path.exists():
                    old = path.with_name(f"{path.name}.before-{stamp}")
                    while old.exists():  # two restores within one second
                        old = old.with_name(old.name + "x")
                    path.rename(old)
                    moved[name] = old
                fresh.pop(name).rename(path)
                path.chmod(0o755)
        except BaseException:
            for name, old in moved.items():  # put back what was already moved
                if targets[name].exists():
                    targets[name].rename(targets[name].with_name(f".{targets[name].name}-failed-{stamp}"))
                old.rename(targets[name])
            raise
        finally:
            for f in fresh.values():
                shutil.rmtree(f, ignore_errors=True)
    for name, old in moved.items():
        tell(f"{name}: restored. The previous content is in {old}")
    return moved


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="task", required=True)
    new = sub.add_parser("create")
    new.add_argument("--raw", action="store_true")
    new.add_argument("--to", type=Path)
    for name in ("verify", "restore"):
        sub.add_parser(name).add_argument("file", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.task == "create":
            create(a.raw, a.to)
        elif a.task == "verify":
            bad = verify(a.file)
            print("\n".join(bad) or f"{a.file}: all files are as they were")
            return int(bool(bad))
        else:
            restore(a.file)
    except (BackupError, OSError) as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
