"""Turned the LightGBM parts of the models of version 7.0 into plain arrays, once, and checked that every answer stays the same.

    python scripts/convert_trees.py FOLDER_WITH_THE_MODELS_OF_7.0.0

It opens the old files with LightGBM, so give it the files of the 7.0.0 release only. Their checksums are written below.
"""
import hashlib
import io
import json
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pitwall import config
from pitwall.features import dataset
from pitwall.pits import situation
from pitwall.trees import plain

OLD = {"race_frozen.pkl": "dbbe324fa6769c38f7637d9d77acc6cf1dcefbda6e8ca117b112cf79f7be4aa4", "race_refit.pkl": "ce0197d48fb05126421157a02509782a16842bbaaeda8aee16ba573dfb4f376f",
       "pit_agent.pkl": "6720ac841d718d47a325adf75fc0b1dc0f24f4d1f46b589ea950eeea613d6b68", "stop_horizon.pkl": "238f2e5f72d66c36648a5c982259f578f8b05ac16e50d99041713afc84d1a4bf"}
NATIVE = {"lightgbm.basic": {"Booster"}, "lightgbm.sklearn": {"LGBMClassifier", "LGBMRegressor"}}


class Old(pickle.Unpickler):
    def find_class(self, module, name):
        if name not in {**config.SAFE, **NATIVE}.get(module, ()):
            raise pickle.UnpicklingError(f"{module}.{name}")
        return super().find_class(module, name)


def main(folder):
    races, rng, book = dataset(rule="v7"), np.random.default_rng(0), json.loads((config.MODELS / "registry.json").read_text(encoding="utf8"))
    laps = dict(race=np.concatenate([d["X"].reshape(-1, d["X"].shape[-1]) for d in races]), stop=np.concatenate([(s := situation(d)).reshape(-1, s.shape[-1]) for d in races]))
    for name, wanted in OLD.items():
        raw = (Path(folder) / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != wanted:
            raise SystemExit(f"{name} is not the file of version 7.0.0")
        model = Old(io.BytesIO(raw)).load()  # noqa: S301 - only the four files whose checksums stand above
        holder = model["models"]["GBM"] if isinstance(model, dict) else model
        old = holder.models
        holder.models = {k: plain(v) for k, v in old.items()} if isinstance(old, dict) else [plain(v) for v in old]
        worst = 0.
        for key in old if isinstance(old, dict) else range(len(old)):
            a, b = old[key], holder.models[key]
            edges = rng.choice(b.threshold[np.isfinite(b.threshold)], (50000, b.inputs))  # exactly on the borders of the splits
            edges[np.abs(edges) < 1e-30] = 0
            for x in [edges] + [v for v in laps.values() if v.shape[1] == b.inputs]:
                worst = max(worst, float(np.abs((a.predict_proba(x)[:, 1] if hasattr(a, "predict_proba") else a.predict(x)) - b.predict(x)).max()))
        if worst > 1e-12:
            raise SystemExit(f"{name}: the answers differ by {worst}")
        before = book[name]["versions"][-1]
        config.save_model(name, model, data=before["data"], scores=before["scores"], note=f"Version {before['version']} with its trees as plain arrays. Largest difference {worst:.0e}")
        print(name, f"largest difference {worst:.1e}")


if __name__ == "__main__":
    main(sys.argv[1])
