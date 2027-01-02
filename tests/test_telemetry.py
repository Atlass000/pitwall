"""Collector, raw archive, partitions, coverage and telemetry routes. The provider is a SYNTHETIC one on this computer: nothing here is a real download."""
import gzip
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from fake_provider import Provider, World
from fastapi.testclient import TestClient

from pitwall import api, collector, etl, routes_data
from pitwall.config import STORE
from pitwall.telemetry import checks, coverage, partition, plan, schema
from pitwall.telemetry import client as net
from pitwall.telemetry import raw as archive

ROOT = Path(__file__).resolve().parent.parent
TODAY = pd.Timestamp("2026-12-31", tz="UTC").timestamp()  # the day on which the archive of `farm` is collected
real = pytest.mark.skipif(not (STORE / "pitwall.duckdb").exists() or (STORE / "SYNTHETIC.txt").exists(), reason="needs the private race data")


class Clock:
    """Time that passes only when somebody waits."""

    def __init__(self, now=1.8e9):
        self.now, self.naps = now, []

    def __call__(self):
        return self.now

    def sleep(self, s):
        self.naps.append(s)
        self.now += s


def place(monkeypatch, folder, provider=None):
    """Point the collector at an empty folder and at the synthetic provider."""
    monkeypatch.setattr(collector, "RAW", folder / "raw")
    monkeypatch.setattr(collector, "STORE", folder / "store")
    monkeypatch.setattr(net, "FIRST", .01)
    if provider:
        monkeypatch.setenv("PITWALL_TEST_SERVER", provider.url)
    return folder / "raw", folder / "store"


def contents(raw):
    """What an archive holds, without the port of the test server and the time of the download."""
    return {(i.source, i.path, tuple(sorted(i.query.items())), i.record["sha256"]) for i in archive.items(raw)}


# ---------------------------------------------------------------- the raw archive
def test_answers_are_kept_as_sent_with_their_history(tmp_path):
    url = archive.link("open", "car_data", {"session_key": 5, "driver_number": 1, "date>": "2025-03-02T13:00:00Z", "date<": "2025-03-02T13:05:00Z"})
    first, second = b'[{"speed": 100}]', b'[{"speed": 101}]'
    archive.save(tmp_path, "open", url, first)
    archive.save(tmp_path, "open", url, second, records=1)
    item, = archive.items(tmp_path)
    assert item.body() == second and archive.problem(item) is None and item.record["bytes"] == len(second)
    assert (item.session, item.driver, item.endpoint) == (5, 1, "car_data") and [archive.stamp(t) for t in item.window] == ["2025-03-02T13:00:00Z", "2025-03-02T13:05:00Z"]
    history = [json.loads(x) for x in (item.folder / "history.jsonl").read_text().splitlines()]
    assert len(history) == 2 and gzip.decompress((item.folder / (history[0]["sha256"] + ".json.gz")).read_bytes()) == first
    assert not list(tmp_path.rglob("*.part"))


def test_the_old_collector_reads_what_the_new_one_stored(tmp_path, monkeypatch):
    import collect
    archive.save(tmp_path, "open", archive.link("open", "pit", dict(session_key=5)), b'[{"a": 1}]')
    monkeypatch.setattr(collect, "BASE", tmp_path)
    assert collect.fetch("open", "pit", dict(session_key=5)) == [{"a": 1}]


def test_an_interrupted_save_does_not_count(tmp_path, monkeypatch):
    """The power goes just before the last step: the archive must look as if the answer never came."""
    real_write = archive.write

    def cut(path, data):
        if path.name == "latest.json":
            raise KeyboardInterrupt
        real_write(path, data)
    url = archive.link("open", "pit", dict(session_key=5))
    monkeypatch.setattr(archive, "write", cut)
    with pytest.raises(KeyboardInterrupt):
        archive.save(tmp_path, "open", url, b"[]")
    assert not list(archive.items(tmp_path))
    monkeypatch.setattr(archive, "write", real_write)
    archive.save(tmp_path, "open", url, b"[]")
    assert len(list(archive.items(tmp_path))) == 1


@pytest.mark.parametrize("damage", ["flip", "short", "gone", "size", "history", "renamed"])
def test_every_kind_of_damage_is_noticed(tmp_path, damage):
    archive.save(tmp_path, "open", archive.link("open", "location", dict(session_key=5, driver_number=1)), b'[{"x": 1}]' * 1)
    item, = archive.items(tmp_path)
    file, = item.folder.glob("*.json.gz")
    if damage == "flip":
        file.write_bytes(gzip.compress(b'[{"x": 2}]'))
    elif damage == "short":
        file.write_bytes(file.read_bytes()[:-9])
    elif damage == "gone":
        file.unlink()
    elif damage == "size":
        (item.folder / "latest.json").write_text(json.dumps(item.record | dict(bytes=3)))
    elif damage == "history":
        (item.folder / "history.jsonl").unlink()
    elif damage == "renamed":
        item.folder.rename(item.folder.with_name("0" * 64))
    item, = archive.items(tmp_path)
    assert archive.problem(item)


def test_only_a_server_on_this_computer_can_replace_the_provider(monkeypatch):
    monkeypatch.setenv("PITWALL_TEST_SERVER", "http://example.com")
    with pytest.raises(ValueError, match="on this computer"):
        archive.link("open", "pit")
    with pytest.raises(ValueError, match="https"):
        net.ask("http://example.com/v1/pit")


# ---------------------------------------------------------------- limits and retries
def in_window(times, seconds):
    t = np.array(times)
    return max(int(np.searchsorted(t, x + seconds, "left") - i) for i, x in enumerate(t))


@pytest.mark.parametrize("source", ["open", "jol"])
def test_the_limits_of_the_provider_are_never_reached(source, tmp_path):
    """500 requests on a clock that only moves when the collector waits, with a restart in between."""
    clock, times = Clock(), []
    for _ in range(2):
        pace = net.Pace(net.LIMITS[source], tmp_path / "pace.json", clock, clock.sleep)
        for _ in range(250):
            pace.wait()
            times.append(clock.now)
    for n, seconds in net.LIMITS[source].rules:
        assert in_window(times, seconds) <= n, (n, seconds)
    if source == "open":
        assert in_window(times, 60) >= 26  # and it is not needlessly slow either


def test_a_provider_without_a_test_server_always_has_a_limit():
    c = net.Client()
    assert c.pace("open", "https://api.openf1.org/v1/pit").rules and c.pace("jol", "https://api.jolpi.ca/ergast/f1/2025/results/").rules
    assert not net.Client().pace("open", "http://127.0.0.1:1/v1/pit").rules


def test_pauses_grow_and_respect_the_provider():
    c = net.Client(seed=1)
    pauses = [[c.pause(k) for _ in range(200)] for k in range(6)]
    for k, p in enumerate(pauses):
        top = min(net.LONGEST, net.FIRST * 2 ** k)
        assert top / 2 <= min(p) and max(p) <= top and len(set(p)) > 100  # never in step with other users
    assert c.pause(0, 45.) == 45. and net.patience({"Retry-After": "7"}) == 7. and net.patience({}) is None and net.patience({"Retry-After": "soon"}) is None
    assert net.patience({"Retry-After": "Wed, 24 Dec 2025 12:00:30 GMT"}, lambda: pd.Timestamp("2025-12-24T12:00:00Z").timestamp()) == pytest.approx(30)


@pytest.mark.parametrize(("fault", "kind"), [((404,), "absent"), ((410,), "absent"), ((401,), "refused"), ((403,), "refused"), ((422,), "too big"), ((400,), "unexpected"), (("html",), "unexpected"), (("wrong", {"a": 1}), "unexpected")])
def test_answers_are_sorted_into_the_right_drawer(fault, kind):
    with Provider() as p:
        p.faults.append(("/pit", *fault))
        clock = Clock()
        c = net.Client(clock=clock, sleep=clock.sleep, say=lambda _: None)
        with pytest.raises(net.Trouble) as e:
            c.get("open", p.url + "/v1/pit?session_key=9001", lambda d: schema.wrong("pit", dict(session_key="9001"), d))
        assert e.value.kind == kind and len(p.log) == 1, "asked once, not again"


def test_a_redirect_to_another_site_is_not_an_answer():
    with Provider() as p:  # the same server under another name stands for a login page elsewhere
        p.faults.append(("/pit", 302, {"Location": p.url.replace("127.0.0.1", "localhost") + "/v1/weather?session_key=9001"}))
        with pytest.raises(net.Trouble) as e:
            net.Client(say=lambda _: None).get("open", p.url + "/v1/pit?session_key=9001", lambda d: None)
        assert e.value.kind == "refused" and "another site" in e.value.detail


@pytest.mark.parametrize("fault", [(500,), (503,), (429, {"Retry-After": "9"}), ("cut",), ("half",)])
def test_passing_troubles_are_waited_out(fault):
    with Provider() as p:
        p.faults.extend([("/pit", *fault)] * 2)
        clock = Clock()
        c = net.Client(clock=clock, sleep=clock.sleep, say=lambda _: None)
        body, data, facts = c.get("open", p.url + "/v1/pit?session_key=9001", lambda d: None)
        assert json.loads(body) == data == p.world.pit(9001) and facts["attempts"] == 3 and len(clock.naps) == 2
        if fault[0] == 429:
            assert min(clock.naps) >= 9


def test_it_gives_up_in_the_end():
    with Provider() as p:
        p.faults.extend([("/pit", 500)] * 99)
        clock = Clock()
        with pytest.raises(net.Trouble) as e:
            net.Client(clock=clock, sleep=clock.sleep, say=lambda _: None).get("open", p.url + "/v1/pit?session_key=9001", lambda d: None)
        assert e.value.kind == "failed" and e.value.http == 500 and len(p.log) == net.TRIES
    with pytest.raises(net.Trouble, match="no connection"):  # nobody listens any more
        net.Client(clock=clock, sleep=clock.sleep, say=lambda _: None).get("open", p.url + "/v1/pit?session_key=9001", lambda d: None)


def test_a_blocked_network_is_named_and_not_retried(monkeypatch):
    def tunnel(url, timeout=0):
        raise net.URLError(OSError("Tunnel connection failed: 403 Forbidden"))
    monkeypatch.setattr(net, "ask", tunnel)
    clock = Clock()
    with pytest.raises(net.Trouble) as e:
        net.Client(clock=clock, sleep=clock.sleep).get("open", "https://api.openf1.org/v1/pit", lambda d: None)
    assert e.value.kind == "refused" and "403" in e.value.detail


def test_compressed_answers_are_unpacked_before_they_are_hashed():
    with Provider() as p:
        p.packed = True
        body, data, _ = net.Client().get("open", p.url + "/v1/pit?session_key=9001", lambda d: None)
        assert json.loads(body) == data == p.world.pit(9001)


def test_answers_that_break_the_form_are_refused():
    w = World()
    q = {"session_key": "9001", "driver_number": "1", "date>": archive.stamp(w.lights(1)), "date<": archive.stamp(w.lights(1) + 60)}
    good = w.samples("car_data", 9001, 1, w.lights(1), w.lights(1) + 60)
    assert schema.wrong("car_data", q, good) is None
    for bad, why in (([good[0] | dict(speed="fast")], "unexpected value"), ([good[0] | dict(driver_number=2)], "asked for"), ([good[0] | dict(date="2025-03-02T20:00:00+00:00")], "outside the window"),
                     ([{k: v for k, v in good[0].items() if k != "date"}], "date is missing"), ([good[0] | dict(speed=True)], "unexpected value"), ({}, "not a list"), ([1], "not an object")):
        assert why in schema.wrong("car_data", q, bad)
    assert schema.wrong("car_data", q, [{k: v for k, v in good[0].items() if k != "drs"}]) is None  # a field may vanish, as DRS did with the 2026 rules
    assert schema.changed("car_data", [{k: v for k, v in good[0].items() if k != "drs"} | dict(boost=1)]) == dict(new=["boost"], gone=["drs"])


# ---------------------------------------------------------------- planning
def test_interval_arithmetic():
    assert plan.subtract((0, 100), []) == [(0, 100)]
    assert plan.subtract((0, 100), [(20, 30), (25, 50), (90, 200)]) == [(0, 20), (50, 90)]
    assert plan.subtract((0, 100), [(0, 60), (60, 100)]) == [] and plan.subtract((0, 100), [(-5, .5), (99.5, 100)]) == [(.5, 99.5)]
    assert plan.cut(0, 4000, 30) == [(0, 1800), (1800, 3600), (3600, 4000)] and plan.cut(0, 60, 30) == [(0, 60)]


def synthetic_tables(w):
    laps = pd.DataFrame([r for rd in range(1, w.races + 1) for r in w.laps(9000 + rd)])
    laps["date_start"], laps["source"] = pd.to_datetime(laps.date_start, utc=True, format="ISO8601"), "openf1"
    pages = [dict(RaceTable=dict(Races=[dict(race, Results=rows) for race, rows in w.result_races()]))]
    sessions = pd.DataFrame(w.sessions(2025))
    races = pd.DataFrame([dict(season=2025, round=rd, race=f"SYNTHETIC Grand Prix {rd}", session_key=9000 + rd) for rd in range(1, w.races + 1)])
    return dict(sessions=sessions, races=races, results=etl.classification(pages), laps=laps)


def test_lights_out_does_not_trust_the_stamp_of_the_first_lap():
    """In Monaco 2024 the feed stamped lap 1 with the restart, 40 minutes after the start."""
    w = World()
    t = synthetic_tables(w)
    assert plan.spans(t["laps"], t["results"], t["races"])[2025, 1]["lights"] == pytest.approx(w.lights(1), abs=.01)
    late = t["laps"].copy()
    late.loc[late.lap_number == 1, "date_start"] += pd.Timedelta(minutes=40)
    assert plan.spans(late, t["results"], t["races"])[2025, 1]["lights"] == pytest.approx(w.lights(1), abs=.01)


def test_the_plan_asks_only_for_what_is_missing(tmp_path):
    w = World()
    t, day = synthetic_tables(w), pd.Timestamp("2025-06-01", tz="UTC").timestamp()
    ask = lambda **k: [j for j in plan.jobs(tmp_path, t, now=day, **k) if j.group != plan.CALENDAR]
    assert Counter(j.path for j in ask() if j.source == "open") == {e: 2 for e in ("laps", *plan.SMALL, *plan.ALSO)}
    assert [j.path for j in ask() if j.source == "open"][2:10] == [*plan.SMALL] * 2, "the four most wanted tables come right after the lap times"
    assert [j.path for j in ask() if j.source == "jol"] == ["2025/1/laps/"], "only the race with a hole"
    archive.save(tmp_path, "open", archive.link("open", "pit", dict(session_key=9001)), b"[1]", records=1)
    assert not [j for j in ask() if (j.path, j.params.get("session_key")) == ("pit", 9001)]
    # telemetry: the archived five minutes of one car are left out and the rest is cut into windows around them
    high = lambda **k: [j for j in ask(small=False, high=True, races=[(2025, 1)], window=5, **k) if j.path == "car_data" and j.params["driver_number"] == 1]
    whole = high()
    a, b = whole[1].window
    archive.save(tmp_path, "open", whole[1].url, b"[1]", records=1)
    assert [j.window for j in high()] == [j.window for j in whole if j.window != (a, b)]
    archive.note_failure(tmp_path, whole[0].url, kind="absent", detail="HTTP 404")
    assert len(high()) == len(whole) - 2 and len(high(recheck=True)) == len(whole) - 1
    archive.note_failure(tmp_path, whole[2].url, kind="refused", detail="HTTP 401")
    assert len(high()) == len(whole) - 2, "a refused request is tried again another day"


def test_a_session_is_left_alone_until_it_is_over(tmp_path):
    """An answer fetched during a race would be kept for good and would never grow."""
    t = synthetic_tables(World())
    end = pd.Timestamp(t["sessions"][t["sessions"].session_key == 8501].date_end.iloc[0]).timestamp()
    small = lambda now: [j for j in plan.jobs(tmp_path, t, small=False, sessions=["qualifying"], now=now) if j.params.get("session_key") == 8501]
    assert not small(end + 3600) and len(small(end + 7 * 3600)) == 7
    archive.save(tmp_path, "open", archive.link("open", "stints", dict(session_key=8501)), b"[]", records=0)
    archive.note_failure(tmp_path, archive.link("open", "pit", dict(session_key=8501)), kind="absent", detail="HTTP 404")
    assert len(small(end + 7 * 3600)) == 5, "asked long after the session, so nothing there means nothing there"


def test_costs_follow_the_stated_arithmetic():
    j = [plan.Job("g", "open", "car_data", {}, "x", plan.PER_MINUTE["car_data"][0] * 30, (0, 1800)) for _ in range(90)]
    c = plan.cost(j)
    assert c["requests"] == 90 and c["sent"] == 90 * 30 * 37784 and c["disk"] == pytest.approx(90 * 30 * sum(plan.PER_MINUTE["car_data"][1:])) and c["seconds"] == pytest.approx(90 * 60 / 27)
    text = "\n".join(plan.describe(j))
    assert "2,700 driver-minutes x 37,784 bytes = 102 MB" in text and "30 a minute" in text
    assert net.LIMITS["jol"].seconds(100) == 150 and net.LIMITS["jol"].seconds(721) == pytest.approx(721 * 1.5 + 2 * (3600 - 540))


# ---------------------------------------------------------------- the collector from end to end
def test_from_nothing_to_a_database(tmp_path, monkeypatch, capsys):
    with Provider() as p:
        raw, store = place(monkeypatch, tmp_path, p)
        assert collector.main(["--plan"]) == 0 and not p.log and not store.exists(), "a plan downloads nothing"
        assert collector.main(["--run"]) == 0
        n = len(p.log)
        assert len({u for _, u, _ in p.log}) == n == len(list(archive.items(raw))), "nothing is asked for twice"
        laps = etl.load("laps", store)
        filled = laps[laps.source == "jolpica"]
        assert filled[["driver_number", "lap_number"]].to_numpy().tolist() == [[2, 3]], "the hole in race 1 comes from Jolpica"
        assert abs((filled.date_start.iloc[0].timestamp()) - p.world.times[1][2][2][0]) < .1
        assert collector.main(["--run"]) == 0 and len(p.log) == n and "Nothing is missing" in capsys.readouterr().out
        assert collector.main(["--status"]) == 0 and collector.main(["--verify"]) == 0
        assert (store / "SYNTHETIC.txt").exists(), "answers of a test server mark the whole store"
        monkeypatch.delenv("PITWALL_TEST_SERVER")
        assert collector.main(["--verify"]) == 1 and "must not be mixed" in capsys.readouterr().out


TELEMETRY = ["--telemetry", "--races", "2025/1", "--window", "5"]


def test_pending_build_compares_content_with_the_live_database(tmp_path, monkeypatch):
    raw, store = place(monkeypatch, tmp_path)
    store.mkdir()
    url = archive.link("open", "car_data", {"session_key": 123})
    saved = archive.save(raw, "open", url, b"[]")
    assert collector.pending_build()
    with etl.duckdb.connect(str(store / "pitwall.duckdb")) as con:
        con.execute("CREATE TABLE manifest AS SELECT ? AS url, ? AS sha256", [url, saved["sha256"]])
    assert not collector.pending_build()
    archive.save(raw, "open", url, b"[{}]")
    assert collector.pending_build(), "the same URL can have a revised answer"
    monkeypatch.setattr(collector, "RAW", tmp_path / "empty")
    with pytest.raises(SystemExit, match="missing downloads"):
        collector.pending_build()


def test_resume_with_no_remaining_requests_is_offline(tmp_path, monkeypatch):
    place(monkeypatch, tmp_path)
    monkeypatch.setattr(plan, "jobs", lambda *args, **kwargs: [])
    monkeypatch.setattr(collector, "Client", lambda *a, **kw: pytest.fail("unexpected network client"))
    builds = []
    monkeypatch.setattr(collector, "pending_build", lambda: not builds)
    monkeypatch.setattr(collector, "rebuild", lambda: builds.append(True))
    assert collector.main([*TELEMETRY, "--plan"]) == 0
    assert collector.main([*TELEMETRY, "--no-build"]) == 0
    assert not builds
    assert collector.main(TELEMETRY) == 0
    assert collector.main(TELEMETRY) == 0
    assert builds == [True]


def test_resume_indexes_saved_telemetry_without_requesting_it_again(tmp_path, monkeypatch):
    with Provider() as p:
        _, store = place(monkeypatch, tmp_path, p)
        assert collector.main(["--run"]) == 0
        assert collector.main([*TELEMETRY, "--no-build"]) == 0
        n = len(p.log)
        assert collector.main([*TELEMETRY, "--plan"]) == 0
        assert collector.main([*TELEMETRY, "--no-build"]) == 0
        assert etl.load("car_data", store).empty
        assert collector.main(TELEMETRY) == 0
        assert not etl.load("car_data", store).empty
        assert not etl.load("location", store).empty
        monkeypatch.setattr(collector, "rebuild", lambda: pytest.fail("database already current"))
        assert collector.main(TELEMETRY) == 0
        assert len(p.log) == n


def test_faults_do_not_change_what_is_stored(tmp_path, monkeypatch):
    with Provider() as p:
        raw, _ = place(monkeypatch, tmp_path / "calm", p)
        assert collector.main(["--run"]) == 0 and collector.main(TELEMETRY) == 0
        calm = contents(raw)
    with Provider() as p:
        raw, store = place(monkeypatch, tmp_path / "storm", p)
        faults = [("/weather", 429, {"Retry-After": "0"}), ("/stints", 500), ("/laps", "cut"), ("/results", "half"), ("/position", 503), ("sessions?year=2025", "cut"), ("driver_number=2&", "half"), ("/location", "cut"), ("/car_data", 429, {"Retry-After": "0"}), ("/car_data", 502)]
        p.faults.extend(faults)
        assert collector.main(["--run"]) == 0 and collector.main(TELEMETRY) == 0
        assert not p.faults and contents(raw) == calm
        bad = [archive.problem(i) for i in archive.items(raw)]
        assert not any(bad) and not [f for f in archive.failures(raw).values() if f["kind"] != "absent"]
        assert sum(i.record["attempts"] > 1 for i in archive.items(raw)) >= 9


def test_a_killed_run_goes_on_where_it_was(tmp_path, monkeypatch):
    """The process is killed without warning in the middle of the telemetry. The next run asks only for what is missing."""
    with Provider() as p:
        place(monkeypatch, tmp_path / "calm", p)
        assert collector.main(["--run"]) == 0 and collector.main(TELEMETRY) == 0
        calm = contents(tmp_path / "calm" / "raw")
        place(monkeypatch, tmp_path / "killed", p)
        assert collector.main(["--run"]) == 0
        p.log.clear()
        env = dict(os.environ, PITWALL_LOCAL=str(tmp_path / "killed"), PITWALL_STORE=str(tmp_path / "killed" / "store"), PITWALL_TEST_SERVER=p.url, PYTHONWARNINGS="ignore")
        p.faults.extend([("driver_number=3&", "slow", .3)] * 20)  # time to strike
        run = subprocess.Popen([sys.executable, "-m", "pitwall.collector", *TELEMETRY], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)  # noqa: S603 - our own module
        begin = time.time()
        while sum("driver_number=3&" in u for _, u, _ in p.log) < 3 and time.time() - begin < 60:
            time.sleep(.02)
        run.kill()
        run.communicate(timeout=30)
        p.faults.clear()
        time.sleep(.5)
        raw = tmp_path / "killed" / "raw"
        half = {i.record["url"] for i in archive.items(raw) if i.window}
        assert 12 <= len(half) < 24 and all(archive.problem(i) is None for i in archive.items(raw))
        p.log.clear()
        assert collector.main(TELEMETRY) == 0
        again = {u for _, u, s in p.log if s == 200}
        assert not again & {archive.unquote(u.removeprefix(p.url)) for u in half}, "no stored window is asked for again"
        assert contents(raw) == calm


def test_an_empty_session_is_not_published_and_not_asked_for_again(tmp_path, monkeypatch):
    w = World()
    w.empty = {("weather", 9002), ("pit", 9002)}
    with Provider(w) as p:
        raw, store = place(monkeypatch, tmp_path, p)
        assert collector.main(["--run"]) == 0
        n = len(p.log)
        assert collector.main(["--run"]) == 0 and len(p.log) == n
        states = {(r["round"], r["session"]): r["endpoints"] for r in coverage.matrix(coverage.reader(store / "pitwall.duckdb"))}
        assert states[2, "Race"]["weather"]["state"] == states[2, "Race"]["pit"]["state"] == "not_published" and states[1, "Race"]["weather"]["state"] == "complete"
        w.empty = set()
        assert collector.main(["--run", "--recheck"]) == 0 and len(p.log) == n + 2
        states = {(r["round"], r["session"]): r["endpoints"] for r in coverage.matrix(coverage.reader(store / "pitwall.duckdb"))}
        assert states[2, "Race"]["weather"]["state"] == "complete"


def test_a_refusal_ends_the_run_and_shows_as_blocked(tmp_path, monkeypatch, capsys):
    with Provider() as p:
        raw, store = place(monkeypatch, tmp_path, p)
        assert collector.main(["--run"]) == 0
        p.log.clear()
        p.faults.extend([("/v1/", 401)] * 50)
        assert collector.main(["--telemetry", "--races", "2025/2"]) == 3 and len(p.log) == 2 and "paying users" in capsys.readouterr().out
        p.log.clear()
        p.faults.clear()
        p.faults.extend([("/car_data", 403)] * 50)  # only one kind of data needs a subscription: the rest goes on
        assert collector.main(["--telemetry", "--races", "2025/2"]) == 1 and Counter(s for *_, s in p.log) == {403: 2, 200: 4} and "2 more requests for car telemetry are left out" in capsys.readouterr().out
        states = {(r["round"], r["session"]): r["endpoints"] for r in coverage.matrix(coverage.reader(store / "pitwall.duckdb"))}
        assert states[2, "Race"]["car_data"]["state"] == "blocked" and "403" in states[2, "Race"]["car_data"]["note"]
        assert states[None, "Race"]["car_data"]["state"] == "cancelled" and states[1, "Race"]["car_data"]["state"] == "missing"
        p.faults.clear()
        assert collector.main(["--telemetry", "--races", "2025/2"]) == 0 and not [f for f in archive.failures(raw).values() if f["kind"] == "refused"]


def test_a_long_break_or_a_silent_provider_ends_the_run(tmp_path, monkeypatch, capsys):
    with Provider() as p:
        place(monkeypatch, tmp_path, p)
        p.faults.append(("/sessions", 429, {"Retry-After": "7200"}))
        assert collector.main(["--run"]) == 3 and len(p.log) == 1 and "break of 120 minutes" in capsys.readouterr().out
        monkeypatch.setattr(net, "FIRST", .001)
        p.faults.extend([("/", 500)] * 100)
        assert collector.main(["--run"]) == 3 and "does not answer" in capsys.readouterr().out and len(p.log) == 1 + 3 * net.TRIES


def test_windows_that_are_too_big_are_halved(tmp_path, monkeypatch):
    with Provider() as p:
        raw, store = place(monkeypatch, tmp_path, p)
        assert collector.main(["--run"]) == 0
        p.longest = 200
        assert collector.main(["--telemetry", "--races", "2025/1", "--window", "20"]) == 0
        assert max(b - a for a, b in (i.window for i in archive.items(raw) if i.window)) <= 200
        laps, _ = coverage.telemetry(coverage.reader(store / "pitwall.duckdb"))
        assert (laps.car_data_hole == 0).all() and (laps.location_hole == 0).all()


def test_a_large_download_needs_a_yes(tmp_path, monkeypatch, capsys):
    with Provider() as p:
        place(monkeypatch, tmp_path, p)
        monkeypatch.setattr(collector, "ASK_BYTES", 1000)
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
        assert collector.main(["--run"]) == 2 and not p.log and "Add --yes" in capsys.readouterr().out
        monkeypatch.setattr(sys, "stdin", type("Console", (), dict(isatty=lambda self: True))())
        said = []
        monkeypatch.setattr("builtins.input", lambda text: said.append(text) or "no")
        assert collector.main(["--run"]) == 2 and not p.log and "yes" in said[0]
        monkeypatch.setattr("builtins.input", lambda text: "Evet")
        assert collector.main(["--run"]) == 0 and p.log


def test_space_and_a_second_collector_are_checked_first(tmp_path, monkeypatch, capsys):
    with Provider() as p:
        place(monkeypatch, tmp_path, p)
        monkeypatch.setattr(collector.shutil, "disk_usage", lambda _: type("U", (), dict(free=1e6)))
        assert collector.main(["--run", "--yes"]) == 2 and not p.log and "Not enough disk space" in capsys.readouterr().out
        monkeypatch.undo()
        place(monkeypatch, tmp_path, p)
        with collector.only_one(), pytest.raises(SystemExit, match="already running"):
            collector.main(["--run"])
        assert not p.log


def test_a_wrong_answer_is_reported_and_not_stored(tmp_path, monkeypatch, capsys):
    with Provider() as p:
        raw, _ = place(monkeypatch, tmp_path, p)
        p.faults.append(("/pit?session_key=9001", "wrong", [dict(session_key=1, meeting_key=1, driver_number=1, date="2025-03-02T13:00:00+00:00")]))
        assert collector.main(["--run"]) == 1 and "asked for" in capsys.readouterr().out
        assert not [i for i in archive.items(raw) if i.endpoint == "pit" and i.session == 9001]
        assert collector.main(["--run"]) == 0 and not archive.failures(raw)


def test_damaged_answers_are_put_aside_and_fetched_again(tmp_path, monkeypatch, capsys):
    with Provider() as p:
        raw, store = place(monkeypatch, tmp_path, p)
        assert collector.main(["--run"]) == 0
        before, built = contents(raw), (store / "quality.json").read_text()
        for name in ("weather", "results"):  # one of each provider. The page of results would never be planned again by itself
            item = next(i for i in archive.items(raw) if i.endpoint == name and i.record["records"])
            (item.folder / (item.record["sha256"] + ".json")).write_bytes(b"[]")
        with pytest.raises(ValueError, match="Hash mismatch"):
            etl.build(raw, store)
        assert collector.main(["--verify"]) == 1 and collector.main(["--verify", "--repair"]) == 1 and "Put aside" in capsys.readouterr().out
        assert len(list((raw / "damaged").iterdir())) == 2, "kept, not deleted"
        p.faults.extend([("/weather", 404)])  # as long as one is still missing, nothing is rebuilt from a part
        assert collector.main(["--run"]) in (0, 1) and "still missing" in capsys.readouterr().out and (store / "quality.json").read_text() == built
        assert collector.main(["--run", "--recheck"]) == 0 and contents(raw) == before and collector.main(["--verify"]) == 0


def test_an_incomplete_raw_folder_is_refused(tmp_path, monkeypatch, capsys):
    with Provider() as p:
        raw, _ = place(monkeypatch, tmp_path, p)
        assert collector.main(["--run"]) == 0
        shutil.rmtree(next(i for i in archive.items(raw) if i.endpoint == "stints").folder)
        n = len(p.log)
        assert collector.main(["--run"]) == 1 and len(p.log) == n and "not all in" in capsys.readouterr().out


@pytest.mark.parametrize("bad", [["--races", "monaco"], ["--races", "2025"], ["--sessions", "warmup"], ["--window", "500"]])
def test_wrong_options_are_explained(bad):
    with pytest.raises(SystemExit) as e:
        collector.main(bad)
    assert e.value.code == 2


# ---------------------------------------------------------------- partitions and coverage
@pytest.fixture(scope="module")
def farm(tmp_path_factory):
    """One synthetic archive with telemetry for every car of two races. Car 1 loses 12 s in lap 3, car 2 has a dead brake sensor, car 3 starts sending late, car 4 retires."""
    w = World()
    w.dropouts = [(1, 160., 172.), (3, -9999., 30.)]
    w.dead = {(2, "brake")}
    folder, m = tmp_path_factory.mktemp("farm"), pytest.MonkeyPatch()
    # The plan asks for every season up to today, so a new year would change what the tests of this archive count.
    m.setattr(plan, "time", SimpleNamespace(time=lambda: TODAY, gmtime=time.gmtime))
    with Provider(w) as p:
        raw, store = place(m, folder, p)
        assert collector.main(["--run"]) == 0 and collector.main(["--telemetry", "--races", "2025/1", "--window", "5"]) == 0
    m.undo()
    return w, raw, store


def test_holes_by_hand():
    t = np.array([10., 10.5, 11., 15., 15.5, 16.])
    h = coverage.holes(t)
    assert h.tolist() == [[-np.inf, 10.], [11., 15.], [16., np.inf]]
    gone, longest = coverage.lost(h, np.array([10., 12., 16., 5., 9.]), np.array([16., 14.5, 20., 9., 11.]))
    assert gone.tolist() == [4., 2.5, 4., 4., 0.] and longest.tolist() == [4., 2.5, 4., 4., 0.]  # one second at the edge is normal spacing
    assert coverage.lost(coverage.holes(np.array([])), np.array([0.]), np.array([90.]))[0].tolist() == [90.]


def test_the_stored_samples_are_the_samples_that_were_sent(farm):
    w, raw, store = farm
    for feed in ("car_data", "location"):
        got = etl.load(feed, store, 9001)
        assert got.equals(etl.load(feed, store)) and not got.duplicated(schema.KEYS[feed]).any()
        for car in range(1, 5):
            low, high = w.lights(1) - 400, w.finish(1) + 900
            sent = pd.DataFrame(w.samples(feed, 9001, car, low, high)).assign(date=lambda x: pd.to_datetime(x.date, format="ISO8601"))
            mine = got[got.driver_number == car]
            sent = sent[sent.date.between(mine.date.min(), mine.date.max())]
            assert len(mine) == len(sent) and (mine.date.to_numpy() == sent.date.to_numpy()).all()
            for column in coverage.FEEDS[feed]:
                want = sent[column].to_numpy(float)
                np.testing.assert_array_equal(mine[column].to_numpy(float), np.where(want == 104, np.nan, want) if column == "brake" else want)
    found = {i["check"]: i["rows"] for i in json.loads((store / "quality.json").read_text())["issues"] if i["table"] == "car_data"}
    assert found["brake outside [0, 100]"] == (etl.load("car_data", store).driver_number == 2).sum()


def test_overlapping_windows_and_lost_positions(tmp_path):
    w = World()
    key = dict(session_key=9001, driver_number=1)
    for a, b in ((0, 60), (50, 120)):
        q = key | {"date>": archive.stamp(w.lights(1) + a), "date<": archive.stamp(w.lights(1) + b)}
        rows = w.samples("location", 9001, 1, archive.when(q["date>"]), archive.when(q["date<"]))
        for r in rows[:5]:
            r.update(x=0, y=0, z=0)
        archive.save(tmp_path / "raw", "open", archive.link("open", "location", q), json.dumps(rows).encode(), records=len(rows))
    parts = list(archive.items(tmp_path / "raw"))
    facts = partition.write("location", 9001, parts, tmp_path)
    got = pd.read_parquet(tmp_path / "location" / "9001.parquet")
    whole = w.samples("location", 9001, 1, *(archive.when(archive.stamp(w.lights(1) + s)) for s in (0, 120)))
    assert len(got) == len(whole) == facts["rows"] and got.date.is_monotonic_increasing and got.x.isna().sum() >= 5
    assert {i["check"] for i in facts["issues"]} == {"duplicate key", "position is exactly 0, 0, 0"} and got.x.dtype == float
    assert partition.write("location", 9001, parts, tmp_path)["reused"]
    (tmp_path / "location" / "9001.parquet").write_bytes(b"damaged")
    assert "reused" not in partition.write("location", 9001, parts, tmp_path), "a damaged file is made again"


def test_only_changed_sessions_are_read_again(farm, tmp_path, monkeypatch):
    w, raw, store = farm
    shutil.copytree(raw, tmp_path / "raw")
    shutil.copytree(store, tmp_path / "store")
    before = {f: f.stat().st_mtime_ns for f in (tmp_path / "store" / "tables").glob("*/*.parquet")}
    report = etl.build(tmp_path / "raw", tmp_path / "store")
    assert report["sessions_reused"] == 2 and {f: f.stat().st_mtime_ns for f in before} == before
    item = next(i for i in archive.items(tmp_path / "raw") if i.endpoint == "car_data" and i.driver == 1)
    archive.save(tmp_path / "raw", "open", item.record["url"], json.dumps(json.loads(item.body())[:-50]).encode())
    etl.build(tmp_path / "raw", tmp_path / "store")
    changed = {f.parent.name for f, t in before.items() if f.stat().st_mtime_ns != t}
    assert changed == {"car_data", "telemetry_laps", "telemetry_cars"}


def test_the_database_survives_a_failed_rebuild(farm, tmp_path, monkeypatch):
    _, raw, store = farm
    shutil.copytree(store, tmp_path / "store")
    before = (tmp_path / "store" / "pitwall.duckdb").read_bytes()
    monkeypatch.setattr(etl.duckdb, "connect", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("no memory")))
    with pytest.raises(RuntimeError):
        etl.build(raw, tmp_path / "store")
    assert (tmp_path / "store" / "pitwall.duckdb").read_bytes() == before


def test_other_sessions_stay_out_of_the_race_tables(tmp_path, monkeypatch):
    with Provider() as p:
        _, store = place(monkeypatch, tmp_path, p)
        assert collector.main(["--run"]) == 0
        races = etl.load("laps", store)
        assert collector.main(["--run", "--sessions", "qualifying"]) == 0
        pd.testing.assert_frame_equal(etl.load("laps", store), races)
        assert set(etl.load("other_laps", store).session_key) == {8501, 8502}
        rows = {(r["round"], r["session"]): r["endpoints"] for r in coverage.matrix(coverage.reader(store / "pitwall.duckdb"))}
        assert rows[1, "Qualifying"]["laps"]["state"] == "complete" and rows[1, "Practice 1"]["laps"]["state"] == "missing" and rows[None, "Qualifying"]["laps"]["state"] == "cancelled"


def test_coverage_tells_holes_dead_sensors_and_retirements_apart(farm):
    w, _, store = farm
    laps, cars = coverage.telemetry(coverage.reader(store / "pitwall.duckdb"))
    lap = lambda car, k: laps[(laps.driver_number == car) & (laps.lap_number == k)].iloc[0]
    k = next(k for k, (t, d, _) in enumerate(w.times[1][1], 1) if t <= w.lights(1) + 160 < t + d)
    hit = lap(1, k)
    assert hit.car_data_hole == pytest.approx(12, abs=1) and hit.car_data_share == pytest.approx(1 - hit.car_data_hole / hit.seconds, abs=1e-6) and hit.location_hole > 11
    others = laps[(laps.driver_number == 1) & (laps.lap_number != k)]
    assert (others.car_data_hole == 0).all() and (others.car_data_share == 1).all()
    dead = laps[laps.driver_number == 2]
    assert (dead.brake == 0).all() and (dead.speed == 1).all() and (dead.car_data_share == 1).all(), "the other channels of that car are fine"
    late = lap(3, 1)
    assert late.car_data_share == pytest.approx(1 - 30 / late.seconds, abs=.02) and lap(3, 2).car_data_share == 1
    out = laps[laps.driver_number == 4].iloc[-1]
    assert not out.finished and out.seconds == pytest.approx(.4 * w.pace, abs=3) and out.car_data_share == pytest.approx(1, abs=.01)
    after = cars[(cars.driver_number == 4) & (cars.endpoint == "car_data")].iloc[0]
    assert after.after > 300 and after.during + after.before + after.after == after.samples, "samples after the retirement are counted apart"
    # An older store without these tables gives the same numbers from the samples.
    query = coverage.reader(store / "pitwall.duckdb")
    has = coverage.has
    try:
        coverage.has = lambda q, name: False if name.startswith("telemetry") else has(q, name)
        again, _ = coverage.telemetry(query)
    finally:
        coverage.has = has
    a, b = (x.sort_values(["driver_number", "lap_number"], ignore_index=True) for x in (laps, again))
    np.testing.assert_allclose(a.select_dtypes("number").to_numpy(float), b.select_dtypes("number").to_numpy(float), atol=1e-6)


def test_the_matrix_names_every_session_once(farm):
    w, _, store = farm
    rows = coverage.matrix(coverage.reader(store / "pitwall.duckdb"))
    assert len(rows) == len(w.sessions(2025)) and len({r["session_key"] for r in rows}) == len(rows)
    race = next(r for r in rows if (r["round"], r["session"]) == (1, "Race"))["endpoints"]
    assert race["laps"]["state"] == "partial" and "filled from Jolpica" in race["laps"]["note"] and race["car_data"]["state"] == "partial" and race["stints"]["state"] == "complete"
    assert set(coverage.STATES) == {"complete", "partial", "missing", "cancelled", "not_published", "corrupt", "blocked"}
    corrupt = coverage.matrix(coverage.reader(store / "pitwall.duckdb"), corrupt={("pit", 9001)})
    assert next(r for r in corrupt if r["session_key"] == 9001)["endpoints"]["pit"]["state"] == "corrupt"
    future = coverage.matrix(coverage.reader(store / "pitwall.duckdb"), now=pd.Timestamp("2025-01-01", tz="UTC").timestamp())
    assert next(r for r in future if r["session_key"] == 8501)["endpoints"]["laps"]["state"] == "not_published"
    total = coverage.summary(rows)[2025]["race"]
    assert total["sessions"] == 3 and total["endpoints"]["laps"] == dict(partial=1, complete=1, cancelled=1)


# ---------------------------------------------------------------- deep checks of a race
def judged(farm, change=None, number=2):
    """The findings about synthetic race 2, after `change` has spoiled its tables."""
    t = checks.tables(coverage.reader(farm[2] / "pitwall.duckdb"))
    calendar = t["races"].dropna(subset=["session_key"]).astype({"session_key": "int64"})
    t["circuit_keys"] = calendar.merge(t["sessions"][["session_key", "circuit_key"]], on="session_key")
    if change:
        change(t)
    row = next(r for r in calendar.itertuples() if r.round == number)
    r = checks.race(row, t, plan.spans(t["laps"], t["results"], calendar)[2025, number])
    return {f["check"]: f for f in r.found if f["level"] != "note"}, {f["check"]: f for f in r.found if f["level"] == "note"}, r


def at(t, car, lap=None, key=9002):
    m = t["laps"]
    return m.index[(m.session_key == key) & (m.driver_number == car) & (True if lap is None else m.lap_number == lap)]


def spoil(name):
    def change(t):
        m = t["laps"]
        if name == "laps complete":
            t["laps"] = m.drop(at(t, 1, 4))
        elif name == "no lap twice":
            t["laps"] = pd.concat([m, m.loc[at(t, 1, 4)]], ignore_index=True)
        elif name == "no lap after the flag":
            m.loc[at(t, 3, 6), "lap_number"] = 9
        elif name == "start times in order":
            m.loc[at(t, 2, 3), "date_start"] += pd.Timedelta(minutes=9)
        elif name == "lap 1 starts at lights out":
            m.loc[at(t, 1, 1).union(at(t, 2, 1)).union(at(t, 3, 1)).union(at(t, 4, 1)), "date_start"] += pd.Timedelta(seconds=20)
        elif name == "sectors add up":
            m.loc[at(t, 2, 2), "duration_sector_2"] += .5
        elif name == "winning time":
            m.loc[at(t, 1, 2), "lap_duration"] += 3
        elif name == "order at the flag":
            e = t["results"]
            e.loc[(e["round"] == 2) & (e.position <= 2), "position"] = [2, 1]
        elif name == "retirements":
            e = t["results"]
            e.loc[(e["round"] == 2) & (e.position == 3), "laps"] = 3
        elif name == "tyres cover the race":
            n = t["stints"]
            t["stints"] = n.drop(n.index[(n.session_key == 9002) & (n.driver_number == 1) & (n.stint_number == 1)])
        elif name == "right race":
            t["sessions"].loc[t["sessions"].session_key == 9002, "date_start"] += pd.Timedelta(days=4)
    return change


def test_a_clean_race_has_no_findings(farm):
    wrong, notes, r = judged(farm)
    assert not wrong and not notes and r.compared["steps"] == 18 and r.compared["sector sums"] == 21 and r.compared["gaps at the flag"] == 3 and r.compared["stops"] == 4 and r.compared["retired"] == {"SAD": 3}


@pytest.mark.parametrize("name", ["laps complete", "no lap twice", "no lap after the flag", "start times in order", "lap 1 starts at lights out", "sectors add up", "winning time", "order at the flag", "retirements", "tyres cover the race", "right race"])
def test_every_check_finds_what_it_is_for(farm, name):
    wrong, _, _ = judged(farm, spoil(name))
    assert name in wrong and wrong[name]["level"] == "problem", wrong


def test_penalties_explain_a_changed_order_but_other_gaps_do_not(farm):
    def penalty(seconds):
        def change(t):
            e = t["results"]
            first, second = (e.index[(e["round"] == 2) & (e.position == p)][0] for p in (1, 2))
            e.loc[second, "race_time_ms"] += 1000 * seconds
            third = e.index[(e["round"] == 2) & (e.position == 3)][0]
            if e.race_time_ms[second] > e.race_time_ms[third]:
                e.loc[[second, third], "position"] = [3, 2]
        return change
    wrong, _, r = judged(farm, penalty(10))
    assert not wrong and list(r.compared["penalties"].values()) == [10]
    wrong, _, _ = judged(farm, penalty(7.4))
    assert "order at the flag" in wrong


def test_peculiarities_of_the_feeds_are_notes(farm):
    def early(t):
        n = t["stints"]
        mine = n.session_key == 9002
        n.loc[mine & (n.stint_number == 2), "lap_start"] -= 1
        n.loc[mine & (n.stint_number == 1), "lap_end"] -= 1
    _, notes, _ = judged(farm, early)
    assert "one lap early" in notes["tyre changes at the stop"]["detail"]

    def numbers(t):
        p = t["pit"]
        p.loc[p.session_key == 9002, "lap_number"] += 3
    _, notes, _ = judged(farm, numbers)
    assert "4 have a record with a wrong lap number, 0 have none" in notes["stops have a record"]["detail"]


def test_telemetry_must_add_up_to_the_circuit(farm):
    query = coverage.reader(farm[2] / "pitwall.duckdb")
    lines = dict(monaco=dict(official_m=[[2023, 3337]]))
    d = checks.telemetry_length(query, lines)
    assert len(d) >= 12 and d.error.abs().max() < .005 and not ((d.driver_number == 1) & (d.lap == 3)).any(), "the lap with a hole is left out"
    assert (checks.telemetry_length(query, dict(monaco=dict(official_m=[[2023, 3600]]))).error < -.05).all()


# ---------------------------------------------------------------- what the pages get
@pytest.fixture
def web(farm, monkeypatch):
    store = farm[2]
    monkeypatch.setattr(api, "DB", store / "pitwall.duckdb")
    monkeypatch.setattr(routes_data, "STORE", store)
    c = TestClient(api.app)
    return lambda path, **q: c.get("/api/v1" + path, params=q)


def test_a_hole_in_the_middle_of_a_lap_stays_a_hole(web, farm):
    w = farm[0]
    k = next(k for k, (t, d, _) in enumerate(w.times[1][1], 1) if t <= w.lights(1) + 160 < t + d)
    d = web(f"/telemetry/2025/1/SAA/{k}").json()
    gap, = d["gaps"]
    assert not d["complete"] and gap["to_s"] - gap["from_s"] == pytest.approx(12, abs=1) and d["kind"] == "simulated"
    inside = [i for i, t in enumerate(d["t"]) if gap["from_s"] < t < gap["to_s"]]
    assert len(inside) == 1, "one empty point lifts the pen of a chart"
    assert all(d[c][inside[0]] is None for c in ("speed", "throttle", "brake", "gear", "rpm", "drs", "x", "y"))
    assert max(np.diff([t for i, t in enumerate(d["t"]) if i not in inside])) > 11 and d["share"] == pytest.approx(1 - 12 / d["lap_time"], abs=.02)
    assert (np.diff(d["distance"]) >= 0).all() and d["length"] == d["official_length"] and "hole" in d["note"]
    whole = web(f"/telemetry/2025/1/SAA/{k + 1}").json()
    assert whole["complete"] and whole["gaps"] == [] and None not in whole["speed"] + whole["x"] and whole["length"] == pytest.approx(3337, rel=.005)


def test_late_dead_and_retired_cars_in_the_answers(web):
    late = web("/telemetry/2025/1/SAC/1").json()
    assert late["gaps"][0]["from_s"] == 0 and late["gaps"][0]["to_s"] == pytest.approx(30.5, abs=1) and late["speed"][0] is None
    dead = web("/telemetry/2025/1/SAB/2").json()
    assert dead["complete"] and set(dead["brake"]) == {None} and None not in dead["speed"]
    out = web("/telemetry/2025/1/SAD/4").json()
    assert out["finished"] is False and out["lap_time"] is None and out["speed"][-1] is not None
    d = web("/telemetry/2025/1").json()
    cars = {c["code"]: c for c in d["drivers"]}
    assert d["state"] == "partial" and cars["SAD"]["stopped_on_lap"] == 4 and cars["SAA"]["stopped_on_lap"] is None and cars["SAD"]["outside"]["after"] > 300
    assert cars["SAB"]["channels"]["brake"] == 0 and cars["SAB"]["channels"]["speed"] == 1 and cars["SAA"]["partial"] == 1 and cars["SAA"]["complete"] == 5
    assert all(len(c["lap"]) == len(c["time"]) == len(c["car"]) == len(c["hole"]) for c in d["drivers"])


def test_a_race_without_telemetry_says_so_everywhere(web):
    d = web("/telemetry/2025/2").json()
    assert d["state"] == "missing" and d["drivers"] == [] and "DOWNLOAD_TELEMETRY" in d["note"]
    r = web("/telemetry/2025/2/SAA/1")
    assert r.status_code == 404 and "no car telemetry of this race" in r.json()["detail"]
    assert web("/telemetry", season=2025, rd=2).json() == [] and web("/coverage/2025/2").json()["telemetry"]["state"] == "missing"
    for path, code in (("/telemetry/2025/1/SAA/99", 404), ("/telemetry/2025/1/XXX/1", 404), ("/telemetry/2025/1/SAA/0", 422), ("/telemetry/2025/1/saa/1", 422), ("/telemetry/2025/9", 404), ("/coverage/2025/9", 404), ("/coverage/2019/1", 422)):
        assert web(path).status_code == code, path
    assert web("/telemetry", fastest=0).status_code == 422


def test_the_list_of_laps_holds_only_whole_ones_and_ends_somewhere(web):
    rows = web("/telemetry").json()
    assert set(rows[0]) == {"season", "round", "race", "code", "lap_number", "lap_duration"} and len(rows) == 5 + 6 + 5 + 3  # car 1 has a hole, car 3 starts late, car 4 stops on lap 4
    assert len(web("/telemetry", fastest=2).json()) == 8 and all(web(f"/telemetry/2025/1/{r['code']}/{r['lap_number']}").json()["complete"] for r in rows[:6])


def test_coverage_answers(web):
    d = web("/coverage").json()
    assert d["kind"] == "simulated" and {s["source"]: s["answers"] for s in d["stored"]}["jol"] == 14 and len(d["races"]) == 3
    assert d["seasons"]["2025"]["race"]["sessions"] == 3 and set(d["states"]) == set(coverage.STATES)
    one = web("/coverage/2025/1").json()
    assert [s["session"] for s in one["sessions"]] == ["Practice 1", "Qualifying", "Race"] and len(one["cars"]) == 4
    car = one["cars"][1]
    assert car["code"] == "SAB" and car["laps"] == 6 and car["filled"] == 1 and car["telemetry"]["complete"] == 6 and car["stints"] == 2 and car["pit_records"] == car["stops"] == 1
    assert not {"position", "points", "status"} & set(car), "places and points stay in /result"
    assert one["exceptions"] == [] and web("/coverage/2025/1").json()["kind"] == "simulated", "oddities of real races do not belong to made-up ones"


# ---------------------------------------------------------------- the private archive
@real
def test_the_real_archive_is_counted_as_it_is():
    rows = coverage.matrix(coverage.reader(STORE / "pitwall.duckdb"))
    kinds = Counter((r["kind"], r["endpoints"]["laps"]["state"] == "cancelled") for r in rows)
    assert sum(kinds.values()) >= 495 and kinds["race", False] >= 93 and kinds["race", True] == 3 and sum(n for (_, off), n in kinds.items() if off) == 15
    seen = {(r["season"], r["round"]): r["endpoints"] for r in rows if r["kind"] == "race" and r["round"]}
    for key in ((2023, 6), (2024, 8), (2025, 8), (2026, 6)):
        assert seen[key]["laps"]["state"] == "complete", key
    assert "446 laps are absent from OpenF1" in seen[2025, 6]["laps"]["note"]


@real
def test_the_five_minutes_of_melbourne_are_called_five_minutes():
    laps, _ = coverage.telemetry(coverage.reader(STORE / "pitwall.duckdb"))
    m = laps[(laps.session_key == 9693) & laps.seconds.notna()]
    if (m.car_data_hole == 0).sum() == len(m):
        pytest.skip("the whole race has been downloaded")
    assert len(m) == 921 and (m.car_data_hole == 0).sum() == 40 and (m.seconds * m.car_data_share).sum() / m.seconds.sum() == pytest.approx(.0514, abs=1e-3)


@real
def test_every_oddity_of_the_archive_is_explained():
    """A new problem in any race fails here and in scripts/verify_data.py, until somebody has looked at it."""
    out = checks.every_race(coverage.reader(STORE / "pitwall.duckdb"))
    found = [f for r in out.values() for f in r.found]
    assert not [f for f in found if f["level"] == "problem"]
    assert {(f["check"], f["season"], f["round"]) for f in found if f["level"] == "known"} <= set(checks.KNOWN)
    for key, cars in (((2023, 6), 19), ((2024, 8), 16), ((2025, 8), 18), ((2026, 6), 16)):
        assert out[key].compared["gaps at the flag"] == cars and out[key].compared["steps"] > 1200, key


@real
def test_monaco_2024_is_restarted_with_known_times():
    r = checks.restart_2024(coverage.reader(STORE / "pitwall.duckdb"))
    assert r["lights_out"].startswith("2024-05-26 13:03:11") and r["lap_1_of_the_leader_s"] == 2456.33 and r["restarted"] == 16 and r["out_on_lap_1"] == ["HUL", "MAG", "OCO", "PER"] and r["false_lap_1_s"] == [7.6, 77.5]


@real
def test_the_wrong_stamps_after_a_red_flag_are_known():
    """Lights out from the official race time agrees with the first stamp in every race but two."""
    t = plan.tables_from(STORE)
    late = {k: round(v["stamp"] - v["lights"]) for k, v in plan.spans(t["laps"], t["results"], t["races"]).items() if abs(v["stamp"] - v["lights"]) > 2}
    assert late.pop((2024, 8)) == 2449 and late.pop((2024, 4)) == 131 and not late
