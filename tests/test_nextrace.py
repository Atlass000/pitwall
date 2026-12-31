"""The forecast before a race. All weekends of 2027 here are invented to test logic. No score is ever taken from them. Tests marked `built` need: python -m pitwall.history --download"""
import copy
import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from pitwall import history, nextrace, routes_next
from pitwall.config import InputError

built = pytest.mark.skipif(not history.DB.exists(), reason="history not built")
RACE = datetime(2027, 3, 14, 15, tzinfo=timezone.utc)
CARS = [("lando-norris", "mclaren"), ("oscar-piastri", "mclaren"), ("george-russell", "mercedes"), ("kimi-antonelli", "mercedes"), ("charles-leclerc", "ferrari"), ("lewis-hamilton", "ferrari"), ("max-verstappen", "red-bull"), ("isack-hadjar", "red-bull"),
        ("alexander-albon", "williams"), ("carlos-sainz-jr", "williams"), ("pierre-gasly", "alpine"), ("franco-colapinto", "alpine"), ("esteban-ocon", "haas"), ("oliver-bearman", "haas")]
FEW = dict(draws=3000)


def at(hours):
    return RACE + timedelta(hours=hours)


def invented(**more):
    """An invented weekend in March 2027 with everything still ahead."""
    when = dict(fp1=-51, fp2=-47, fp3=-28, qualifying=-24, race=0)
    return dict(season=2027, round=1, name="Invented Grand Prix (test data)", circuit_id="melbourne", race_utc=nextrace.stamp(RACE), sprint=False, read_utc=nextrace.stamp(at(-100)),
                sessions=[dict(name=n, start_utc=nextrace.stamp(at(h)), state="waiting") for n, h in when.items()], entries=[dict(driver_id=d, constructor_id=t, number=i + 1, code=None, name=None, new=False, source="invented") for i, (d, t) in enumerate(CARS)],
                results={}, grid=None, weather=None, facts=[], sources=[]) | more


def run_until(name, state=None):
    """The same weekend after a session, with invented times: the order of the entry list, 0.1% apart."""
    s = state or invented()
    for x in s["sessions"]:
        n = x["name"]
        x["state"] = "done"
        if n == "qualifying" or n == "sprint_qualifying":
            s["results"][n] = [dict(driver_id=e["driver_id"], position=i + 1, q1_ms=80000 + 80 * i, q2_ms=None, q3_ms=None) for i, e in enumerate(s["entries"])]
        elif n.startswith("fp"):
            s["results"][n] = [dict(driver_id=e["driver_id"], best_ms=81000 + 80 * i, laps=20) for i, e in enumerate(s["entries"])]
        s["read_utc"] = nextrace.stamp(nextrace.moment(x["start_utc"]) + timedelta(hours=2))
        if n == name:
            return s
    raise AssertionError(name)


def on_grid():
    s = run_until("qualifying")
    return s | dict(grid=[dict(driver_id=e["driver_id"], position=i + 1) for i, e in enumerate(s["entries"])], read_utc=nextrace.stamp(at(-3)))


def fact(kind, driver, n=1, **more):
    return dict(id=f"f{n}", kind=kind, driver_id=driver, constructor_id=None, places=None, title="Invented headline", source=dict(name="test", url="https://example.org"), published_utc=nextrace.stamp(at(-30)), read_utc=nextrace.stamp(at(-29)),
                status="official", usable=True, why_not=None) | more


def by(f):
    return {d["driver_id"]: d for d in f["drivers"]}


def adds_up(f):
    n = len(f["drivers"])
    for k, total in (("win", 1), ("podium", 3), ("points", min(10, n))):
        assert sum(d[k] for d in f["drivers"]) == pytest.approx(total, abs=1e-3)
        assert all(0 <= d[k] <= 1 for d in f["drivers"])
    assert all(d["points"] + d["retire"] <= 1 + 2e-5 and d["without_news"]["points"] <= 1 for d in f["drivers"])  # a retired car scores nothing, without exception. 2e-5 is rounding
    assert all(d["win"] <= d["podium"] + 2e-5 and d["podium"] <= d["points"] + 2e-5 and 0 < d["retire"] < 1 and 1 <= d["grid"]["low"] <= d["grid"]["middle"] <= d["grid"]["high"] <= n for d in f["drivers"])
    assert [d["win"] for d in f["drivers"]] == sorted((d["win"] for d in f["drivers"]), reverse=True)


# ---------------------------------------------------------------- without the history
def test_chances_add_up_and_a_sure_winner_stays_below_one():
    score = np.random.default_rng(1).normal(size=(500, 20))
    score[:, 0] = 12
    p = nextrace.chances(score, nextrace.Noise([f"d{i}" for i in range(20)], 500).race)
    assert p["win"].sum() == pytest.approx(1) and p["podium"].sum() == pytest.approx(3) and p["points"].sum() == pytest.approx(10)
    assert (p["win"] <= p["podium"] + 1e-9).all() and (p["podium"] <= p["points"] + 1e-9).all() and p["points"].max() <= 1


def test_a_car_that_retires_in_a_draw_scores_nothing():
    n = 22
    noise = nextrace.Noise([f"d{i}" for i in range(n)], 4000)
    chance = np.linspace(.05, .5, n)
    gone = nextrace.retired(noise.exit, chance)
    assert gone.mean(0) == pytest.approx(chance, abs=.03) and ((~gone).sum(1) >= 10).all()
    p = nextrace.chances(np.linspace(6, 0, n)[None], noise.race, gone)
    assert [p[k].sum() for k in ("win", "podium", "points")] == pytest.approx([1, 3, 10])
    assert (p["win"] <= p["podium"] + 1e-9).all() and (p["podium"] <= p["points"] + 1e-9).all() and (p["points"] + gone.mean(0) <= 1 + 1e-9).all()
    always = np.zeros((4000, n), bool)
    always[:, 0] = True
    p = nextrace.chances(np.linspace(6, 0, n)[None], noise.race, always)
    assert p["win"][0] == p["podium"][0] == p["points"][0] == 0
    few = nextrace.retired(noise.exit[:, :6], np.full(6, .95))
    assert ((~few).sum(1) >= 3).all()


@built
def test_retirement_is_one_picture_at_every_stage():
    """The page showed points 99% and retire 9% for one car. A full field of 22 cars, invented order."""
    more = [("liam-lawson", "racing-bulls"), ("arvid-lindblad", "racing-bulls"), ("nico-hulkenberg", "audi"), ("gabriel-bortoleto", "audi"), ("fernando-alonso", "aston-martin"), ("lance-stroll", "aston-martin"), ("sergio-perez", "cadillac"), ("valtteri-bottas", "cadillac")]
    cars = [dict(driver_id=d, constructor_id=t) for d, t in CARS + more]
    q = run_until("qualifying", invented(entries=cars))
    grid = q | dict(grid=[dict(driver_id=c["driver_id"], position=i + 1) for i, c in enumerate(cars)], read_utc=nextrace.stamp(at(-3)))
    for s in (invented(entries=cars), run_until("fp3", invented(entries=cars)), q, grid):
        f = nextrace.forecast(s, nextrace.moment(s["read_utc"]))
        assert len(f["drivers"]) == 22
        adds_up(f)


def test_the_luck_of_a_driver_does_not_depend_on_the_others():
    a, b = nextrace.Noise(["x", "y", "z"], 50), nextrace.Noise(["z", "x"], 50)
    assert (a.race[:, 0] == b.race[:, 1]).all() and (a.grid[:, 2] == b.grid[:, 0]).all()


def test_drops_after_qualifying_are_as_frequent_as_in_the_past():
    d = pd.DataFrame(dict(started=True, sprint_made_grid=False, qpos=np.tile(np.arange(1., 11), 100), grid=np.tile(np.arange(1., 11), 100), grid_position_number=np.tile(np.arange(1., 11), 100)))
    d.loc[:49, "grid"] = d.qpos[:50] + 5
    d.loc[50:69, "grid_position_number"] = np.nan
    s = nextrace.Slip().fit(d)
    assert s.last == .02 and s.drop == .05 and set(s.sizes) == {5.}
    key = s.draw(np.arange(1., 11), np.random.default_rng(0).random((20000, 10)), np.arange(10) == 0)
    assert (key[:, 0] == 1).all()  # a known penalty is not drawn a second time
    assert (key[:, 5] > 500).mean() == pytest.approx(.02, abs=.005) and ((key[:, 5] > 6) & (key[:, 5] < 500)).mean() == pytest.approx(.05, abs=.007)


def test_practice_gaps_are_never_filled_from_qualifying():
    gap = nextrace.fill_practice(pd.Series([0., 1., np.nan, np.nan]), pd.Series([1, 1, 1, 1]), pd.Series(["a", "b", "b", "c"]))
    assert gap.tolist() == [0, 1, 1, .75]
    assert nextrace.fill_practice(pd.Series([np.nan, np.nan]), pd.Series([1, 1]), pd.Series(["a", "b"])).nunique() == 1


def test_news_has_defined_effects_and_every_other_fact_a_reason():
    s = invented(facts=[fact("grid_penalty", "lando-norris", 1, places=5, status="reported"), fact("grid_penalty", "lando-norris", 2, places=3), fact("upgrade", "max-verstappen", 3), fact("power_unit", "max-verstappen", 4), fact("not_racing", "carlos-sainz-jr", 5),
                        fact("substitution", "invented-driver", 6, constructor_id="williams"), fact("substitution", "another-driver", 7, constructor_id="ferrari"), fact("grid_penalty", "nobody", 8, places=5), fact("grid_penalty", "esteban-ocon", 9),
                        fact("grid_penalty", "pierre-gasly", 10, places=5, usable=False, why_not="two drivers are named"), fact("pit_lane_start", "oliver-bearman", 11), fact("grid_penalty", "oliver-bearman", 12, places=10), fact("pit_lane_start", "kimi-antonelli", 13, published_utc=None),
                        fact("not_racing", "kimi-antonelli", 14, published_utc=nextrace.stamp(at(-19))), fact("made_up_kind", "kimi-antonelli", 15), fact("not_racing", None, 16)])
    before, cars, moves, used, ignored = nextrace.news(s, s["entries"], False, at(-20))
    assert before == s["entries"] and moves == {"lando-norris": 3., "oliver-bearman": None}
    assert {c["driver_id"] for c in cars} == {d for d, _ in CARS} - {"carlos-sainz-jr"} | {"invented-driver"}
    assert [u["fact_id"] for u in used] == ["f5", "f6", "f11", "f2"]
    assert len(used) + len(ignored) == len(s["facts"]) and all(i["why"] for i in ignored)
    why = {i["fact_id"]: i["why"] for i in ignored}
    assert "after the time" in why["f14"] and why["f10"] == "two drivers are named" and "already counted" in why["f1"] and "whose seat" in why["f7"]
    _, _, moves, _, ignored = nextrace.news(s, s["entries"], True, at(-20))
    assert moves == {"oliver-bearman": None} and any("already contains" in i["why"] for i in ignored)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """An empty folder for weekends, and no season file."""
    monkeypatch.setattr(nextrace, "FOLDER", tmp_path / "next")
    monkeypatch.setattr(nextrace, "SEASONS", tmp_path)

    def put(state):
        file = nextrace.folder(state["season"], state["round"]) / "state.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(state), encoding="utf8")
    return put


@pytest.fixture
def simple(monkeypatch):
    """Locks without the models."""
    monkeypatch.setattr(nextrace, "forecast", lambda s, now: dict(season=s["season"], round=s["round"], stage="before_weekend", made_utc=nextrace.stamp(now),
                        drivers=[dict(driver_id=d, win=1 / 14, podium=3 / 14, points=10 / 14) for d, _ in CARS]))


def test_locks_form_a_chain_and_a_change_is_seen(desk, simple):
    for i in range(3):
        desk(invented(name=f"Invented {i}"))
        assert nextrace.lock(2027, 1, at(-90 + i))["seq"] == i + 1
    assert nextrace.lock(2027, 1, at(-80))["seq"] == 3  # nothing new, no new line
    rows, bad = nextrace.locks(2027, 1)
    assert len(rows) == 3 and not bad and rows[0]["previous_sha256"] == nextrace.ZERO and rows[2]["previous_sha256"] == rows[1]["sha256"]
    file = nextrace.folder(2027, 1) / "locks.jsonl"
    text = file.read_text()
    lines = text.splitlines(keepends=True)
    for broken in (text.replace('"win": 0.07', '"win": 0.09', 1), "".join(lines[1:]), lines[0] + lines[2], lines[1] + lines[0] + lines[2], text + "{\n"):
        file.write_text(broken)
        assert nextrace.locks(2027, 1)[1]
        with pytest.raises(InputError, match="damaged"):
            nextrace.lock(2027, 1, at(-70))
        assert file.read_text() == broken


def test_no_lock_after_the_start_or_without_a_start_time(desk, simple):
    desk(invented())
    for late in (at(0), at(5)):
        with pytest.raises(InputError, match="started"):
            nextrace.lock(2027, 1, late)
    desk(invented(race_utc=None, sessions=[]))
    with pytest.raises(InputError, match="start time"):
        nextrace.lock(2027, 1, at(-90))
    assert not (nextrace.folder(2027, 1) / "locks.jsonl").exists()


def test_scores_come_from_the_last_lock_of_a_stage_and_wait_for_the_result(desk, simple, monkeypatch):
    desk(invented())
    nextrace.lock(2027, 1, at(-90))
    monkeypatch.setattr(nextrace, "result", lambda *_: None)
    assert "no result" in nextrace.score(2027, 1)["note"]
    monkeypatch.setattr(nextrace, "result", lambda *_: [d for d, _ in CARS])
    monkeypatch.setattr(nextrace, "results_known", lambda: pd.DataFrame(dict(year=[2027], round=[1], over=[pd.Timestamp(at(4))])))
    s = nextrace.score(2027, 1)
    assert s["stages"]["before_weekend"]["nll"] == pytest.approx(np.log(14)) and s["stages"]["before_weekend"]["top1"] == pytest.approx(1 / 14)
    monkeypatch.setattr(nextrace, "results_known", lambda: pd.DataFrame(dict(year=[2027], round=[1], over=[pd.Timestamp(at(-91))])))  # the race was run before the lock was made
    assert nextrace.score(2027, 1)["stages"] == {}


def test_next_race_comes_from_calendar_and_weekends(desk, tmp_path):
    assert nextrace.next_race(at(0)) is None
    races = [dict(round=1, name="Invented A", circuit_id="melbourne", race_utc=nextrace.stamp(RACE), date="2027-03-14", sprint=False, sessions=[]), dict(round=2, name="Invented B", circuit_id="invented-circuit", race_utc=None, date="2027-03-21", sprint=True, sessions=["fp1"])]
    (tmp_path / "season_2027.json").write_text(json.dumps(dict(season=2027, sources=[], races=races, entries=[])))
    assert nextrace.next_race(at(-1))["round"] == 1 and nextrace.next_race(at(0))["round"] == 2
    assert nextrace.next_race(datetime(2027, 3, 21, 20, tzinfo=timezone.utc))["round"] == 2 and nextrace.next_race(datetime(2027, 3, 22, tzinfo=timezone.utc)) is None
    desk(invented())
    assert [r["has_state"] for r in nextrace.calendar()] == [True, False]
    (nextrace.folder(2027, 1) / "state.json").write_text("{broken")
    assert [r["has_state"] for r in nextrace.calendar()] == [False, False]
    with pytest.raises(InputError):
        nextrace.state_of(2027, 1)
    with pytest.raises(LookupError):
        nextrace.state_of(2027, 9)


# ---------------------------------------------------------------- with the history
@built
def test_every_stage_adds_up_and_the_grid_gets_sure():
    states = dict(before_weekend=invented(), after_practice=run_until("fp3"), after_qualifying=run_until("qualifying"), on_the_grid=on_grid())
    width = []
    for stage, s in states.items():
        f = nextrace.forecast(s, nextrace.moment(s["read_utc"]))
        assert f["stage"] == stage and f["kind"] == "predicted" and len(f["drivers"]) == 14
        adds_up(f)
        assert all(d["without_news"] == {k: d[k] for k in ("win", "podium", "points")} for d in f["drivers"])
        width.append(np.mean([d["grid"]["high"] - d["grid"]["low"] for d in f["drivers"]]))
        assert all(d["grid"]["known"] == (stage == "on_the_grid") for d in f["drivers"])
    assert min(width[:2]) > width[2] > width[3] == 0  # over many races practice also narrows it, see the stored report


@built
def test_study_and_app_give_the_same_chances():
    """A race of a development season, put into the form of a weekend file."""
    data = nextrace.known()[0]
    d = data[(data.year == 2010) & (data["round"] == 5)]
    s = invented(season=2010, round=5, circuit_id=d.circuit_id.iloc[0], race_utc="2010-05-09T12:00:00Z", read_utc="2010-05-06T00:00:00Z", sessions=[], entries=[dict(driver_id=a, constructor_id=b) for a, b in zip(d.driver_id, d.constructor_id)])
    a = by(nextrace.forecast(s, datetime(2010, 5, 7, tzinfo=timezone.utc)))
    p = nextrace.Stage(False, False, 0, **nextrace.CHOICE["before_weekend"]).fit(nextrace.window(data, 2010)).predict(d, nextrace.Noise(d.driver_id))
    assert [a[i]["win"] for i in d.driver_id] == pytest.approx(p["win"], abs=1e-5) and [a[i]["points"] for i in d.driver_id] == pytest.approx(p["points"], abs=1e-5)


@built
def test_nothing_later_changes_an_earlier_forecast(monkeypatch):
    now = at(-49)  # after the first practice
    s = run_until("fp1")
    before = nextrace.forecast(s, now, **FEW)
    late = on_grid()
    late["results"]["race"] = [dict(driver_id="esteban-ocon", position=1)]
    late["facts"] = [fact("grid_penalty", "lando-norris", 1, places=10, published_utc=nextrace.stamp(at(-48))), fact("not_racing", "max-verstappen", 2, published_utc=nextrace.stamp(at(-20)))]
    after = nextrace.forecast(late, now, **FEW)
    assert after["drivers"] == before["drivers"] and after["stage"] == "after_practice" and not after["used"] and len(after["ignored"]) == 2
    # Asked after the race, the forecast still ends at the start.
    late["facts"].append(fact("pit_lane_start", "lando-norris", 3, published_utc=nextrace.stamp(at(1))))
    assert nextrace.forecast(late, at(30), **FEW)["drivers"] == nextrace.forecast(late, at(0), **FEW)["drivers"]


@built
def test_later_races_cannot_change_an_earlier_forecast(monkeypatch):
    now = datetime(2024, 5, 3, tzinfo=timezone.utc)
    s = invented(season=2024, round=6, circuit_id="miami", race_utc="2024-05-05T20:00:00Z", read_utc="2024-05-02T00:00:00Z", sessions=[])
    before = nextrace.forecast(s, now, **FEW)
    real, cut = history.table, int(history.table("races").query("year == 2024 and round == 6").id.iloc[0])

    def other(name):
        t = real(name).copy()
        key = "race_id" if "race_id" in t else "id" if name == "races" else None
        if name in ("results", "qualifying", "fp1", "fp2", "fp3", "round_standings"):
            late = t[key] >= cut
            t.loc[late, "position_display_order"] = t.loc[late, "position_display_order"].to_numpy()[::-1]
            if "points" in t:
                t.loc[late, "points"] = 99.
        return t
    clear = lambda: [f.cache_clear() for f in (nextrace._known, nextrace.fitted, nextrace.results_known)]
    monkeypatch.setattr(nextrace, "table", other)
    clear()
    try:
        assert nextrace.forecast(s, now, **FEW) == before
        assert nextrace.past_races(2024, 6, now).id.max() == cut - 1
    finally:
        monkeypatch.undo()
        clear()


@built
def test_sessions_after_qualifying_are_not_practice():
    """The history has no sprint dates before 2024. The first reporting run missed that and used the second practice of six weekends."""
    r = nextrace.entered()
    of = lambda y, k: r[(r.year == y) & (r["round"] == k)].iloc[0]
    assert of(2021, 10).sessions_timed == 1 and of(2021, 10).sprint_made_grid and of(2022, 4).sessions_timed == 1 and of(2023, 4).sessions_timed == 1 and not of(2023, 4).sprint_made_grid
    assert of(2024, 5).sessions_timed == 3 and of(2024, 1).sessions_timed == 3


@built
def test_practice_inputs_of_the_study_do_not_know_qualifying(monkeypatch):
    real = history.table
    keep = nextrace.entered()

    def other(name):
        t = real(name).copy()
        if name == "qualifying":
            t["position_display_order"] = t.position_display_order.to_numpy()[::-1]
            for c in ("time_millis", "q1_millis", "q2_millis", "q3_millis"):
                t[c] = t[c].to_numpy()[::-1]
        return t
    monkeypatch.setattr(nextrace, "table", other)
    columns = ["race_id", "driver_id", "fp_1", "fp_2", "fp_3", "sessions_timed", "practice_order", "championship", "last_race"]
    pd.testing.assert_frame_equal(nextrace.entered()[columns], keep[columns])


@built
def test_news_moves_the_forecast_and_the_forecast_without_news_stays():
    s = run_until("qualifying")
    now = at(-20)
    plain = by(nextrace.forecast(s, now, **FEW))
    s["facts"] = [fact("grid_penalty", "lando-norris", 1, places=10), fact("pit_lane_start", "oscar-piastri", 2)]
    f = nextrace.forecast(s, now, **FEW)
    a = by(f)
    adds_up(f)
    assert {i: d["without_news"] for i, d in a.items()} == {i: {k: d[k] for k in ("win", "podium", "points")} for i, d in plain.items()}
    assert a["lando-norris"]["win"] < plain["lando-norris"]["win"] and a["lando-norris"]["grid"]["middle"] >= 9
    assert a["oscar-piastri"]["grid"] == dict(middle=14, low=14, high=14, known=False)
    assert a["george-russell"]["win"] > plain["george-russell"]["win"]
    s = on_grid()
    s["facts"] = [fact("grid_penalty", "lando-norris", 1, places=10), fact("pit_lane_start", "oscar-piastri", 2)]
    a = by(nextrace.forecast(s, at(-3), **FEW))
    assert a["lando-norris"]["grid"]["middle"] == 1 and a["oscar-piastri"]["grid"]["middle"] == 14 and a["george-russell"]["grid"]["middle"] == 2


@built
def test_a_substitute_takes_the_seat():
    s = invented(facts=[fact("not_racing", "lando-norris", 1), fact("substitution", "invented-reserve", 2, constructor_id="mclaren")])
    s["facts"] = [f | dict(published_utc=nextrace.stamp(at(-110))) for f in s["facts"]]
    f = nextrace.forecast(s, at(-99), **FEW)
    a = by(f)
    adds_up(f)
    assert "lando-norris" not in a and a["invented-reserve"]["name"] == "Invented Reserve" and a["invented-reserve"]["without_news"]["win"] == 0 and a["invented-reserve"]["team"] == "McLaren"
    assert any("Invented Reserve has no race" in m for m in f["missing"])


@built
def test_a_stand_in_who_is_already_in_the_entry_list():
    """This is how the weekend file says it: the list holds the stand-in and the fact names the driver he replaces."""
    plain = nextrace.forecast(invented(), at(-99), **FEW)
    s = invented(facts=[fact("substitution", "yuki-tsunoda", 1, constructor_id="mclaren", replaces="lando-norris", published_utc=nextrace.stamp(at(-110)))])
    old = nextrace.forecast(s, at(-99), **FEW)  # a list from before the news
    s["entries"][0] = dict(driver_id="yuki-tsunoda", constructor_id="mclaren")
    f = nextrace.forecast(s, at(-99), **FEW)
    adds_up(f)
    assert f["used"] == [dict(fact_id="f1", driver_id="yuki-tsunoda", effect="drives instead of lando-norris")] == old["used"]
    assert by(f)["yuki-tsunoda"]["win"] == by(old)["yuki-tsunoda"]["win"] and by(f)["yuki-tsunoda"]["without_news"]["win"] == 0
    assert by(f)["george-russell"]["without_news"]["win"] == by(plain)["george-russell"]["win"] < by(f)["george-russell"]["win"]


@built
def test_new_driver_new_team_new_circuit_and_a_change_of_team():
    s = run_until("qualifying", invented(circuit_id="invented-circuit"))
    s["entries"] += [dict(driver_id="invented-rookie", constructor_id="invented-team", name="Test Rookie", code="TST"), dict(driver_id="sergio-perez", constructor_id="invented-team")]
    swapped = copy.deepcopy(s)
    swapped["entries"][0]["constructor_id"], swapped["entries"][8]["constructor_id"] = "williams", "mclaren"
    for x in (invented(circuit_id="invented-circuit", entries=s["entries"]), s):
        f = nextrace.forecast(x, nextrace.moment(x["read_utc"]), **FEW)
        adds_up(f)
        assert by(f)["invented-rookie"]["name"] == "Test Rookie" and by(f)["invented-rookie"]["team"] == "Invented Team"
        text = " ".join(f["missing"])
        assert "no race at this circuit" in text and "Test Rookie has no race" in text and "Invented Team has no race" in text
    a, b = (by(nextrace.forecast(invented(entries=x["entries"]), at(-99), **FEW)) for x in (s, swapped))
    assert a["lando-norris"]["win"] > b["lando-norris"]["win"] and a["alexander-albon"]["win"] < b["alexander-albon"]["win"]


@built
def test_missing_and_cancelled_sessions():
    s = run_until("fp2")
    s["sessions"][0]["state"], s["sessions"][2]["state"] = "cancelled", "unknown"
    del s["results"]["fp1"]
    s["results"]["fp2"] = s["results"]["fp2"][:9]  # five cars without a lap
    f = nextrace.forecast(s, at(-40), **FEW)
    adds_up(f)
    assert f["stage"] == "after_practice" and "Session fp1: cancelled." in f["missing"]
    s["results"] = {}
    f = nextrace.forecast(s, at(-40), **FEW)
    assert f["stage"] == "before_weekend" and any("without a result" in m for m in f["missing"])
    s = on_grid() | dict(results={})
    f = nextrace.forecast(s, at(-3), **FEW)
    adds_up(f)
    assert f["stage"] == "on_the_grid" and any("not the times of qualifying" in m for m in f["missing"])
    s = run_until("qualifying")
    for r in s["results"]["qualifying"][10:]:
        r.update(position=None, q1_ms=None)
    adds_up(nextrace.forecast(s, at(-20), **FEW))


@built
def test_sprint_weekend_with_one_practice():
    when = dict(fp1=-51, sprint_qualifying=-47, sprint=-28, qualifying=-24, race=0)
    s = invented(sprint=True, sessions=[dict(name=n, start_utc=nextrace.stamp(at(h)), state="waiting") for n, h in when.items()])
    one = nextrace.forecast(run_until("fp1", copy.deepcopy(s)), at(-49), **FEW)
    two = nextrace.forecast(run_until("sprint_qualifying", copy.deepcopy(s)), at(-40), **FEW)
    for f in (one, two):
        adds_up(f)
        assert f["stage"] == "after_practice"
    assert one["version"] != two["version"]  # one practice has its own weights


@built
def test_earlier_races_of_the_season_that_are_not_in_the_history_are_named():
    f = nextrace.forecast(invented(round=4), at(-99), **FEW)
    assert any("no result of 3 earlier races" in m for m in f["missing"])
    assert any("entry list is not known" in m for m in nextrace.forecast(invented(entries=[]), at(-99), **FEW)["missing"])


@pytest.mark.parametrize("bad", [None, [], {}, dict(season="2027", round=1, circuit_id="x"), dict(season=2027, round=1, circuit_id=5), invented(entries=[{}] * 61)])
def test_a_damaged_file_is_refused_in_words(bad):
    with pytest.raises(InputError):
        nextrace.checked(bad)


@built
def test_odd_values_do_not_stop_the_forecast():
    s = run_until("qualifying")
    s["results"]["fp1"][0] = dict(driver_id=None, best_ms="fast")
    s["results"]["fp2"][1]["best_ms"] = -5
    s["results"]["qualifying"].append(dict(driver_id="nobody", position="x"))
    s["entries"] += [s["entries"][0], dict(driver_id=7), "text"]
    s["facts"] = [dict(id="x"), dict(kind="grid_penalty", usable=True, driver_id="lando-norris", places="many", published_utc="yesterday"), 5]
    f = nextrace.forecast(s, at(-20), **FEW)
    adds_up(f)
    assert len(f["drivers"]) == 14


@built
def test_api_with_and_without_a_weekend(desk, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from pitwall import api
    monkeypatch.setattr(routes_next, "clock", lambda: at(-20))
    get = TestClient(api.app).get
    r = get("/api/v1/next")
    assert r.status_code == 200 and r.json()["race"] is None and r.json()["note"]
    race = dict(round=1, name="Invented A", circuit_id="melbourne", race_utc=nextrace.stamp(RACE), date="2027-03-14", sprint=False, sessions=[dict(name="race", start_utc=nextrace.stamp(RACE))])
    entries = [dict(driver_id=d, constructor_id=t) for d, t in CARS]
    (tmp_path / "season_2027.json").write_text(json.dumps(dict(season=2027, read_utc="2026-12-31T14:00:00Z", sources=[dict(name="invented", url=""), dict(name="invented", url="", read_utc=None, state="failed", note="test")], races=[race], entries=entries)))
    r = get("/api/v1/next").json()
    assert set(r) == {"race", "forecast", "facts", "weather", "sources", "locks", "circuit_history", "calendar", "note"}
    assert [(x["read_utc"], x["state"]) for x in r["sources"][:2]] == [("2026-12-31T14:00:00Z", "ok"), (None, "failed")]  # the time of the season file, unless the source says something itself
    assert r["forecast"]["stage"] == "before_weekend" and r["race"]["round"] == 1 and "No data of this weekend" in r["note"] and len(r["circuit_history"]) == 10 and not r["calendar"][0]["has_state"]
    assert set(r["race"]) == {"season", "round", "name", "circuit_id", "circuit", "race_utc", "sprint", "sessions"}
    assert set(r["forecast"]) == {"season", "round", "name", "stage", "made_utc", "known_until_utc", "model", "version", "kind", "drivers", "used", "ignored", "missing", "from_lock", "sha256"}
    assert set(r["forecast"]["drivers"][0]) == {"driver_id", "name", "code", "constructor_id", "team", "win", "podium", "points", "retire", "grid", "without_news"}
    desk(run_until("qualifying"))
    nextrace.lock(2027, 1, at(-20))
    r = get("/api/v1/next/2027/1").json()
    assert r["forecast"]["stage"] == "after_qualifying" and r["note"] is None and [set(x) for x in r["locks"]] == [{"seq", "stage", "made_utc", "sha256", "forecast"}]
    assert r["forecast"]["from_lock"] is False and r["forecast"]["sha256"] is None
    monkeypatch.setattr(routes_next, "clock", lambda: at(9))
    assert "has started" in get("/api/v1/next/2027/1").json()["note"]
    assert get("/api/v1/next").json()["race"] is None
    assert get("/api/v1/next/2027/2").status_code == 404 and get("/api/v1/next/1/1").status_code == 422 and get("/api/v1/next/2027/99").status_code == 422
    (nextrace.folder(2027, 1) / "state.json").write_text("[]")
    assert get("/api/v1/next/2027/1").status_code == 422
    assert set(get("/api/v1/next/report").json()) == {"study", "locks", "note", "period", "stages", "later"}


def fetch(monkeypatch, hours):
    from fastapi.testclient import TestClient

    from pitwall import api
    monkeypatch.setattr(routes_next, "clock", lambda: at(hours))
    r = TestClient(api.app).get("/api/v1/next/2027/1")
    assert r.status_code == 200
    return r.json()


@built
def test_after_the_start_the_last_lock_is_shown_and_nothing_is_forgotten(desk, monkeypatch):
    s = on_grid()
    desk(run_until("qualifying"))
    nextrace.lock(2027, 1, at(-20))
    desk(s)
    row = nextrace.lock(2027, 1, at(-2))
    # The weekend is read again after the race. Other sessions, penalties and the grid now carry that time.
    late = copy.deepcopy(s) | dict(read_utc=nextrace.stamp(at(4)), facts=[fact("not_racing", "lando-norris", 1, published_utc=nextrace.stamp(at(3)))])
    desk(late)
    r = fetch(monkeypatch, 5)
    assert r["forecast"] == json.loads(json.dumps(row["forecast"])) | dict(from_lock=True, sha256=row["sha256"])
    assert r["forecast"]["made_utc"] == nextrace.stamp(at(-2)) and r["forecast"]["stage"] == "on_the_grid" and "locked before the start" in r["note"]
    assert fetch(monkeypatch, -1)["forecast"]["from_lock"] is False
    # Without a lock, and with a damaged chain, it is calculated and says so. The grid stays.
    file = nextrace.folder(2027, 1) / "locks.jsonl"
    file.write_text(file.read_text().replace('"seq": 1', '"seq": 7', 1))
    broken = fetch(monkeypatch, 5)
    file.unlink()
    r = fetch(monkeypatch, 5)
    assert "damaged" in broken["note"]
    for x in (broken, r):
        assert x["forecast"]["from_lock"] is False and x["forecast"]["sha256"] is None and x["forecast"]["made_utc"] == nextrace.stamp(at(5)) and x["forecast"]["known_until_utc"] == nextrace.stamp(at(0))
        assert "proves nothing" in x["note"] and x["forecast"]["stage"] == "on_the_grid" and any("read after the start" in m for m in x["forecast"]["missing"])
        assert by(x["forecast"]) == by(row["forecast"])


@built
def test_a_penalty_that_only_the_grid_made_superfluous_still_counts_before_the_grid():
    contained = fact("grid_penalty", "lando-norris", 1, places=5, usable=False, why_not="the official grid already contains it")
    late = on_grid() | dict(facts=[contained], read_utc=nextrace.stamp(at(-3)))
    f = nextrace.forecast(late, at(-20), **FEW)  # before the grid was read
    assert f["stage"] == "after_qualifying" and [u["fact_id"] for u in f["used"]] == ["f1"]
    f = nextrace.forecast(late | dict(read_utc=nextrace.stamp(at(4))), at(5), **FEW)
    assert f["stage"] == "on_the_grid" and not f["used"] and by(f)["lando-norris"]["grid"]["middle"] == 1


def test_no_lock_against_another_start_time(desk, simple, tmp_path):
    def file(start):
        (tmp_path / "season_2027.json").write_text(json.dumps(dict(season=2027, races=[dict(round=1, name="Invented A", circuit_id="melbourne", race_utc=nextrace.stamp(start), date="2027-03-14")], entries=[])))
    desk(invented())
    file(at(-30))
    with pytest.raises(InputError, match="calendar says"):
        nextrace.lock(2027, 1, at(-90))
    file(at(-3))
    with pytest.raises(InputError, match="has started"):  # the weekend file still says three hours
        nextrace.lock(2027, 1, at(-2))
    assert nextrace.lock(2027, 1, at(-4))["seq"] == 1
    assert nextrace.last_lock(invented())["seq"] == 1
    file(at(-5))
    assert nextrace.last_lock(invented()) is None  # made after the official start


def test_cars_without_a_qualifying_place_are_not_in_finishing_order():
    race, place = pd.Series([1, 1, 1, 1]), pd.Series([999., 1., 999., 2.])
    assert nextrace.ranked(place, race, pd.Series(["zoe", "b", "adam", "a"])).tolist() == [4, 1, 3, 2]
    assert nextrace.place_of(pd.Series(["zoe", "b", "adam"]), [dict(driver_id="b", position=1)]).tolist() == [3, 1, 2]


@built
def test_results_of_a_wrong_shape_do_not_stop_the_forecast():
    s = run_until("qualifying")
    good = nextrace.forecast(s | dict(results={}), at(-20), **FEW)["drivers"]
    for bad in ([], "text", 5, None, dict(fp1="text", qualifying=[7, dict(driver_id=["a"], position=1)]), dict(qualifying=dict(position=1))):
        assert nextrace.forecast(s | dict(results=bad), at(-20), **FEW)["drivers"] == good
    f = nextrace.forecast(s | dict(sessions=[dict(name=["race"]), 5, dict(name="race", start_utc=7)], grid=[dict(driver_id={}, position=1), 3]), at(-20), **FEW)
    adds_up(f)


def test_the_warning_about_early_rounds_is_read_from_the_report(tmp_path, monkeypatch):
    if not nextrace.REPORT.exists():
        pytest.skip("study not run")
    r = json.loads(nextrace.REPORT.read_text())
    late = {s: r["stages"][s]["2023-2026"]["subsets"]["rounds 1 to 3"]["Model"]["vs_baseline"]["nll"] for s in nextrace.STAGES}
    for stage in nextrace.STAGES:
        text = " ".join(nextrace.doubts(stage, 1))
        assert "worse than the simple table" in text
        for s, v in late.items():
            assert (f"{s.replace('_', ' ').replace('before weekend', 'before the weekend')} by {v['mean']:.3f} ({v['low']:+.3f} to {v['high']:+.3f})" in text) == (v["mean"] > 0)
        assert not any("worse" in m for m in nextrace.doubts(stage, 4))
    for v in late.values():
        v["mean"] = -.1
    (tmp_path / "r.json").write_text(json.dumps(r))
    monkeypatch.setattr(nextrace, "REPORT", tmp_path / "r.json")
    assert not any("worse" in m for m in nextrace.doubts("on_the_grid", 1))


def test_the_stored_report_follows_the_plan():
    if not nextrace.REPORT.exists():
        pytest.skip("study not run")
    r = json.loads(nextrace.REPORT.read_text())
    assert r["choice"] == nextrace.CHOICE and "used test seasons" in r["note"]
    page = routes_next.report()
    assert [s for s, v in page["stages"].items() if "grid_inside" not in v["scores"]] == ["on_the_grid"]
    assert {k: v["vs_baseline"]["name"] for k, v in page["stages"].items()} == nextrace.BASE and all(v["races"] == 182 for v in page["stages"].values())
    for s in nextrace.STAGES:
        assert r["development"][s]["baseline"] == nextrace.BASE[s]
        assert "first_scored" in r and "before_amendment" in r and r["amendment"]["used"] and r["amendment"]["development"]["chosen"] == nextrace.CHOICE[s]["retire"]
        for period in nextrace.PERIODS:  # the version before the amendment, scored again beside the new one
            assert r["stages"][s][period]["models"]["first"]["nll"] == pytest.approx(r["before_amendment"]["stages"][s][period]["model"]["nll"], abs=1e-4)  # ties are broken in another way since
            assert r["stages"][s][period]["models"]["Model"]["nll"] == pytest.approx(r["before_tie_repair"]["stages"][s][period]["Model"]["nll"], abs=1e-4)
        assert r["stages"][s]["better_than_baseline"] == (r["stages"][s]["2014-2022"]["models"]["Model"]["vs_baseline"]["nll"]["high"] < 0)
    for period in ("2014-2022", "2023-2026"):
        width = [r["stages"][s][period]["models"]["Model"]["grid_width"] for s in nextrace.STAGES]
        assert width == sorted(width, reverse=True)
    assert (nextrace.RETIRE == "Logistic") == r["retirement"]["better_than_baseline"]
