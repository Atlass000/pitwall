"""The server as a whole: request values, limits, the lap stream, logs and numbers. On synthetic races always, on the private archive when it is there."""
import asyncio
import copy
import functools
import inspect
import json
import os
import random
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import numpy as np
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from real_server import ARCHIVE, Server, synthetic_store

from pitwall import api, checks, history, limits, live, ops, predict, serving
from pitwall.config import STORE, load_model

private = pytest.mark.skipif(not ARCHIVE, reason="needs the private race data")
FINE = {200, 404, 409, 422, 429, 503}
INTERNAL = re.compile(r"Traceback|File \"|/home/|/usr/|\\\\|site-packages|duckdb|pandas|pydantic|numpy|KeyError|ValueError|TypeError|IndexError|NoneType|object at 0x|SELECT ", re.I)


@pytest.fixture(scope="module", params=["synthetic", pytest.param("archive", marks=private)])
def served(request):
    with Server(synthetic_store() if request.param == "synthetic" else STORE) as s:
        s.races = s.get("/races").json()
        yield s


@pytest.fixture(scope="module")
def synthetic():
    with Server(synthetic_store()) as s:
        s.races = s.get("/races").json()
        yield s


# ---------------------------------------------------------------- request values
WORDS = ("", " ", "x", "VER", "ver", "VERR", "NOR,VER", "'; DROP TABLE laps; --", "../../pyproject.toml", "..%2f..%2f", "\x00", "🏎️", "NaN", "-inf", "null", "1e999", "9" * 400, "<script>alert(1)</script>", "２０２５", "true", "20,,30", ",")
NUMBERS = (0, 1, 2, 3, 5, 8, 24, 30, 40, 41, 44, 51, 77, 78, 89, 90, 150, 151, -1, 1949, 1999, 2023, 2025, 2026, 2027, 2.5, 2 ** 31, 2 ** 63, 10 ** 30)


def plausible(name, races, rng):
    race = rng.choice(races)
    codes = ["VER", "NOR", "HAM", "SAA", "SAB", "SAT", "XXX"]
    return dict(season=race["season"], rd=race["round"], year=rng.choice([1950, 1976, 2008, 2016, 2025, 2026]), lap=rng.randint(1, 80), after=rng.randint(1, 24), code=rng.choice(codes), codes=",".join(rng.sample(codes, 2)), back=rng.randint(1, 20), stops=rng.choice(["", "30", "30,55", "88"]),
                name=rng.choice(["laps", "results", "spa", "albert_park", "weather"]), kind=rng.choice(["csv", "parquet"]), case="cp_h0.2", q=rng.choice(["ver", "tyre", ""]), limit=rng.randint(1, 100), out=rng.choice(["", "VER", "max-verstappen"]), topic="tyres", reveal="true", winners="true").get(name, rng.choice(NUMBERS))


def random_request(path, method, spec, races, rng):
    query = {}
    for p in spec.get("parameters", []):
        value = plausible(p["name"], races, rng) if rng.random() < .7 else rng.choice(WORDS + NUMBERS)
        if p["in"] == "path":
            path = path.replace("{" + p["name"] + "}", quote(str(value), safe="") or "%20")
        elif p.get("required") and rng.random() < .95 or rng.random() < .6:
            query[p["name"]] = value
    return path, query


def fits(r, what):
    assert r.status_code in FINE, (what, r.status_code, r.text[:300])
    if r.status_code != 200:
        detail = r.json()["detail"]
        assert isinstance(detail, str) and 8 < len(detail) < 400 and not INTERNAL.search(detail), (what, detail)
    elif "json" in r.headers["content-type"]:
        json.loads(r.text, parse_constant=lambda c: pytest.fail(f"{what}: {c} is not valid JSON"))


def test_random_values_never_break_an_endpoint(served):
    """The list of endpoints comes from the server itself, so a new one is tested without a change here."""
    rng, seen = random.Random(7), {}
    paths = served.http.get("/api/openapi.json").json()["paths"]
    assert len(paths) >= 30
    costly = re.compile("simulator/{|strategy|title|explain|championship")
    for path, methods in paths.items():
        for method, spec in methods.items():
            if method != "get":
                continue
            for _ in range(1 if not spec.get("parameters") else 9 if costly.search(path) else 30):
                url, query = random_request(path, method, spec, served.races, rng)
                r = served.http.get(url, params=query)
                fits(r, (url, query))
                seen.setdefault(path, set()).add(r.status_code)
    # The test must have reached both sides of most endpoints, or it proves little.
    assert sum(len(v) > 1 for v in seen.values()) > 12 and sum(200 in v for v in seen.values()) > 20, seen


def test_random_bodies_never_break_the_lap_model(synthetic):
    rng = random.Random(3)
    good, odd = (800, 900, 3.2, 1.1, 350), ("x", None, [], {}, True, -1, 0, 1e308, "NaN", 10 ** 30, "9" * 400)
    for _ in range(40):
        body = {k: rng.choice(good if rng.random() < .5 else odd) for k in rng.sample(["mass_kg", "cl_a", "cd_a", "mu", "ice_kw", "era", "strategy", "sensitivities", "unknown"], rng.randint(0, 3))}
        fits(synthetic.http.post("/api/v1/engineering/lap", json=body), body)
    for raw in (b"", b"{", b"[]", b"null", b'"x"', b'{"mass_kg": NaN}', b'{"mass_kg": Infinity}', b"\xff\xfe", b"[" * 60_000, b'{"era":' * 9000, json.dumps(dict(era="2" * 60_000)).encode()):
        for kind in ("application/json", "text/plain", "application/x-www-form-urlencoded"):
            fits(synthetic.http.post("/api/v1/engineering/lap", content=raw, headers={"Content-Type": kind}), (raw[:40], kind))


def test_laps_cars_and_stops_are_judged_by_the_race_itself(served):
    """The right answer for every request is worked out from the race, then compared. No limit may be tighter or looser than that."""
    rng = random.Random(11)
    for race in served.races if len(served.races) < 9 else rng.sample(served.races, 8):
        s, rd = race["season"], race["round"]
        d = served.get(f"/races/{s}/{rd}").json()
        rows, last = d["timeline"]["rows"], d["laps"] - 1
        near = [last, last - 1, last - 2]
        for lap in (*near, last + 1, last + 2, 0, -3, 9999):
            code = rng.choice([*d["codes"], "ZZZ"])
            running = 1 <= lap <= last and code in d["codes"] and d["alive"][lap - 1][d["codes"].index(code)]
            total = rows[lap]["distance"] if 0 <= lap <= last else 0
            stops = rng.choice([[], [lap + 1], [lap], [total], [total - 1], [lap + 1, total - 1]])
            legal = running and all(lap < x < total for x in stops) and all(0 <= x < 10_000 for x in stops)
            r = served.get(f"/simulator/{s}/{rd}", lap=lap, code=code, stops=",".join(map(str, stops)))
            assert (r.status_code == 200) == bool(legal), (race, lap, code, stops, r.status_code, r.text[:200])
            r = served.get("/strategy", season=s, rd=rd, lap=lap, code=code)
            assert r.status_code in ((200, 409, 422) if running else (404, 422)), (race, lap, code, r.text[:200])
            r = served.get(f"/races/{s}/{rd}/explain", lap=lap, code=code, back=10 ** 6)
            assert r.status_code == (409 if s <= 2024 else 200 if running and lap > 1 else r.status_code) and r.status_code in (200, 404, 409, 422)
            if r.status_code == 200:
                assert r.json()["since"] == 1  # reaches back to the start, and no further
        assert served.get(f"/races/{s}/{rd}/laps", codes=",".join(d["codes"])).json().keys() == set(d["codes"])
        assert served.get(f"/races/{s}/{rd}/laps", codes=f"{d['codes'][0]},ZZZ").status_code == 404


def test_seasons_come_from_the_archive(synthetic):
    assert synthetic.get("/races/2025/1").json() == {"detail": "This archive holds only the season 2026."}
    assert synthetic.get("/races/2026/1").status_code == 200 and synthetic.get("/races", season=2023).status_code == 422
    with pytest.raises(checks.InputError, match="from 2023 to 2027"):
        checks.between(2022, (2023, 2027))
    assert checks.between(2027, (2023, 2027)) == 2027  # the next season needs no change in the code


@private
def test_seasons_of_the_real_archive(served):
    if served.races[0]["season"] == 2023:
        assert served.get("/races/2022/1").json() == {"detail": "Choose a season from 2023 to 2026."}
        assert served.get("/circuit/cars/2027/1").status_code == served.get("/simulator/2027/1", lap=1, code="VER").status_code == 422


def test_refusals_are_whole_sentences(synthetic):
    for path, params, text in (("/races/2026/1/explain", dict(code="VER", lap="ten"), "Lap must be a whole number."), ("/races/2026/1/explain", dict(lap=3), "Code is missing."), ("/races/2026/1/laps", dict(codes="ver"), "Driver codes have three capital letters with commas between them, for example VER,NOR."),
                               ("/races/2026/x", {}, "Round must be a whole number."), ("/research", dict(limit=500), "Limit must be 100 or less."), ("/simulator/2026/1", dict(lap=1, code="SAA", stops="a"), "Stops are lap numbers with commas between them, for example 20,45."), ("/races/2026/99", {}, "Round must be 40 or less.")):
        assert synthetic.get(path, **params).json() == {"detail": text}
    r = synthetic.http.post("/api/v1/engineering/lap", json=dict(era="2030"))
    assert r.json() == {"detail": "Era must be '2025' or '2026'."} and synthetic.http.post("/api/v1/engineering/lap", content=b"{", headers={"Content-Type": "application/json"}).json() == {"detail": "The request body is not valid JSON."}


# ---------------------------------------------------------------- the lap stream
def toy(laps=6, cars=4):
    codes, rng = ["AAA", "BBB", "CCC", "DDD"][:cars], np.random.default_rng(1)
    rows = [dict(lap=0, at=None, state="PRE_RACE", distance=laps, laps_to_go=laps, forecast=False)] + [dict(lap=k, at=30. + 80 * k, state="RACING" if k < laps else "FINISHED", distance=laps, laps_to_go=laps - k, forecast=k < laps) for k in range(1, laps + 1)]
    table = lambda: rng.random((laps - 1, cars)).round(3).tolist()
    return dict(season=2026, round=1, race="SYNTHETIC toy", circuit="synthetic", timeline=dict(rows=rows, scheduled=laps), codes=codes, entrants=[dict(code=c, driver=c, constructor="T", driver_number=i, grid=i + 1, team_colour=None) for i, c in enumerate(codes)], order=table(), gap=table(), alive=table(),
                stops=table(), untimed=[[1, "DDD"]], messages=[dict(date=40. * k, message=f"m{k}") for k in range(-2, 2 * laps + 3)], weather=[dict(date=60. * k, rainfall=0) for k in range(-1, 2 * laps)], forecast=dict(model="toy", kind="predicted", **{h: table() for h in live.PREDICTED}))


@pytest.fixture
def small(monkeypatch):
    """The endpoint without a database, for what must be seen from the inside."""
    race, waits = toy(), [0.] * 7
    messages = live.story(race)
    monkeypatch.setattr(checks, "timed_seasons", lambda: (2023, 2026))
    monkeypatch.setattr(live, "script", lambda s, r: (race, messages, [json.dumps(m) for m in messages], waits))
    with TestClient(api.app) as c:
        yield c, messages, waits


def scrambled(race, k, rng):
    """The same race with everything after lap k replaced by nonsense or removed."""
    d, moment = copy.deepcopy(race), race["timeline"]["rows"][k]["at"] or 0
    for name in ("order", "gap", "alive", "stops"):
        d[name][k:] = [rng.permutation(row).tolist() for row in d[name][k:]][:rng.integers(1, 5)]
    if d["forecast"]:
        for h in live.PREDICTED:
            d["forecast"][h][k:] = [[.5] * len(row) for row in d["forecast"][h][k:]]
    d["timeline"]["rows"][k + 1:] = [dict(lap=k + 1, at=moment + 1, state="FINISHED", distance=k + 1, laps_to_go=0, forecast=False)]
    d["messages"] = [m for m in d["messages"] if m["date"] <= moment] + [dict(date=moment + .5, message="FUTURE")]
    d["weather"] = [w for w in d["weather"] if w["date"] <= moment] + [dict(date=moment + .5, rainfall=9)]
    d["untimed"] = [u for u in d["untimed"] if u[0] <= k] + [[k + 1, "FUTURE"]]
    return d


def test_the_stream_never_holds_a_later_lap(served):
    rng = np.random.default_rng(0)
    for race in served.races[:5] if len(served.races) < 9 else [r for r in served.races if r["circuit"] == "monaco"]:
        body = served.get(f"/races/{race['season']}/{race['round']}").json()
        whole = live.story(body)
        assert [m["seq"] for m in whole] == list(range(body["laps"] + 1)) and whole[-1]["type"] == "flag"
        for k in (0, 1, 2, body["laps"] // 2, body["laps"] - 1):
            assert live.story(scrambled(body, k, rng))[:k + 1] == whole[:k + 1], (race, k)
        before = json.dumps(whole[:-1])
        assert "FINISHED" not in before and "CLASSIFIED" not in before and "/result" not in before
        assert not {"position", "points", "status", "results", "classified", "winner", "laps"} & set(whole[-1]) and whole[-1]["result"].endswith("/result")
        first = live.opening(body, whole, 0)
        assert first["archive"] is True and "not live" in first["note"] and first["distance"] == body["timeline"]["at_start"] and "laps" not in first


def test_the_stream_sends_every_lap_once_and_resumes(small):
    client, story, _ = small
    with client.websocket_connect("/api/v1/live/2026/1?speed=10000") as ws:
        got = [ws.receive_json() for _ in range(7)]
        assert ws.receive()["code"] == 1000
    assert got[0]["type"] == "snapshot" and got[1:] == json.loads(json.dumps(story[1:]))
    for last in range(7):  # a connection lost after any message goes on exactly there
        with client.websocket_connect(f"/api/v1/live/2026/1?speed=10000&after={last}") as ws:
            rest = [ws.receive_json() for _ in range(6 - last)]
            assert ws.receive()["code"] == 1000 and rest == got[last + 1:]
    with client.websocket_connect("/api/v1/live/2026/1?lap=4") as ws:
        start = ws.receive_json()
        assert start["type"] == "snapshot" and start["order"] == got[4]["order"] and [m["message"] for m in start["messages"]] == [m["message"] for g in got[:5] for m in g["messages"]]
    assert live.PLACES.taken == 0


def test_a_stream_reader_who_never_reads_is_let_go(monkeypatch):
    """There is no queue to fill: the next message is made only when the last one was taken, and after a time the reader is dropped."""
    class Stuck:
        scope: dict = {"extensions": {}}
        sent, closed = 0, False
        async def accept(self): pass
        async def receive(self): await asyncio.Event().wait()
        async def close(self, *_): self.closed = True
        async def send_text(self, _):
            self.sent += 1
            if self.sent == 3:
                await asyncio.Event().wait()
    race = toy()
    messages = live.story(race)
    monkeypatch.setattr(live, "script", lambda s, r: (race, messages, [json.dumps(m) for m in messages], [0.] * 7))
    monkeypatch.setattr(live, "SLOW", .2)

    async def watch():
        ws, begin = Stuck(), time.monotonic()
        await asyncio.wait_for(live.replay(ws, 2026, 1, None, None, 1.), 5)
        await asyncio.sleep(0)
        assert ws.sent == 3 and .15 < time.monotonic() - begin < 2 and live.PLACES.taken == 0
        assert len(asyncio.all_tasks()) == 1  # nothing keeps running for a reader who left
    asyncio.run(watch())


def test_the_stream_refuses_with_a_reason(small):
    from starlette.testclient import WebSocketDenialResponse
    client, _, waits = small
    for query, status, text in (("lap=7", 422, "from 0 to 6"), ("after=7", 422, "from 0 to 6"), ("lap=1&after=1", 422, "not both"), ("speed=0", 422, "Speed must be 1 or more"), ("speed=nan", 422, "Speed"), ("lap=x", 422, "whole number"), ("lap=-1", 422, "0 or more")):
        with pytest.raises(WebSocketDenialResponse) as e, client.websocket_connect("/api/v1/live/2026/1?" + query):
            pass
        assert e.value.status_code == status and text in e.value.json()["detail"], query
    with pytest.raises(WebSocketDenialResponse) as e, client.websocket_connect("/api/v1/live/1999/1"):
        pass
    assert e.value.json()["detail"] == "Choose a season from 2023 to 2026." and live.PLACES.taken == 0
    waits[1:] = [60.] * 6
    with client.websocket_connect("/api/v1/live/2026/1?speed=1") as ws:
        ws.send_text("hello")
        while (end := ws.receive())["type"] != "websocket.close":
            pass
        assert end["code"] == 1008 and "only sends" in end["reason"]


def connections():
    """Opens a socket without the proxy of this computer. Before version 15 the package knew no proxies."""
    module = pytest.importorskip("websockets.asyncio.client", reason="the server needs the websockets package for this")
    direct = dict(proxy=None) if "proxy" in inspect.signature(module.connect.__init__).parameters else {}
    return functools.partial(module.connect, **direct)


def test_twenty_stream_readers_and_a_broken_line(synthetic):
    """Real sockets. Twenty readers get the same race, half of them lose the line once, some never read, and nothing is left behind."""
    connect = connections()
    url, laps = f"ws://127.0.0.1:{synthetic.port}/api/v1/live/2026/3", 150

    async def read(cut):
        got = []
        while not got or got[-1]["type"] != "flag":
            async with connect(f"{url}?speed=10000" + (f"&after={got[-1]['seq']}" if got else "")) as ws:
                async for m in ws:
                    got.append(json.loads(m))
                    if cut and len(got) == cut:
                        ws.transport.abort()  # the line breaks without a goodbye
                        break
        return got

    async def everybody():
        idle = [await connect(f"{url}?speed=10000", max_queue=1) for _ in range(4)]  # these never read
        begin = time.perf_counter()
        all_of_them = await asyncio.gather(*(read(0 if i % 2 else 5 + 7 * i) for i in range(20)))
        took = time.perf_counter() - begin
        for ws in idle:
            await ws.close()
        return all_of_them, took
    stories, took = asyncio.run(everybody())
    assert [m["seq"] for m in stories[1]] == list(range(laps + 1)) and all(s == stories[1] for s in stories[3::2])
    for s in stories[::2]:  # the message at the break may be sent twice or not at all, but nothing is missing and nothing differs
        assert [m["seq"] for m in s] == list(range(laps + 1)) and s[1:] == stories[1][1:]
    assert took < 60
    end = time.monotonic() + 15
    while synthetic.get("/health").json()["replays_open"] and time.monotonic() < end:
        time.sleep(.2)
    assert synthetic.get("/health").json()["replays_open"] == 0


def test_the_stream_has_a_limit_and_frees_its_places(synthetic):
    connect = connections()
    from websockets.exceptions import InvalidStatus
    url = f"ws://127.0.0.1:{synthetic.port}/api/v1/live/2026/4?speed=1"

    async def fill():
        open_ones = [await connect(url) for _ in range(live.MOST)]
        with pytest.raises(InvalidStatus) as e:
            await connect(url)
        assert e.value.response.status_code == 503 and b"32 replays are open" in e.value.response.body
        assert (await asyncio.to_thread(synthetic.get, "/health")).json()["replays_open"] == live.MOST  # and pages still answer
        await open_ones.pop().close()
        for _ in range(50):
            try:
                open_ones.append(await connect(url))
                break
            except InvalidStatus:
                await asyncio.sleep(.1)
        assert len(open_ones) == live.MOST
        for ws in open_ones:
            ws.transport.abort()
    asyncio.run(fill())
    end = time.monotonic() + 15
    while synthetic.get("/health").json()["replays_open"] and time.monotonic() < end:
        time.sleep(.2)
    assert synthetic.get("/health").json()["replays_open"] == 0


# ---------------------------------------------------------------- limits
def test_the_gate_lets_a_few_in_and_keeps_order():
    async def run():
        gate, order, most = limits.Gate(at_once=2, line=10), [], 0

        async def work(i):
            nonlocal most
            await gate.enter(never)
            most = max(most, gate.running)
            await asyncio.sleep(.01)
            order.append(i)
            gate.leave()
        async def never(): return False
        await asyncio.gather(*(work(i) for i in range(9)))
        assert most == 2 and order == sorted(order) and gate.free == 2 and gate.running == 0 and not gate.waiting
    asyncio.run(run())


def test_the_gate_refuses_a_long_line_and_forgets_who_left():
    async def run():
        gate = limits.Gate(at_once=1, line=2, patience=.5)
        async def never(): return False
        async def left(): return True
        await gate.enter(never)
        with pytest.raises(limits.Busy, match="withdrawn"):
            await gate.enter(left)
        waiting = [asyncio.ensure_future(gate.enter(never)) for _ in range(2)]
        await asyncio.sleep(0)
        with pytest.raises(limits.Busy, match="busy") as e:
            await gate.enter(never)
        assert e.value.status == 503 and e.value.after > 0
        waiting[0].cancel()  # its turn must go to the next one
        await asyncio.sleep(0)
        gate.leave()
        await waiting[1]
        assert gate.running == 1 and not gate.waiting
        with pytest.raises(limits.Busy):  # nobody waits for ever
            await gate.enter(never)
        gate.leave()
        assert gate.free == 1 and gate.running == 0 and not gate.waiting
    asyncio.run(run())


def test_the_budget_counts_seconds_and_not_requests(monkeypatch):
    clock = [0.]
    monkeypatch.setattr(limits.time, "monotonic", lambda: clock[0])
    b = limits.Budget(burst=10, refill=1, keep=3)
    for _ in range(1000):  # a fast replay asks a lot of cheap questions
        b.check("reader")
        b.charge("reader", .005)
    for _ in range(2):
        b.check("script")
        b.charge("script", 6)
    with pytest.raises(limits.Busy) as e:
        b.check("script")
    assert e.value.status == 429 and e.value.after == pytest.approx(3)
    b.check("reader")  # another address is not affected
    clock[0] += 3
    b.check("script")
    for i in range(10):
        b.charge(f"other {i}", 1)
    assert len(b.left) == 3  # the table does not grow with the number of addresses


def test_a_busy_reader_never_meets_the_budget(monkeypatch):
    """Four windows replay 78 laps at two laps a second on a computer five times slower than measured, with a simulation every five seconds on top."""
    clock = [0.]
    monkeypatch.setattr(limits.time, "monotonic", lambda: clock[0])
    b = limits.Budget()
    for lap in range(78):
        for _ in range(4):
            b.check("reader")
            b.charge("reader", .2)
        if lap % 10 == 0:
            b.check("reader")
            b.charge("reader", 10)
        clock[0] += .5


def test_parallel_callers_share_one_calculation():
    calls, start = [], threading.Barrier(8)

    @limits.shared(4)
    def slow(x):
        calls.append(x)
        time.sleep(.1)
        if x < 0:
            raise ValueError("no")
        return x * 2

    def ask(x):
        start.wait()
        try:
            return slow(x)
        except ValueError:
            return "error"
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(ask, [3] * 8)) == [6] * 8 and calls == [3]
        assert list(pool.map(ask, [-1] * 8)) == ["error"] * 8 and calls.count(-1) == 8  # a failure is not remembered
    for x in range(10):
        slow(x)
    assert slow.cache_info().currsize == 4


def test_a_flood_of_simulations_is_bounded_and_pages_stay_fast(synthetic):
    """Sixty different simulations at the same moment. Some are done, the rest are refused at once, and the light pages do not wait."""
    codes = synthetic.get("/races/2026/4").json()["codes"]
    with ThreadPoolExecutor(64) as pool:
        flood = [pool.submit(synthetic.get, "/simulator/2026/4", lap=36 + i % 3, code=codes[i // 3]) for i in range(60)]
        time.sleep(.3)
        times = []
        while not all(f.done() for f in flood):
            begin = time.perf_counter()
            assert synthetic.get("/races").status_code == 200
            times.append(time.perf_counter() - begin)
            time.sleep(.05)
        answers = [f.result() for f in flood]
    status = [r.status_code for r in answers]
    assert set(status) <= {200, 503, 429} and status.count(200) > 3 and 503 in status
    assert all(int(r.headers["retry-after"]) >= 1 and "Try again" in r.json()["detail"] for r in answers if r.status_code != 200)
    assert sorted(times)[int(.95 * len(times))] < 1.5, times
    now = synthetic.get("/health").json()["calculations"]
    assert now["running"] == 0 and now["waiting"] == 0


# ---------------------------------------------------------------- database, network, module
def test_the_server_keeps_one_handle_to_the_database(served):
    """Errors, parallel requests and different pages must not leave a handle or a thread behind."""
    for i in range(40):
        served.get(f"/races/2026/{i % 7 + 1}/before")
        served.get("/races/2026/1/laps", codes="ZZZ")
    with ThreadPoolExecutor(20) as pool:
        list(pool.map(lambda i: served.get(f"/races/2026/{i % 5 + 1}/result"), range(60)))
    threads = lambda: float(re.search(r"^pitwall_threads (\d+)", served.http.get("/metrics").text, re.M)[1])
    before = threads()
    if os.path.exists("/proc"):
        links = [os.readlink(f"/proc/{served.process.pid}/fd/{f}") for f in os.listdir(f"/proc/{served.process.pid}/fd")]
        assert sum(link.endswith("pitwall.duckdb") for link in links) == 1, links
        assert not [link for link in links if link.endswith((".parquet", ".json"))]
    for _ in range(100):
        served.get("/races")
    assert threads() <= before + 1


def test_the_served_module_exists_once(synthetic):
    """`python -m pitwall.api` once kept two copies of the module, each with its own caches."""
    synthetic.get("/races/2026/2")
    synthetic.get("/circuit/cars/2026/2")
    caches = dict(re.findall(r'pitwall_cache_entries\{cache="([^"]+)"\} (\d+)', synthetic.http.get("/metrics").text))
    assert int(caches["api.race_frames"]) >= 1 and not [c for c in caches if "__main__" in c]


def test_numpy_and_torch_give_the_same_chances(toy_race):
    """The server runs the network without PyTorch. Any difference would be a different model."""
    net = predict.GRUNet(hidden=8, epochs=1, seeds=(1, 2), device="cpu").fit([toy_race])
    np.testing.assert_allclose(serving.win(net, toy_race["X"], toy_race["alive"]), net.predict(toy_race)["win"], atol=2e-6)
    b = load_model("race_frozen.pkl")
    rng = np.random.default_rng(0)
    for laps, cars in ((1, 20), (77, 20), (149, 26), (5, 2)):  # any length and any grid
        X, alive = rng.normal(size=(laps, cars, 23)).astype("f4") * 3 + 3, rng.random((laps, cars)) < .8
        alive[:, 0] = True
        d = dict(X=np.abs(X), alive=alive)
        np.testing.assert_allclose(serving.win(b["models"]["GRU"], d["X"], alive), b["models"]["GRU"].predict(d)["win"], atol=2e-6)
        assert (serving.win(b["models"]["RankGap"], d["X"], alive) == b["models"]["RankGap"].predict(d)["win"]).all()


@pytest.fixture
def toy_race(toy):
    from test_platform import race
    return race(toy)


# ---------------------------------------------------------------- logs, numbers, health, errors
def test_every_answer_can_be_found_in_the_log(synthetic):
    r = synthetic.get("/races/2026/1", x='"}\nfake')
    end = time.monotonic() + 5
    while f'"{r.headers["x-request-id"]}"' not in synthetic.text() and time.monotonic() < end:  # written just after the answer is sent
        time.sleep(.05)
    lines = [json.loads(line) for line in synthetic.text().splitlines() if line.strip()]  # every line is one JSON object
    line = next(x for x in lines if x["request"] == r.headers["x-request-id"])
    assert line["path"] == "/api/v1/races/2026/1" and line["status"] == 200 and line["ms"] > 0 and line["method"] == "GET"
    ids = [x["request"] for x in lines if x["message"] == "request"]
    assert len(ids) == len(set(ids))


def test_numbers_are_grouped_by_route_and_add_up(synthetic):
    read = lambda: synthetic.http.get("/metrics").text
    before = read()
    for i in range(30):
        synthetic.http.get(f"/nothing/{i}")
        synthetic.get(f"/races/2026/{i + 6}")
    text = read()
    count = lambda t, **labels: sum(float(v) for k, v in re.findall(r"^pitwall_requests_total\{(.*)\} (\S+)$", t, re.M) if all(f'{a}="{b}"' in k for a, b in labels.items()))
    assert count(text, route="/api/v1/races/{season}/{rd}", status="404") - count(before, route="/api/v1/races/{season}/{rd}", status="404") == 30
    assert "/nothing" not in text and len(text) < 60_000  # paths that somebody makes up do not become entries
    for route in re.findall(r'pitwall_request_seconds_count\{route="([^"]+)"\}', text):
        steps = [int(n) for n in re.findall(rf'pitwall_request_seconds_bucket\{{route="{re.escape(route)}",le="[^"]+"\}} (\d+)', text)]
        assert steps == sorted(steps) and len(steps) == len(ops.STEPS) + 1 and steps[-1] == int(re.search(rf'pitwall_request_seconds_count\{{route="{re.escape(route)}"\}} (\d+)', text)[1])
    assert re.search(r"^pitwall_memory_bytes [\d.e+]+$", text, re.M) and re.search(r'^pitwall_info\{version="[\d.]+"\} 1$', text, re.M)


def test_health_tells_what_is_there(synthetic):
    h = synthetic.get("/health").json()
    assert h["status"] == "ok" and h["seasons"] == [2026, 2026] and h["races"] == 5 and h["checks"] == dict(database=True, forecasts=True, model=True)
    assert h["memory_mb"] > 50 and h["uptime_s"] >= 0 and h["disk_free_gb"] > 0 and set(h["models"]) >= {"race_frozen", "simulator"} and all(m["checksum_ok"] for m in h["models"].values())


def test_an_unexpected_error_tells_the_reader_nothing(monkeypatch, caplog):
    def broken(*_):
        raise KeyError("secret /home/somebody")
    monkeypatch.setattr(api.research, "topics", broken)
    with TestClient(api.app, raise_server_exceptions=False) as c:
        r = c.get("/api/v1/research")
    ident = r.headers["x-request-id"]
    assert r.status_code == 500 and ident in r.json()["detail"] and "secret" not in r.text and "KeyError" not in r.text
    assert "secret /home/somebody" in caplog.text and r.headers["content-security-policy"]  # the log has it, and an error page is as safe as any other


def test_the_app_starts_without_any_private_data(tmp_path):
    """Only the shipped files: no lap times and, here, no history either. It must say what is missing and not start half."""
    if not history.DB.exists():
        with pytest.raises(RuntimeError, match="Database missing"):
            Server(tmp_path)
        return
    shutil.copy(history.DB, tmp_path / "history.duckdb")  # a copy: Windows refuses links to ordinary users
    shutil.copytree(history.H, tmp_path / "history")
    begin = time.monotonic()
    with Server(tmp_path) as s:
        assert time.monotonic() - begin < 20
        assert s.get("/health").json()["status"] == "degraded" and s.get("/history/seasons/1976").status_code == s.get("/cfd").status_code == s.get("/circuit").status_code == 200
        r = s.get("/races/2025/8")
        assert r.status_code == 503 and "licence" in r.json()["detail"] and s.get("/races/2022/8").status_code == 422
        assert s.http.get("/").status_code == 200


def test_a_damaged_database_is_explained(tmp_path, monkeypatch):
    """A half-copied file, or one written by a newer DuckDB, must not turn every page into a server error."""
    (tmp_path / "pitwall.duckdb").write_bytes(b"not a database" * 1000)
    monkeypatch.setattr(api, "DB", tmp_path / "pitwall.duckdb")
    api.archive_seasons.cache_clear()
    with TestClient(api.app) as c:
        r = c.get("/api/v1/races")
        assert r.status_code == 503 and "does not open" in r.json()["detail"] and str(tmp_path) not in r.text
        assert c.get("/api/v1/circuit").status_code == 200
    api.database.cache_clear()
    api.archive_seasons.cache_clear()


def test_http_exceptions_pass_through_the_checks(monkeypatch):
    """Without the history archive, the year cannot be checked. The answer is 503 with a way out, and no server error."""
    def missing():
        raise HTTPException(503, "History is not built. Run: python -m pitwall.history --download")
    monkeypatch.setattr(checks, "history_years", missing)
    with TestClient(api.app) as c:
        r = c.get("/api/v1/history/seasons/1976")
    assert r.status_code == 503 and "History is not built" in r.json()["detail"]
