"""Driver fingerprint: which laps count, what is a pass, that asked races never teach, and the answers of the endpoint. Synthetic rows test logic only."""
import json

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pitwall import fingerprint as fp
from pitwall import fingerprint_study as fs
from pitwall import routes_fingerprint, telemetry_look
from pitwall.config import REPORTS, STORE

has_store = pytest.mark.skipif(not (STORE / "published" / "forecasts.parquet").exists(), reason="database not built")


def season_of(rng, driver, car, races=24, seasons=(2023, 2024), teams=5, noise=1.):
    """Made-up races: every input is car + driver + noise. `driver` and `car` set how much each of them matters."""
    d, c = rng.normal(0, driver, (2 * teams, len(fp.FEATURES))), rng.normal(0, car, (teams, len(fp.FEATURES)))
    rows = [dict(season=s, round=r, circuit=f"c{r % 12}", code=f"D{i:02}", driver=f"D{i:02}", team=f"t{i // 2}", constructor=f"t{i // 2}", laps=40, chances=9, passes=1, attacks=9, lost=1, tyre_slope=np.nan,
                 **dict(zip(fp.FEATURES, d[i] + c[i // 2] + rng.normal(0, noise, len(fp.FEATURES))))) for s in seasons for r in range(1, races + 1) for i in range(2 * teams)]
    t = pd.DataFrame(rows)
    return t.assign(order=t.season * 100 + t["round"])


# ---- passes
def test_a_pass_needs_a_green_lap_and_no_stop():
    end = np.array([[0, 90, 180., 270], [0, 91, 179., 269], [0, 95, 185, 275]])  # the second car passes the first on lap 2
    ok = np.ones(end.shape, bool)
    f = fp.battles(end, ok, ok)
    assert f[1, :2].tolist() == [1, 1] and f[0, 2:].tolist() == [1, 1]
    assert f[2, 0] == 0  # four seconds behind is not a chance
    stop = ok.copy()
    stop[0, 2] = False  # the car ahead went to the pits, so the place is not a pass
    assert fp.battles(end, stop, stop)[1, 1] == 0


def test_traffic_counts_lapped_cars_and_the_leader_is_free():
    end = np.array([[0, 90., 180], [0, 178.5, np.nan]])
    gap = fp.ahead(np.where(end == 0, np.nan, end))
    assert gap[0, 1] == 99 and gap[0, 2] == pytest.approx(1.5) and gap[1, 1] == pytest.approx(88.5)


def test_places_gained_at_the_start_compare_with_earlier_races_only():
    res = pd.DataFrame([dict(season=2025, round=r, driver_number=1, grid=10) for r in (1, 2, 3)])
    first = {(2025, 1, 1): 8, (2025, 2, 1): 8, (2025, 3, 1): 8}
    s = fp.starts(res, first)
    assert s[2025, 1, 1] == 2 and s[2025, 2, 1] == pytest.approx(2 - 2 / 11)
    assert fp.starts(res, first | {(2025, 3, 1): 1})[2025, 2, 1] == s[2025, 2, 1]


def test_views_split_a_row_into_car_and_driver():
    t = pd.DataFrame(dict(order=[1, 1, 1], team=["a", "a", "b"], code=["X", "Y", "Z"], pace=[1., 3, 5]))
    v = fp.views(t, ("pace",))
    assert v["mate"].pace.tolist()[:2] == [-2, 2] and v["car"].pace.tolist()[:2] == [2, 2] and v["mate"].pace.isna().tolist() == [False, False, True]
    assert fp.lineage("rb") == fp.lineage("alphatauri") and fp.lineage("audi") == fp.lineage("alfa") != fp.lineage("rb")


# ---- the real archive
@has_store
def test_no_lap_under_caution_in_the_pits_or_on_wet_tyres_is_used():
    laps, why = fp.laps_used()
    c = laps[laps.clean]
    assert not (c.out | c["in"] | c.wet | (c.lap_number == 1) | c.slow_field).any() and sum(why.values()) == len(laps)
    windows = fp.load("neutral")
    end = c.date_start + pd.to_timedelta(c.lap_duration, unit="s")
    for w in windows.head(20).itertuples():
        assert not ((c.session_key == w.session_key) & (c.date_start < w.end) & (end > w.start)).any()


@has_store
def test_profile_before_a_race_ignores_that_race_and_later_ones():
    t = fp.race_table()
    changed = t.copy()
    late = changed.order >= 202510
    changed.loc[late, fp.FEATURES] = 99.
    small = dict(season=2025, draws=50)
    assert fs.profile(t, before=202510, **small) == fs.profile(changed, before=202510, **small)
    assert fs.profile(t, **small) != fs.profile(changed, **small)


# ---- the tests of the study, on made-up rows whose answer is known
def test_pure_car_gives_a_coin_and_pure_driver_is_found():
    car = season_of(np.random.default_rng(1), 0, 2)
    who = season_of(np.random.default_rng(2), 1, 0)
    for t, low, high in ((car, .4, .6), (who, .97, 1)):
        cars, pairs = fs.run(t, fp.views(t)["field"].to_numpy(float), "Unseen races", fs.Scale)
        assert low <= pairs.right.mean() <= high
    # One input says little: with 40 teams the drawn variances themselves scatter by a third. So the middle of all 18 is checked.
    middle = lambda t: np.median([v["car_share"] for v in fs.variance(t, fp.FEATURES, draws=2).values()])
    assert middle(car) > .95 and middle(who) < .4
    assert middle(season_of(np.random.default_rng(3), 2, 2, teams=40, races=10)) == pytest.approx(.5, abs=.07)


@pytest.mark.parametrize("name", ["Nearest mean", "PCA 3", "LDA", "Autoencoder", "Siamese"])
def test_what_is_learned_does_not_depend_on_the_asked_races(name):
    t = season_of(np.random.default_rng(4), 1, 1, races=8)
    X = t[fp.FEATURES].to_numpy(float)
    known = (t.season == 2023).to_numpy()
    make = {"Autoencoder": lambda: fs.Net("auto", 3), "Siamese": lambda: fs.Net("siamese", 3)}.get(name, fs.METHODS[name])
    probe = X[:5]
    a = make().fit(X[known], t.code[known])(probe)
    Y = X.copy()
    Y[~known] = 1e3
    b = make().fit(Y[known], t.code[known])(probe)
    np.testing.assert_array_equal(a, b)
    seen = []

    class Spy(fs.Scale):
        def fit(self, X, *_):
            seen.append(len(X))
            return super().fit(X)
    for k, asked in fs.splits(t, "Unseen circuits"):
        fs.ask(t, X, k, asked, Spy)
        assert not (k & asked).any() and seen[-1] == k.sum() and not set(t.circuit[k]) & set(t.circuit[asked])


def test_team_only_rule_guesses_between_team_mates():
    t = season_of(np.random.default_rng(5), 0, 3)
    car = fp.views(t)["car"].to_numpy(float)
    cars, pairs = fs.run(t, car, "Unseen races", None, car)
    assert cars.top1.mean() == pytest.approx(.5, abs=.02) and (pairs.right == .5).all()


def test_only_the_first_season_in_a_new_team_counts_as_a_change():
    t = pd.DataFrame([dict(code=c, team=m, season=s) for c, m, s in (("A", "x", 2024), ("A", "y", 2025), ("A", "y", 2026), ("B", "y", 2024), ("B", "y", 2025))])
    cars = pd.DataFrame(dict(order=[202501, 202601, 202501], code=["A", "A", "B"], team=["y"] * 3))
    pairs = pd.DataFrame(dict(order=[202501, 202601], team=["y", "y"], pair=["A-B@y", "A-B@y"]))
    c, p = fs.moved(t, cars, pairs)
    assert c[["order", "code"]].values.tolist() == [[202501, "A"]] and p.order.tolist() == [202501]


def test_intervals_resample_whole_groups():
    v = np.repeat([0., 1.], 100)
    wide, narrow = fs.boot(v, np.repeat(["a", "b"], 100)), fs.boot(v, np.arange(200))
    assert wide == [0, 1] and narrow[1] - narrow[0] < .2


# ---- telemetry
def test_warping_forgives_a_shift_and_not_a_difference():
    x = np.sin(np.arange(60) / 5)
    assert telemetry_look.warp(x, np.roll(x, 2)) < .3 * np.abs(x - np.roll(x, 2)).mean()
    assert telemetry_look.warp(x, x + 5) > 3 and telemetry_look.warp(x, x) == 0


def test_shuffled_names_are_the_control():
    rng = np.random.default_rng(6)
    who, when = np.repeat(np.arange(15), 2), np.tile([1, 2], 15)
    own = telemetry_look.beyond_chance(np.repeat(rng.normal(size=15), 2) + .1 * rng.normal(size=30), who, when, 500)
    none = telemetry_look.beyond_chance(rng.normal(size=30), who, when, 500)
    assert own["p"] < .01 and none["p"] > .01 and own["share"] > .9


# ---- reports and endpoint
@pytest.fixture
def web():
    app = FastAPI()
    app.include_router(routes_fingerprint.router)
    return TestClient(app)


def test_endpoint_carries_label_warning_and_sample_sizes(web):
    r = web.get("/api/v1/fingerprint").json()
    assert r["kind"] == "estimated" and "not a driving style" in r["warning"] and json.dumps(r, allow_nan=False)
    assert all(s["pairs"] > 0 and s["meetings"] > 0 for n, s in r["tests"][f"{r['choice']['chosen']['method']}, {r['choice']['chosen']['view']}"].items())
    s = web.get("/api/v1/fingerprint/2026").json()
    assert all(c["low"] <= c["mean"] <= c["high"] and c["races"] >= 5 for d in s["drivers"] for v in ("field", "mate") for c in d[v].values())
    t = web.get("/api/v1/fingerprint/telemetry").json()
    assert t["status"] == "exploratory" and t["laps"] == 40 and all(c["laps"] <= 40 for c in t["corner_tests"])
    assert web.get("/api/v1/fingerprint/2031").status_code in (404, 422) and web.get("/api/v1/title-scores").status_code == 200


def test_verdict_follows_the_written_rule():
    r = json.loads((REPORTS / "fingerprint_v7.json").read_text())
    c = r["choice"]["chosen"]
    assert c == {k: max(r["choice"]["table"], key=lambda x: x["mean"])[k] for k in ("method", "view")}
    assert r["verdict"] == fs.verdict(r["tests"][f"{c['method']}, {c['view']}"])
