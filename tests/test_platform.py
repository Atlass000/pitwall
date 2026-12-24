import json

import numpy as np
import pandas as pd
import pytest

from pitwall import collector, etl, pits, predict, season, strategy
from pitwall.config import MODELS, STORE
from pitwall.features import FEATURES, form_table, frames


def early_tyres():
    """Whether tyre data of 2023 has been downloaded. The first archive has none."""
    races = etl.load("races")
    return bool(races[races.season == 2023].session_key.isin(etl.load("stints").session_key).any())


has_store = pytest.mark.skipif(not (STORE / "published" / "forecasts.parquet").exists(), reason="database not built")


def race(toy, laps=None):
    results, base = toy
    form = form_table(results)
    r = results[results["round"] == 4]
    d = frames(r, base if laps is None else laps, "yas_marina", form[form.order == 202404])
    for k in ("X", "order", "alive", "cut", "pit_next"):
        d[k] = d[k][:-1]
    final = r.sort_values("driver_number").position.to_numpy()
    return dict(d, final=final, win=int(final.argmin()), grid=np.arange(1, 13), season=2024, round=4)


# ---- data
def test_corrupt_cache_is_refused(tmp_path):
    folder = tmp_path / "open" / "x"
    folder.mkdir(parents=True)
    (folder / "latest.json").write_text(json.dumps(dict(url="https://a/b", sha256="0" * 64, bytes=2, retrieved_utc="")))
    (folder / ("0" * 64 + ".json")).write_text("[]")
    with pytest.raises(ValueError, match="Hash mismatch"):
        list(etl.read_cache(tmp_path))


def test_lap_time_text():
    assert etl.seconds("1:16.910") == pytest.approx(76.91)
    assert np.isnan(etl.seconds(""))


def test_caution_windows_handle_vsc_upgraded_to_sc():
    t = pd.date_range("2025-01-01", periods=4, freq="min", tz="UTC")
    m = pd.DataFrame(dict(session_key=1, date=t, category="SafetyCar", flag=None, scope=None,
                          message=["VSC DEPLOYED", "SAFETY CAR DEPLOYED", "SAFETY CAR IN THIS LAP", "TRACK CLEAR"]))
    w = etl.neutral_windows(m)
    assert w.kind.tolist() == ["VSC", "SC"]
    assert w.end.tolist() == [t[1], t[2]]


def test_impossible_values_become_null():
    issues = []
    f = etl.clean("car_data", pd.DataFrame(dict(session_key=1, driver_number=1, date=[1, 2, 2], speed=[300, 999, 999])), issues)
    assert f.speed.isna().sum() == 1 and len(f) == 2 and len(issues) == 2


# ---- leakage
def test_a_lap_in_progress_gives_only_its_pit_exit(toy):
    """A lapped car is on the road at the cut. Its unfinished lap may tell that it began in the pits, and nothing else."""
    laps = toy[1].copy()
    slow = laps.driver_number == 12
    laps.loc[slow, "lap_duration"] *= 1.04
    laps.loc[slow, "date_start"] = laps[slow].date_start.min() + pd.to_timedelta(laps[slow].lap_duration.shift(fill_value=0).cumsum(), unit="s")
    full = race(toy, laps)
    k = 40
    cut = laps.date_start.min() + pd.Timedelta(seconds=float(full["cut"][k]))
    ends = laps.date_start + pd.to_timedelta(laps.lap_duration, unit="s")
    assert (slow & (ends <= cut)).sum() < k + 1  # it really is behind
    broken = laps.copy()
    broken.loc[ends > cut, "lap_duration"] = 300.
    broken.loc[laps.date_start > cut, "is_pit_out_lap"] = True
    np.testing.assert_allclose(race(toy, broken)["X"][:k + 1], full["X"][:k + 1], atol=1e-4)


def test_a_changed_model_file_is_refused(tmp_path, monkeypatch):
    from pitwall import config
    monkeypatch.setattr(config, "MODELS", tmp_path)
    config.save_model("a.pkl", [1, 2])
    config.save_model("b.pkl", "x")
    assert config.load_model("a.pkl") == [1, 2] and config.load_model("b.pkl") == "x"
    (tmp_path / "a.pkl").write_bytes(b"other")
    with pytest.raises(RuntimeError, match="SHA256SUMS"):
        config.load_model("a.pkl")


def test_published_models_match_their_checksums():
    import hashlib

    from pitwall import config
    sums = config._sums()
    assert set(sums) == {f.name for f in MODELS.glob("*.pkl")}
    assert all(hashlib.sha256((MODELS / n).read_bytes()).hexdigest() == h for n, h in sums.items())


def test_no_telemetry_series_is_published():
    """Converted provider telemetry stays private, see docs/DATA_LICENSES.md."""
    from pitwall.config import REPORTS
    assert "series" not in json.loads((REPORTS / "statistics.json").read_text())["telemetry"]


def test_future_laps_cannot_change_a_snapshot(toy):
    """Corrupt everything that had not happened by each cut. Features must not move."""
    full = race(toy)
    laps = toy[1]
    zero = laps.date_start.min()
    for k in (3, 25, 40):
        cut = zero + pd.Timedelta(seconds=float(full["cut"][k]))
        broken = laps.copy()
        ends = broken.date_start + pd.to_timedelta(broken.lap_duration, unit="s")
        future = ends > cut
        broken.loc[future, "lap_duration"] = 300.
        broken.loc[broken.date_start > cut, "date_start"] += pd.Timedelta(hours=1)
        broken.loc[future, "is_pit_out_lap"] = True
        again = race(toy, broken)
        np.testing.assert_allclose(again["X"][:k + 1], full["X"][:k + 1], atol=1e-4)


def test_form_ignores_the_race_itself_and_later(toy):
    a = toy[0].copy()
    b = a.copy()
    b.loc[b["round"] >= 3, "position"] = b.loc[b["round"] >= 3, "position"].to_numpy()[::-1]
    fa, fb = form_table(a), form_table(b)
    pd.testing.assert_frame_equal(fa[fa.order <= 202403], fb[fb.order <= 202403])


def test_no_identity_feature():
    assert not {"driver", "code", "constructor", "season", "position", "points"} & set(FEATURES)


# ---- models
@pytest.mark.parametrize("name", ["Leader", "Grid", "RankGap", "CLogit"])
def test_probabilities_are_valid(toy, name):
    d = race(toy)
    p = predict.FACTORY[name]().fit([d]).predict(d)
    np.testing.assert_allclose(p["win"].sum(1), 1, atol=1e-6)
    np.testing.assert_allclose(p["podium"].sum(1), 3, atol=.02)
    assert (p["win"] >= 0).all()


def test_network_only_uses_the_past(toy):
    d = race(toy)
    net = predict.GRUNet(hidden=8, epochs=1, seeds=(1,), device="cpu").fit([d])
    full = net.predict(d)["win"]
    short = net.predict(dict(d, X=d["X"][:20], alive=d["alive"][:20]))["win"]
    np.testing.assert_allclose(full[:20], short, atol=1e-5)


def test_network_does_not_depend_on_car_order(toy):
    d = race(toy)
    net = predict.GRUNet(hidden=8, epochs=1, seeds=(1,), device="cpu").fit([d])
    q = np.random.default_rng(0).permutation(12)
    np.testing.assert_allclose(net.predict(dict(d, X=d["X"][:, q], alive=d["alive"][:, q]))["win"], net.predict(d)["win"][:, q], atol=1e-5)


def test_expected_counts_with_caps():
    p = predict.fill_to(np.array([[.99, .98, .97, .2, .1]]), np.ones((1, 5), bool), 3)
    assert p.sum() == pytest.approx(3, abs=1e-3) and p.max() <= 1


def test_missed_winner_is_charged_not_dropped():
    assert predict.nll(np.array([[0., 1.]]), dict(win=0))[0] == pytest.approx(-np.log(1e-4))


def test_pit_table_learns_age(toy):
    d = race(toy)
    t = pits.PitTable().fit([d], weight=1)
    p = t.predict(d)
    assert np.nanmean(p[d["pit_next"] == 1]) > np.nanmean(p[d["pit_next"] == 0])


# ---- strategy and season
def test_wear_fit_recovers_known_rate():
    rng = np.random.default_rng(1)
    rows = []
    for car in range(20):
        change = int(rng.integers(15, 40))
        for k in range(2, 56):
            c, age = ("MEDIUM", k) if k <= change else ("HARD", k - change)
            wear = dict(MEDIUM=.10, HARD=.05)[c]
            rows.append(dict(driver_number=car, lap_number=k, compound=c, age=age, clean=True, lap_duration=90 * (1 + (car * .02 - .06 * k + wear * age + rng.normal(0, .15)) / 100)))
    f = strategy.fit_wear(pd.DataFrame(rows), strength=1.)
    assert f["beta"][4] == pytest.approx(.10, abs=.015) and f["beta"][5] == pytest.approx(.05, abs=.015)


def test_dry_rule_and_plan_bounds():
    for plan in strategy.candidates(10, 50, ["SOFT"]):
        assert len({"SOFT", *[c for _, c in plan]}) >= 2 and all(10 < lap < 47 for lap, _ in plan)


def test_two_compound_rule_lapses_after_wet_tyres():
    assert [] in strategy.candidates(40, 50, ["INTERMEDIATE", "HARD"])
    assert [] not in strategy.candidates(40, 50, ["HARD"])


def test_red_flag_message_in_other_category_is_found():
    t = pd.date_range("2025-01-01", periods=2, freq="min", tz="UTC")
    m = pd.DataFrame(dict(session_key=1, date=t, category=["Other", "Flag"], flag=[None, "GREEN"], scope=[None, "Track"], message=["RED FLAG - RACE SUSPENDED", "GREEN LIGHT"]))
    assert etl.neutral_windows(m).kind.tolist() == ["RED"]


@has_store
def test_strategy_inputs_ignore_later_races(monkeypatch):
    strategy.parameters.cache_clear()
    a = strategy.parameters(2026, "silverstone", 9)
    k = strategy.knowledge()
    late = {key: dict(v, beta=v["beta"] + 9) if v and key[:2] >= (2026, 9) else v for key, v in k["first"].items()}
    monkeypatch.setattr(strategy, "knowledge", lambda: dict(k, first=late))
    strategy.parameters.cache_clear()
    b = strategy.parameters(2026, "silverstone", 9)
    strategy.parameters.cache_clear()
    np.testing.assert_allclose(a["beta"], b["beta"])
    if early_tyres():  # the collector has filled 2023 and 2024, so earlier races do exist
        return
    with pytest.raises(ValueError, match="No earlier race"):
        strategy.parameters(2025, "albert_park", 1)


@has_store
def test_podium_never_below_win():
    f = pd.read_parquet(STORE / "published" / "forecasts.parquet")
    assert (f.podium >= f.win - 1e-5).all() and (f.points >= f.podium - 1e-5).all()


@has_store
def test_absent_driver_keeps_points():
    d = {x["code"]: x for x in season.simulate(2026, 13, draws=100)["drivers"]}
    assert d["HAD"]["points"] > 0


@has_store
def test_no_legal_plan_is_a_clear_error():
    with pytest.raises(ValueError, match="No plan fits"):
        strategy.advise(2026, "silverstone", 51, "HARD", 51, 90., used=["HARD"], round_=9)


def test_missing_plan_lists_only_gaps():
    m = pd.DataFrame(dict(url=["https://api.openf1.org/v1/pit?session_key=5"]))
    r = pd.DataFrame(dict(session_key=[5], season=[2024], race=["A"]))
    assert collector.missing(m, r, ("pit", "stints")) == [(5, 2024, "A", "stints")]


@has_store
def test_grand_prix_points_plus_sprints_match_official_totals():
    for row in season.reconcile().values():
        assert row["gap"] == row["expected_gap"] and row["smallest_driver_gap"] >= 0


@has_store
def test_championship_uses_only_past_rounds(monkeypatch):
    a = season.simulate(2025, 10, draws=200)
    real = season.load

    def tampered(name, *args):
        f = real(name, *args)
        if name == "results":
            late = (f.season == 2025) & (f["round"] > 10)
            f.loc[late, "points"] = 0
            f.loc[late, "position"] = f.loc[late, "position"].to_numpy()[::-1]
        return f
    monkeypatch.setattr(season, "load", tampered)
    assert season.simulate(2025, 10, draws=200) == a
    assert sum(d["title"] for d in a["drivers"]) == pytest.approx(1)


@has_store
def test_published_win_probabilities_sum_to_one_and_skip_2023():
    f = pd.read_parquet(STORE / "published" / "forecasts.parquet")
    assert set(f.season) == {2024, 2025, 2026}
    assert np.allclose(f.groupby(["season", "round", "lap"]).win.sum(), 1, atol=1e-3)


# ---- API
@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from pitwall.api import app
    with TestClient(app) as c:
        yield c


@has_store
@pytest.mark.parametrize("path", ["health", "data", "races", "races/2025/6", "races/2023/1", "races/2026/9/explain?code=ANT&lap=20", "races/2025/3/laps?codes=VER,NOR",
                                  "strategy?season=2026&rd=9&lap=14&code=ANT", "tyres", "drivers", "championship?season=2025&after=20&out=VER", "telemetry", "models"])
def test_endpoints(client, path):
    r = client.get("/api/v1/" + path)
    assert r.status_code == 200 and r.json()


@has_store
def test_telemetry_starts_and_ends_on_the_line(client):
    x = client.get("/api/v1/telemetry").json()[0]
    d = client.get(f"/api/v1/telemetry/{x['season']}/{x['round']}/{x['code']}/{x['lap_number']}").json()
    assert abs(d["length"] / 5278 - 1) < .03 and d["t"][-1] <= d["lap_time"]


@has_store
@pytest.mark.parametrize("path,code", [("races/2025/30", 404), ("races/2025/99", 422), ("races/1999/1", 422), ("races/2024/3/explain?code=VER&lap=9", 409), ("races/2025/3/laps?codes=VER';DROP", 422),
                                       ("export/manifest.csv?season=2025&rd=3", 422), ("championship?season=2025&after=99", 404), ("strategy?season=2023&rd=5&lap=14&code=VER", 409)])
def test_bad_requests(client, path, code):
    if path.startswith("strategy?season=2023") and early_tyres():
        code = 200  # refused only as long as there is no tyre record
    assert client.get("/api/v1/" + path).status_code == code


@has_store
def test_host_and_file_access_are_restricted(client):
    assert client.get("/api/v1/health", headers=dict(host="evil.example")).status_code == 403
    for p in ("/demo/collect.py", "/demo/../collect.py", "/demo/%2e%2e/pyproject.toml", "/demo/local/store/quality.json"):
        assert client.get(p).status_code == 404


@has_store
def test_saved_model_reproduces_reported_score():
    from pitwall.config import REPORTS, load_model
    from pitwall.features import dataset
    b = load_model("race_frozen.pkl")
    report = json.loads((REPORTS / "race_model.json").read_text())
    d = [r for r in dataset() if r["season"] == 2025]
    p = predict.apply_temperature([b["models"][b["chosen"]].predict(r) for r in d], d, b["temperature"][b["chosen"]])
    assert np.mean([predict.race_scores(a, r)["nll"] for a, r in zip(p, d)]) == pytest.approx(report["tests"]["2025"][b["chosen"]]["nll"], abs=1e-3)
