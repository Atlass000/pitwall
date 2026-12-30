"""Build the release: PITWALL-V7-FINAL.zip, its checksum and RELEASE_MANIFEST.json. Then unpack it into an empty folder, compare every file and start the app from there.

python scripts/make_release.py [--out FOLDER] [--name NAME] [--no-smoke]

In a Git checkout exactly the committed files are packed. In an unpacked release, which has no Git, the files of its own manifest are packed again.
Private data, environments, keys and earlier archives are refused, not skipped: if one turns up, no archive is made.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pitwall import __version__, backup, registry, system  # noqa: E402

NAME, MANIFEST = "PITWALL-V7-FINAL", "RELEASE_MANIFEST.json"
PRIVATE = re.compile(r"(^|/)(local|node_modules|\.venv|\.validation-env|__pycache__|\.git)/|(^|/)\.env$|\.(duckdb|wal|pem|key|pfx|zip|7z)$|(^|/)kaggle\.json$|\.token$", re.I)
STAMP = (2026, 1, 1, 0, 0, 0)  # one fixed time, so that the same files give the same archive


def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, check=True, capture_output=True, text=True).stdout  # noqa: S603, S607 - fixed commands


def listed():
    """(names, commit) of what belongs in the release."""
    if (ROOT / ".git").exists():
        if git("status", "--porcelain").strip():
            raise SystemExit("Commit edilmemiş değişiklikler var. Önce onları kaydedin.\nThere are uncommitted changes. Commit or remove them first.")
        return [f for f in git("ls-files", "-z").split("\0") if f], git("rev-parse", "HEAD").strip()
    if (ROOT / MANIFEST).exists():
        m = json.loads((ROOT / MANIFEST).read_text(encoding="utf8"))
        return list(m["files"]), m["commit"] + ", changed" * any(not (ROOT / f).exists() or digest((ROOT / f).read_bytes()) != v["sha256"] for f, v in m["files"].items())
    raise SystemExit("Ne Git ne de RELEASE_MANIFEST.json var, bu yüzden hangi dosyaların yayına ait olduğu bilinmiyor.\nThere is neither Git nor RELEASE_MANIFEST.json, so it is not known which files belong in a release.")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def pack(target, name, names, commit):
    bad = [f for f in names if PRIVATE.search(f)]
    if bad:
        raise SystemExit(f"Private files in the list, so no archive was made: {bad[:5]}")
    content = {f: (ROOT / f).read_bytes() for f in sorted(names) if f != MANIFEST}
    manifest = dict(name=name, version=__version__, commit=commit, created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), models={k: v["active"] for k, v in registry.read().items()},
                    not_included="Race timing data and telemetry (licence), Python environment, browser packages. SETUP.cmd fetches the open history data and checks its SHA-256.", files={f: dict(sha256=digest(raw), bytes=len(raw)) for f, raw in content.items()})
    text = (json.dumps(manifest, indent=1, ensure_ascii=False) + "\n").encode()
    part = target.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f, raw in {**content, MANIFEST: text}.items():
            i = zipfile.ZipInfo(f"{name}/{f}", STAMP)
            i.compress_type, i.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(i, raw)
    part.replace(target)
    return manifest, text


def check(target, name, manifest, smoke):
    """Unpack into an empty folder, compare with the manifest, and ask the app for a few pages without any private data."""
    with tempfile.TemporaryDirectory(prefix="pitwall release ğüş ") as empty:
        with zipfile.ZipFile(target) as z:
            for i in backup.checked_members(z):
                z.extract(i, empty)
        home = Path(empty) / name
        there = {f.relative_to(home).as_posix(): digest(f.read_bytes()) for f in home.rglob("*") if f.is_file()}
        there.pop(MANIFEST)
        if there != {f: v["sha256"] for f, v in manifest["files"].items()}:
            raise SystemExit("The unpacked files differ from the manifest.")
        print(f"{len(there)} files unpacked and compared")
        if not smoke:
            return "not run"
        history = Path(os.getenv("PITWALL_STORE", ROOT / "local" / "store"))
        if not (history / "history.duckdb").exists():
            return "not run: python -m pitwall.history --download is needed first"
        (home / "local" / "store").mkdir(parents=True)
        shutil.copy(history / "history.duckdb", home / "local" / "store")
        shutil.copytree(history / "history", home / "local" / "store" / "history")
        port = next(p for p in range(18765, 18865) if system.port_owner(p) == "free")
        env = {k: v for k, v in os.environ.items() if not k.startswith("PITWALL_")} | {"PITWALL_PORT": str(port), "PYTHONDONTWRITEBYTECODE": "1"}
        log = Path(empty) / "log.txt"
        with log.open("wb") as out:
            p = subprocess.Popen([sys.executable, "-m", "pitwall.api"], cwd=home, env=env, stdout=out, stderr=subprocess.STDOUT)  # noqa: S603 - the app just unpacked
            try:
                end = time.monotonic() + 60
                while not system.health(port):
                    if p.poll() is not None or time.monotonic() > end:
                        raise SystemExit("The unpacked app did not start:\n" + log.read_text(encoding="utf8")[-2000:])
                    time.sleep(.2)
                import urllib.error
                import urllib.request
                answers = {}
                for path in ("/", "/api/v1/history/seasons", "/api/v1/circuit", "/api/v1/cfd", "/api/v1/models", "/api/v1/registry", "/demo/Dashboard.html", "/api/v1/races"):
                    try:
                        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}{path}", timeout=60) as r:
                            answers[path] = r.status
                    except urllib.error.HTTPError as e:
                        answers[path] = e.code
            finally:
                p.terminate()
                p.wait(20)
        wanted = {k: 503 if k == "/api/v1/races" else 200 for k in answers}  # no private data, and the app says so
        if answers != wanted:
            raise SystemExit(f"The unpacked app answers wrongly: {answers}")
        print("The unpacked app starts and answers without private data")
        return answers


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "release")
    ap.add_argument("--name", default=NAME, type=lambda s: s if re.fullmatch(r"[A-Za-z0-9.-]+", s) else ap.error("letters, digits, dots and hyphens only"))
    ap.add_argument("--no-smoke", action="store_true")
    a = ap.parse_args(argv)
    names, commit = listed()
    a.out.mkdir(parents=True, exist_ok=True)
    target = a.out / f"{a.name}.zip"
    manifest, text = pack(target, a.name, names, commit)
    try:
        smoke = check(target, a.name, manifest, not a.no_smoke)
    except (SystemExit, backup.BackupError):
        target.unlink()
        raise
    total = digest(target.read_bytes())
    (a.out / f"{a.name}.sha256").write_bytes(f"{total}  {a.name}.zip\n".encode())
    (a.out / MANIFEST).write_bytes(text)
    print(f"Smoke test: {smoke}\n{target}: {len(manifest['files']) + 1} files, {target.stat().st_size / 1e6:.1f} MB\nSHA-256 {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
