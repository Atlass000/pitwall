"""Paths and resource limits. Every value can be overridden by an environment variable."""
import hashlib
import os
import pickle
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL = Path(os.getenv("PITWALL_LOCAL", ROOT / "local"))
RAW = LOCAL / "raw"
STORE = Path(os.getenv("PITWALL_STORE", LOCAL / "store"))
TABLES = STORE / "tables"
MODELS = Path(os.getenv("PITWALL_MODELS", ROOT / "models"))
REPORTS = Path(os.getenv("PITWALL_REPORTS", ROOT / "reports"))
THREADS = int(os.getenv("PITWALL_THREADS", str(min(8, os.cpu_count() or 1))))


FORECASTS = "6"  # raise it when the published lap-by-lap forecasts change, so that SETUP.cmd rebuilds an older copy


def forecasts_current():
    file = STORE / "published" / "version.txt"
    return file.exists() and file.read_text().strip() == FORECASTS


class InputError(ValueError):
    """A request that cannot be answered. Its text is written for the user and may be shown."""


def _sums():
    file = MODELS / "SHA256SUMS"
    return {name: digest for digest, name in (line.split() for line in file.read_text().splitlines() if line.strip())} if file.exists() else {}


def load_model(name):
    """Open a model only if it matches its checksum. A pickle can run code, so an unknown one is refused."""
    raw = (MODELS / name).read_bytes()
    if _sums().get(name) != hashlib.sha256(raw).hexdigest():
        raise RuntimeError(f"{name} does not match models/SHA256SUMS. Restore it, or train it again")
    return pickle.loads(raw)


def save_model(name, obj):
    MODELS.mkdir(parents=True, exist_ok=True)
    raw = pickle.dumps(obj)
    (MODELS / name).write_bytes(raw)
    sums = _sums() | {name: hashlib.sha256(raw).hexdigest()}
    (MODELS / "SHA256SUMS").write_bytes("".join(f"{digest}  {n}\n" for n, digest in sorted(sums.items())).encode())
