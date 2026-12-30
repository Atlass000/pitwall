"""Version 7.1: trees without LightGBM, tyre rules of single events, and what the first run on Windows showed.

The tests of the event rules, the driver output and the unfinished setup were first written by the owner's other assistant, Codex."""
import json
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from pitwall import config, etl, launcher, planner, strategy, system
from pitwall.config import ROOT
from pitwall.features import FEATURES
from pitwall.predict import lift
from pitwall.telemetry import raw


def test_trees_answer_like_lightgbm():
    lgb = pytest.importorskip("lightgbm")
    from pitwall.trees import plain
    rng = np.random.default_rng(1)
    x = rng.normal(size=(3000, 5)).round(2)
    y = x[:, 0] + x[:, 1] * x[:, 2] + rng.normal(size=3000)
    seen = np.where(rng.random((4000, 5)) < .02, np.nan, rng.normal(size=(4000, 5)).round(2) * 2)
    for model in (lgb.LGBMRegressor(n_estimators=40, verbose=-1).fit(x, y), lgb.LGBMClassifier(n_estimators=40, verbose=-1).fit(x, y > 0)):
        t = plain(model)
        old, new = (model.predict_proba(seen), t.predict_proba(seen)) if t.chance else (model.predict(seen), t.predict(seen))
        np.testing.assert_allclose(new, old, rtol=0, atol=1e-12)
        with pytest.raises(ValueError, match="inputs"):
            t.predict(seen[:, :4])
    holes = np.where(rng.random(x.shape) < .1, np.nan, x)
    with pytest.raises(ValueError, match="missing values"):  # such trees would need another rule, so they are refused and not misread
        plain(lgb.LGBMRegressor(n_estimators=5, verbose=-1).fit(holes, y))


def test_the_app_and_its_models_never_load_lightgbm():
    code = """
import sys
from pitwall import api, config, registry
for name in registry.read():
    config.load_model(name)
assert "lightgbm" not in sys.modules
assert not any(m.startswith("lightgbm") for m in config.SAFE)
"""
    assert subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=ROOT, check=False).returncode == 0  # noqa: S603


@pytest.mark.parametrize("label", ["CUDA Version", "CUDA UMD Version"])
def test_both_forms_of_the_driver_output_are_read(label, monkeypatch):
    monkeypatch.setattr(system.shutil, "which", lambda _: "nvidia-smi")
    monkeypatch.setattr(system.subprocess, "run", lambda args, **_: SimpleNamespace(stdout=f"| {label}: 13.5 |" if len(args) == 1 else "Card, 621.40, 8188 MiB, 7000 MiB"))
    assert system.gpus()[0]["cuda"] == "13.5"


def test_a_stored_answer_without_a_field_is_damaged_even_with_extra_fields(tmp_path):
    assert raw.problem(raw.Item("open", "/v1/laps", tmp_path, dict(url="x", bytes=1, extra=1))) == "latest.json lacks a field"


def test_an_unfinished_setup_says_how_to_go_on(monkeypatch):
    monkeypatch.setattr(launcher, "python", lambda: "python")
    monkeypatch.setattr(launcher.sys, "prefix", str(ROOT / ".venv"))
    monkeypatch.setattr(system, "packages", lambda: ({}, ["duckdb"]))
    with pytest.raises(launcher.Halt, match="duckdb.*SETUP.cmd"):
        launcher.start(["--no-browser"])


def test_other_downloads_of_the_same_number_do_not_replace_the_old_ones(tmp_path, monkeypatch):
    store = tmp_path / "store"
    (store / "tables").mkdir(parents=True)
    (store / "quality.json").write_text(json.dumps(dict(cached_responses=2)))
    pd.DataFrame(dict(url=["a", "b"])).to_parquet(store / "tables" / "manifest.parquet")
    for name, value in (("LOCAL", tmp_path), ("STORE", store), ("RAW", tmp_path)):
        monkeypatch.setattr(etl, name, value)
    monkeypatch.setattr(etl.archive, "items", lambda _: [SimpleNamespace(record={"url": u}) for u in "ac"])
    assert "1 downloads" in etl.outdated() and not (tmp_path / "backups").exists()


@pytest.mark.parametrize("lap,used", [(30, ["SOFT"]), (75, ["SOFT"]), (76, ["SOFT", "MEDIUM"]), (77, ["SOFT"])])
def test_monaco_sets(lap, used):
    rules = planner.rules_for(2025, "monaco", used)
    plans = strategy.event_candidates(lap, 78, used, 8, rules)
    assert bool(plans) == (lap != 77)
    for plan in plans:
        assert len(used) + len(plan) >= 3
        assert len(set(used + [c for _, c in plan])) >= 2
        assert all(lap < when < 78 for when, _ in plan)


def test_no_2025_rule_carried_into_2026():
    used = ["MEDIUM", "HARD"]
    assert strategy.event_candidates(45, 78, used, 25, planner.rules_for(2026, "monaco", used)) == strategy.candidates(45, 78, used)


def test_qatar_carries_tyre_age_and_validates_each_stint():
    used = ["SOFT"]
    rules = planner.rules_for(2025, "losail", used)
    assert not strategy.event_candidates(20, 57, used, 25, rules)
    plans = strategy.event_candidates(20, 57, used, 24, rules)
    assert plans
    for plan in plans:
        assert len(plan) == 2 and plan[0][0] == 21
        assert plan[1][0] - 21 <= 25 and 57 - plan[1][0] <= 25


def test_legacy_advice_and_shifted_windows(monkeypatch):
    monkeypatch.setattr(strategy, "parameters", lambda *args: dict(beta=np.array([0., 0., .1, .1, .1, .1]), se=np.zeros(6),
                        pit_loss=20., pit_loss_caution=12., caution=dict(SC=.01, VSC=.01), source="test"))
    q = strategy.advise(2025, "losail", 20, "SOFT", 23, 90., completed_age=24, total=57, draws=20)
    assert q["window"] and {r["lap"] for r in q["window"]} == {21}
    m = strategy.advise(2025, "monaco", 75, "SOFT", 8, 85., completed_age=9, total=78, draws=20)
    assert m["plans"] and all([s["lap"] for s in p["stops"]] == [76, 77] for p in m["plans"])
    with pytest.raises(config.InputError, match="No legal plan"):
        strategy.advise(2025, "monaco", 77, "SOFT", 8, 85., total=78, draws=20)


def test_the_late_correction_uses_only_the_lap_itself():
    left = np.array([7, 6, 5, 2, 1])
    x = np.zeros((5, 3, len(FEATURES)))
    x[..., FEATURES.index("laps_left")] = left[:, None]
    alive = np.array([[True, True, False]] * 5)
    p = np.tile([.6, .4, 0.], (5, 1))
    d = dict(X=x, alive=alive, order=np.array([[2, 1, 3]] * 5))
    q = lift(p, d)
    np.testing.assert_allclose(q.sum(1), 1)
    np.testing.assert_array_equal(q[:2], p[:2])
    assert not q[:, 2].any() and (np.diff(q[1:, 1]) > 0).all()
    np.testing.assert_array_equal(q[:3], lift(p[:3], dict(X=x[:3], alive=alive[:3], order=d["order"][:3])))


def test_the_memory_of_this_process_is_known_on_every_system():
    from pitwall import system
    assert 20 < system.peak_mb() < 100_000


def test_setup_does_not_run_inside_a_zip(tmp_path, monkeypatch):
    for name in ("881a_PITWALL-V7.1.zip.PITWALL-V7.1.zip", "Temp1_PITWALL.zip", "7zO4F2A", "Rar$EXa12.7"):
        assert launcher.inside_zip(tmp_path / name / "PITWALL-V7.1", tmp_path)
    assert not launcher.inside_zip(tmp_path / "PITWALL-V7.1", tmp_path) and not launcher.inside_zip(tmp_path / "my.zip files" / "PITWALL", tmp_path / "Temp")
    monkeypatch.setattr(launcher, "ROOT", tmp_path / "x.zip" / "PITWALL")
    monkeypatch.setattr(launcher.tempfile, "gettempdir", lambda: str(tmp_path))
    with pytest.raises(launcher.Halt, match="ZIP"):
        launcher.setup([])
    assert not (tmp_path / "x.zip").exists()
