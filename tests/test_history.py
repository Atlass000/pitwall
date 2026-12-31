"""History and pre-race forecasts. Tests marked `built` need: python -m pitwall.history --download"""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from pitwall import forecast, history

built = pytest.mark.skipif(not history.DB.exists(), reason="history not built")


@pytest.mark.parametrize("text,kind", [("Engine", "mechanical"), ("Collision damage", "accident"), ("Spun off", "accident"), ("Driver unwell", "other"), ("Gearbox", "mechanical"), (None, None), ("", None)])
def test_retirement_reasons(text, kind):
    assert history.retirement_kind(text) == kind


def test_download_refuses_a_changed_file(tmp_path, monkeypatch):
    class Reply:
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def read(self, _): return b"not the file"
    monkeypatch.setattr(history.urllib.request, "urlopen", lambda *a, **k: Reply())
    with pytest.raises(ValueError, match="checksum"):
        history.download(tmp_path / "x.zip")
    assert not (tmp_path / "x.zip").exists()


def test_shared_favourites_share_the_credit():
    assert forecast.favourite(np.array([.5, .3, .2])) == 1
    assert forecast.favourite(np.array([.4, .4, .2])) == .5
    assert forecast.favourite(np.array([.2, .5, .3])) == 0


def test_points_scales():
    assert forecast.scale(2002)[0] == 10 and forecast.scale(2009)[1] == 8 and forecast.scale(2010).sum() == 101
    assert forecast.scale(2021, True).tolist() == [3, 2, 1] and forecast.scale(2022, True).sum() == 36


def test_order_model_learns_a_planted_effect():
    rng = np.random.default_rng(0)
    races = []
    for _ in range(300):
        d = pd.DataFrame(dict(x=rng.normal(size=10), noise=rng.normal(size=10)))
        races.append(d.iloc[np.argsort(-(1.5 * d.x + rng.gumbel(size=10)))])
    m = forecast.Order(["x", "noise"], l2=.01, depth=3).fit(races)
    assert m.w[0] / m.std[0] == pytest.approx(1.5, abs=.2)
    assert abs(m.w[1] / m.std[1]) < .15


@built
def test_race_points_rebuild_every_official_season_total():
    c = history.checks({n: history.table(n) for n in ("results", "sprint", "driver_standings", "races")})
    assert c["driver_seasons_checked"] > 800
    assert c["mismatches"] == [] and c["duplicate_results"] == 0


@built
def test_later_races_cannot_change_earlier_features(monkeypatch):
    keep = history.prerace(2018)
    cut = int(keep[keep.year == 2020].race_id.min())
    real = history.table

    def corrupted(name):
        t = real(name)
        if "race_id" in t:
            later = t.race_id > cut
            for c in t.columns.intersection(["points", "time_millis", "q1_millis", "q2_millis", "q3_millis", "grid_position_number", "position_display_order"]):
                t.loc[later, c] = t.loc[later, c].sample(frac=1, random_state=1).to_numpy()
        return t
    monkeypatch.setattr(history, "table", corrupted)
    after = history.prerace(2018)
    a, b = (d[d.race_id <= cut].sort_values(["race_id", "driver_id"])[history.FEATURES].to_numpy(float) for d in (keep, after))
    np.testing.assert_allclose(a, b)
    assert not np.allclose(keep[keep.race_id > cut].sort_values(["race_id", "driver_id"]).form, after[after.race_id > cut].sort_values(["race_id", "driver_id"]).form)


@built
def test_this_race_result_is_not_a_feature_of_itself(monkeypatch):
    """Swap the finishing order and points of one race. Its own features must stay the same."""
    keep = history.prerace(2018)
    one = int(keep[keep.year == 2021].race_id.iloc[0])
    real = history.table

    def flipped(name):
        t = real(name)
        if name == "results":
            m = t.race_id == one
            t.loc[m, "position_display_order"] = t.loc[m, "position_display_order"].to_numpy()[::-1]
            t.loc[m, "points"] = 0
        return t
    monkeypatch.setattr(history, "table", flipped)
    after = history.prerace(2018)
    a, b = (d[d.race_id == one].set_index("driver_id")[history.FEATURES].sort_index() for d in (keep, after))
    np.testing.assert_allclose(a.to_numpy(float), b.to_numpy(float))


@built
def test_title_chances_are_probabilities_and_end_with_the_champion():
    early, end = forecast.title(2008, 10, 500), forecast.title(2008, 18, 200)
    assert sum(d["title"] for d in early["drivers"]) == pytest.approx(1)
    assert sum(c["title"] for c in early["constructors"]) == pytest.approx(1)
    assert end["drivers"][0]["driver"] == "lewis-hamilton" and end["drivers"][0]["title"] == 1 and end["remaining"] == 0
    # Double points at the 2014 finale: 50 for a win, not 25.
    assert forecast.title(2014, 18, 50)["max_points"] == 50


def test_the_calendar_is_the_one_known_at_the_time():
    planned = lambda year, last: [forecast.races_planned(year, r, last) for r in range(1, last + 1)]
    assert planned(2020, 17)[:8] == [8, 10, 10, 13, 13, 13, 17, 17]
    assert planned(2026, 23)[:3] == [24, 22, 22] and planned(2026, 23)[10] == 23
    assert planned(2008, 18) == [18] * 18


@built
def test_title_forecast_does_not_know_races_added_later():
    first = forecast.title(2020, 1, 50)
    assert first["remaining"] == 7 and first["max_points"] == 7 * 26  # 25 and a point for the fastest lap
    assert forecast.title(2023, 5, 50)["remaining"] == 18  # Imola was still planned


@built
def test_history_api():
    from pitwall import routes_history
    from pitwall.api import app
    client = TestClient(app, raise_server_exceptions=False)
    get = lambda u: client.get("/api/v1/history/" + u)
    s = get("seasons").json()["seasons"]
    assert s[0]["year"] == 1950 and s[0]["driver"] == "Nino Farina" and len(s) == 77
    race = get("races/2008/1").json()
    assert race["results"][0]["driver"] == "Lewis Hamilton"
    assert len(routes_history.prerace_rows()) == 459
    assert sum(r["win"] or 0 for r in race["results"]) == pytest.approx(1, abs=.01)
    assert race["forecast"]["kind"] == "predicted" and race["forecast"]["trained_on"] == "2000 to 2007"
    t = get("title/2008/17").json()
    assert t["kind"] == dict(chance="predicted", simulated="simulated", points="measured")
    assert sum(d["chance"] for d in t["drivers"]) == pytest.approx(1, abs=.01)
    gone = get("title/2008/17?out=lewis-hamilton").json()
    assert all(d["chance"] is None for d in gone["drivers"]) and gone["kind"]["simulated"] == "simulated"
    chance = lambda r: next(d["simulated"] for d in r["drivers"] if d["id"] == "lewis-hamilton")
    assert chance(gone) < chance(t)  # sitting out the final costs him
    assert get("title/2008/17?out=A%20B").status_code == 422
    assert get("races/2008/29").status_code == 404 and get("title/2008/25").status_code == 404 and get("seasons/1949").status_code == 422


@built
def test_published_report_matches_the_published_forecasts():
    import json

    from pitwall.config import REPORTS
    file = REPORTS / "prerace_v6.parquet"
    report = json.loads((REPORTS / "forecast_v6.json").read_text())
    f = pd.read_parquet(file).merge(history.prerace(2004)[["race_id", "driver_id", "year", "finish", "dnf"]].astype({"driver_id": str}), on=["race_id", "driver_id"])
    won = f[(f.finish == 1) & f.year.between(2014, 2022)]
    assert -np.log(won.win).mean() == pytest.approx(report["test"]["winner"]["Blend"]["nll"], abs=1e-6)
    assert report["decision"]["title"] == "Gap" and report["test"]["title_vs_gap"]["Simulation"]["vs_baseline"]["high"] > 0


@built
def test_the_app_opens_without_the_private_timing_data(monkeypatch, tmp_path):
    from pitwall import api
    monkeypatch.setattr(api, "DB", tmp_path / "none.duckdb")
    with TestClient(api.app) as client:
        assert client.get("/api/v1/health").json()["status"] == "degraded"
        assert client.get("/api/v1/history/seasons/1976").status_code == 200
        r = client.get("/api/v1/races")
        assert r.status_code == 503 and "licence" in r.json()["detail"]


@built
def test_stored_features_are_the_calculated_ones_and_never_old(monkeypatch, tmp_path):
    import shutil
    folder = tmp_path / "history"
    shutil.copytree(history.H, folder)
    for f in folder.glob("features-*"):
        f.unlink()
    monkeypatch.setattr(history, "H", folder)
    fresh = history.prerace()
    history.store_features()
    pd.testing.assert_frame_equal(history.stored_features(), fresh, check_dtype=False)
    monkeypatch.setattr(history, "prerace", lambda first=1994: "calculated again")  # other code, so the stored file no longer counts
    assert history.stored_features() == "calculated again"


def test_a_newer_release_is_taken_only_after_its_checks(tmp_path, monkeypatch):
    """An invented release made from the stored file. Nothing is downloaded."""
    import hashlib
    import io
    import json
    import zipfile

    from pitwall import history as h
    if not h.ZIP.exists():
        pytest.skip("needs the stored release")
    real = h.ZIP.read_bytes()

    def without(name="f1db-races.csv", rows=1):
        out, src = io.BytesIO(), zipfile.ZipFile(io.BytesIO(real))
        with zipfile.ZipFile(out, "w") as z:
            for i in src.infolist():
                body = src.read(i)
                z.writestr(i, body.rstrip(b"\n").rsplit(b"\n", rows)[0] + b"\n" if i.filename == name else body)
        return out.getvalue()
    monkeypatch.setattr(h, "H", tmp_path / "history")
    monkeypatch.setattr(h, "DB", tmp_path / "history.duckdb")
    monkeypatch.setattr(h, "store_features", lambda: None)
    path, home, sent = tmp_path / "f1db.zip", "https://github.com/f1db/f1db/releases/download/", {}

    def release(body, name="v2027.1.0", digest=None, address=None):
        url = address or f"{home}{name}/f1db-csv.zip"
        sent.update({h.LATEST: json.dumps(dict(tag_name=name, assets=[dict(name="f1db-csv.zip", digest=digest or "sha256:" + hashlib.sha256(body).hexdigest(), browser_download_url=url)])).encode(), url: body})
    monkeypatch.setattr(h, "fetch", lambda url, most: sent[url])
    release(without(), "v2027.0.0")
    assert h.newest(path) == "v2027.0.0" == h.version() and h.newest(path) is None
    release(real)
    assert h.newest(path) == "v2027.1.0" == h.version()
    stored = path.read_bytes()
    release(without(), "v2027.2.0")
    with pytest.raises(ValueError, match="lacks 1 races"):
        h.newest(path)
    release(without("f1db-races-race-results.csv", 200), "v2027.2.0")
    with pytest.raises(ValueError, match="lacks the results of"):
        h.newest(path)
    release(real, "v2020.1.0", digest="sha256:" + "2" * 64)
    with pytest.raises(ValueError, match="older than the stored"):
        h.newest(path)
    release(b"something else", digest="sha256:" + "0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        h.newest(path)
    release(real, address="https://example.org/f1db-csv.zip", digest="sha256:" + "1" * 64)
    with pytest.raises(ValueError, match="no file"):
        h.newest(path)
    assert path.read_bytes() == stored and h.version() == "v2027.1.0"
