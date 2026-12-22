"""Paths and resource limits. Every value can be overridden by an environment variable."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL = Path(os.getenv("PITWALL_LOCAL", ROOT / "local"))
RAW = LOCAL / "raw"
STORE = Path(os.getenv("PITWALL_STORE", LOCAL / "store"))
TABLES = STORE / "tables"
MODELS = Path(os.getenv("PITWALL_MODELS", ROOT / "models"))
REPORTS = Path(os.getenv("PITWALL_REPORTS", ROOT / "reports"))
THREADS = int(os.getenv("PITWALL_THREADS", str(min(8, os.cpu_count() or 1))))
