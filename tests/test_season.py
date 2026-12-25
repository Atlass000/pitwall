"""Points rules, title simulation and the title study."""
import json

import numpy as np
import pandas as pd
import pytest

from pitwall import points, season, title_study
from pitwall.config import REPORTS, STORE

has_history = pytest.mark.skipif(not (STORE / "history" / "report.json").exists(), reason="history not built")
has_store = pytest.mark.skipif(not (STORE / "published" / "forecasts.parquet").exists(), reason="database not built")


# ---- rules
def test_dropped_results_by_hand():
    # 1988: the best eleven of sixteen. Fifteen wins of nine points and one of six leave 99.
    assert points.counted([9.] * 15 + [6], range(1, 17), 1988) == 99
    # 1967: the best five of the first six and the best four of the last five.
    assert points.counted([1, 2, 3, 4, 5, 6, 9, 9, 9, 9, 1], range(1, 12), 1967) == 20 + 36
    assert points.counted([[25, 0], [18, 25]], [1, 2], 2020).tolist() == [25, 43]
    assert points.counted([4] * 16, range(1, 17), 1988, team=True) == 64  # constructors dropped nothing from 1979 on


@has_history
def test_every_drivers_table_since_1950_is_rebuilt_exactly():
    for year in range(1950, 2027):
        c = points.check(year)
        assert c["agree"] == c["entrants"] and c["champion_rebuilt"], c


@has_history
def test_constructors_tables_differ_only_where_points_were_taken_away():
    wrong = {year: {w["who"] for w in c["wrong"]} for year in range(1958, 2027) if (c := points.check(year, True))["wrong"]}
    assert wrong == {1995: {"benetton/renault", "williams/renault"}, 2000: {"mclaren/mercedes"}, 2007: {"mclaren/mercedes"}, 2018: {"force-india/mercedes"}, 2020: {"racing-point/bwt-mercedes"}}


@has_history
def test_champions_who_owe_their_title_to_the_rules():
    names, rounds, gains = points.by_race(1988)
    prost, senna = names.index("alain-prost"), names.index("ayrton-senna")
    assert gains[prost].sum() > gains[senna].sum() and points.counted(gains[prost], rounds, 1988) < points.counted(gains[senna], rounds, 1988)


# ---- the simulation in the app's race archive
def small(monkeypatch, results, races=3, year=2025):
    """Two drivers of two teams on equal points, one race run, no race left unless `races` says so."""
    cal = pd.DataFrame(dict(season=year, round=range(1, races + 1)))
    sessions = pd.DataFrame(dict(year=[year, year], session_name="Sprint", is_cancelled=[False, True]))
    monkeypatch.setattr(season, "load", lambda name, *_: dict(results=results, races=cal, sessions=sessions)[name])
    monkeypatch.setattr(season, "season_model", lambda before=2025: (dict(w=np.zeros(3), mean=np.zeros(3), std=np.ones(3), grid=False), .1))


def table(rows):
    return pd.DataFrame([dict(season=2025, round=r, driver_id=d, driver=d, code=d, constructor=t, constructor_id=t, position=p, points=pts, grid=p, status="Finished") for r, d, t, p, pts in rows])


def test_equal_points_are_settled_by_wins(monkeypatch):
    small(monkeypatch, table([(1, "AAA", "x", 2, 20), (1, "BBB", "y", 1, 25), (2, "AAA", "x", 2, 20), (2, "BBB", "y", 5, 15)]), races=2)
    out = season.simulate(2025, 2, draws=200)
    assert out["remaining"] == 0 and {d["code"]: d["title"] for d in out["drivers"]} == pytest.approx(dict(BBB=1, AAA=0))
    assert {c["team"]: c["title"] for c in out["constructors"]} == pytest.approx(dict(y=1, x=0))


def test_a_cancelled_sprint_offers_no_points(monkeypatch):
    # 34 points behind with one race left: 25 and one sprint of 8 are not enough. The cancelled sprint must not count.
    small(monkeypatch, table([(1, "AAA", "x", 1, 40), (1, "BBB", "y", 2, 6), (2, "AAA", "x", 1, 0), (2, "BBB", "y", 2, 0)]), races=3)
    assert {d["code"]: d["can_win"] for d in season.simulate(2025, 2, draws=50)["drivers"]} == dict(AAA=True, BBB=False)


@has_store
def test_races_left_are_those_planned_at_the_time():
    assert season.simulate(2023, 5, draws=50)["remaining"] == 18  # Imola was still planned, 22 races were run
    assert season.simulate(2026, 1, draws=50)["remaining"] == 23


# ---- the study
@has_history
def test_study_simulation_equals_the_app_where_nothing_is_dropped():
    from pitwall import forecast
    ours, app = title_study.simulate(2008, 10, 3000), forecast.title(2008, 10, 3000, .3, .6)
    p, q = dict(zip(ours["driver"]["names"], ours["driver"]["chance"])), {d["driver"]: d["title"] for d in app["drivers"]}
    assert max(abs(p[d] - q[d]) for d in q) < .03 and ours["available"]["driver"] == app["max_points"]
    points_now = dict(zip(ours["driver"]["names"], ours["driver"]["points"]))
    assert all(points_now[d["driver"]] == d["points"] for d in app["drivers"])


@has_history
def test_title_study_does_not_see_later_rounds(monkeypatch):
    before = title_study.simulate(1988, 9, 200)
    t = dict(points.tables())
    r = t["results"].copy()
    late = (r.year == 1988) & (r["round"] > 9)
    r.loc[late, "points"] = 0.
    r.loc[late, "position_number"] = r.loc[late, "position_number"].to_numpy()[::-1]
    d = title_study.data().copy()
    ahead = (d.year == 1988) & (d["round"] > 9)
    d.loc[ahead, ["score", "q_gap", "dnf"]] = .5
    monkeypatch.setattr(points, "tables", lambda: t | dict(results=r))
    monkeypatch.setattr(title_study, "data", lambda: d)
    after = title_study.simulate(1988, 9, 200)
    for who in ("driver", "team"):
        one, two = (dict(zip(v[who]["names"], v[who]["chance"])) for v in (before, after))
        assert {k: v for k, v in one.items() if v} == {k: v for k, v in two.items() if v}


def test_tables_learn_only_from_what_was_added():
    t = title_study.Tables()
    pts, reach = np.array([50., 40, 0]), np.array([90., 80, 40])
    first = t.leader(pts, reach, 0)
    assert first.tolist() == [.5, .5, 0]  # nothing seen yet, and the third cannot catch up any more
    t.add([(pts, 40., 0, np.array([True, False, False]))] * 8)
    assert t.leader(pts, reach, 0)[0] == .9 and t.leader(pts, reach, 1)[0] == .5
    p = t.table(pts, reach, 40., 0)
    assert p.sum() == pytest.approx(1) and p[2] == 0 and p[0] > .85


def test_calibration_slope_finds_forecasts_that_are_too_sure():
    rng = np.random.default_rng(0)
    p = rng.uniform(.05, .95, 20000)
    won = (rng.random(20000) < p) * 1.
    sure = 1 / (1 + ((1 - p) / p) ** 2)
    assert title_study.slope(p, won)[1] == pytest.approx(1, abs=.06) and title_study.slope(sure, won)[1] == pytest.approx(.5, abs=.04)


def test_published_title_report_is_complete():
    r = json.loads((REPORTS / "championship_v7.json").read_text())
    assert sum(c["agree"] for c in r["rules"]["driver"]) == sum(c["entrants"] for c in r["rules"]["driver"]) == 1683
    for who, seasons in (("driver", 46), ("team", 41)):
        block = r[who]["groups"]["1958 to 2003, never scored before"]
        assert set(block) == set(title_study.METHODS) and all(v["seasons"] == seasons for v in block.values())
