"""Paths and resource limits. Every value can be overridden by an environment variable."""
import hashlib
import io
import json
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


RULE = "v7"  # how a snapshot is taken for the pages, see features.frames. The weights were fitted with "v6"
FORECASTS = "9"  # raise it when the published lap-by-lap forecasts change, so that SETUP.cmd rebuilds an older copy

BUILD = "7"  # raise it when pitwall.etl makes other tables from the same downloads, so that SETUP.cmd rebuilds an older copy


def tables_current():
    file = STORE / "quality.json"
    return file.exists() and json.loads(file.read_text(encoding="utf8")).get("version") == BUILD


def forecasts_current():
    file = STORE / "published" / "version.txt"
    return file.exists() and file.read_text().strip() == FORECASTS


class InputError(ValueError):
    """A request that cannot be answered. Its text is written for the user and may be shown."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text  # pages show this sentence and nothing else of the exception


def inside(root: Path, name: str) -> Path:
    """The path of a name below root. A name that leads out of it is refused, wherever the name came from."""
    base = os.path.normpath(root)
    full = os.path.normpath(os.path.join(base, name))
    if not full.startswith(base + os.sep):
        raise InputError("This name leads out of its folder.")
    return Path(full)


# What a model file may name. A pickle can name anything Python can import, and opening it runs that. Whatever is not listed here is refused, even when the
# checksum is right: a checksum shows that a file is unchanged, not that it can be trusted. A new kind of model needs a line here before it can be saved.
SAFE = {
    "collections": {"OrderedDict", "defaultdict"},
    "numpy": {"dtype", "ndarray"},
    "numpy._core.multiarray": {"_reconstruct", "scalar"},
    "numpy._core.numeric": {"_frombuffer"},
    "pitwall.horizon": {"Direct"},
    "pitwall.pits": {"PitTable"},
    "pitwall.predict": {"CLogit", "GBM", "GRUNet", "Grid", "Leader", "basis_full", "basis_rankgap"},
    "pitwall.sim.agent": {"Agent"},
    "pitwall.sim.full": {"Parameters"},
    "pitwall.sim.race": {"Parameters"},
    "pitwall.trees": {"Trees"},
    "pitwall.undercut": {"Line"},
    "sklearn.linear_model._huber": {"HuberRegressor"},
    "sklearn.preprocessing._label": {"LabelEncoder"},
}
MAX_MODEL = 100_000_000  # bytes. The largest file today has 0.9 MB


class _Listed(pickle.Unpickler):
    def find_class(self, module, name):
        if name not in SAFE.get(module, ()):
            raise pickle.UnpicklingError(f"The model file asks for {module}.{name}, which is not in the list SAFE in pitwall/config.py, so it was not opened")
        return super().find_class(module, name)


def open_model(raw):
    if len(raw) > MAX_MODEL:
        raise pickle.UnpicklingError(f"The model file has more than {MAX_MODEL} bytes, so it was not opened")
    return _Listed(io.BytesIO(raw)).load()


def _sums():
    file = MODELS / "SHA256SUMS"
    return {name: digest for digest, name in (line.split() for line in file.read_text().splitlines() if line.strip())} if file.exists() else {}


def load_model(name):
    """Open a model only if it matches its checksum and names nothing outside the list above."""
    raw = (MODELS / name).read_bytes()
    if _sums().get(name) != hashlib.sha256(raw).hexdigest():
        raise RuntimeError(f"{name} does not match models/SHA256SUMS. Restore it, or train it again")
    return open_model(raw)


def save_model(name, obj, **about):
    """Make `obj` the model in use. The version before stays in models/versions, see registry.py. `about` may hold data, scores and note."""
    from . import registry
    raw = pickle.dumps(obj)
    open_model(raw)  # fails here, and not at the next start, if the list above lacks something
    return registry.add(name, raw, **about)
