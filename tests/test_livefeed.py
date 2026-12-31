"""Race day: messages in any order, the forecast after each lap, OpenF1's live access against an imitation, and the changes that pages get.

The race of the first tests is invented and says nothing about accuracy. The comparison with the stored forecasts needs the private archive.
"""
import asyncio
import json
import logging
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse

from pitwall.config import STORE, InputError, load_model
from pitwall.livefeed import hub, openf1, sources
from pitwall.livefeed.race import SHOWN, Event, Race
from pitwall.livefeed.sources import Recorded, arrivals

real = pytest.mark.skipif(not (STORE / "published" / "forecasts.parquet").exists() or (STORE / "SYNTHETIC.txt").exists(), reason="needs the private race data")
ZERO, KEY = 1_800_000_000., 77
iso = lambda t: pd.Timestamp(t, unit="s", tz="UTC").isoformat()


# ---------------------------------------------------------------- an invented race
def told(cars=20, laps=12, retire=None, stop=None, messages=(), absent=()):
    """[(moment, topic, record)]. Car k laps in 90 + 0.1 k seconds. `retire` {car: last lap}, `stop` {car: lap after which it stops}."""
    out, base = [], dict(session_key=KEY, meeting_key=1)
    for n in range(1, cars + 1):
        out.append((ZERO - 3600, "drivers", base | dict(driver_number=n, name_acronym=f"C{n:02}", full_name=f"Car {n}", team_name=f"Team {(n + 1) // 2}", team_colour="aabbcc")))
        out.append((ZERO - 3000, "position", base | dict(driver_number=n, date=iso(ZERO - 3000), position=n)))
        out.append((ZERO - 600, "stints", base | dict(driver_number=n, stint_number=1, lap_start=1, compound="MEDIUM", tyre_age_at_start=0)))
        if n in absent:
            continue
        t = ZERO + .3 * n
        for k in range(1, laps + 1):
            pit = (stop or {}).get(n) == k - 1 and k > 1
            row = base | dict(driver_number=n, lap_number=k, date_start=iso(ZERO if k == 1 else t), is_pit_out_lap=pit)
            out.append((t, "laps", row | dict(lap_duration=None)))
            if pit:
                out.append((t, "stints", base | dict(driver_number=n, stint_number=2, lap_start=k, compound="HARD", tyre_age_at_start=0)))
            for s in range(4, 90, 20):
                out.append((t + s, "intervals", base | dict(driver_number=n, date=iso(t + s), gap_to_leader=.4 * n, interval=.4)))
            if (retire or {}).get(n) == k - 1:
                break
            took = 90 + .1 * n + (20 if pit else 0)
            out.append((t + took, "laps", row | dict(lap_duration=round(took + (.3 * n if k == 1 else 0), 3))))
            t += took
    for at, category, text in [*messages, (90.1 * laps + .4, "Flag", "CHEQUERED FLAG")]:
        out.append((ZERO + at, "race_control", base | dict(date=iso(ZERO + at), category=category, message=text, flag=None)))
    for m in range(-10, laps * 2):
        out.append((ZERO + 60 * m, "weather", base | dict(date=iso(ZERO + 60 * m), air_temperature=20., track_temperature=30., rainfall=0)))
    return sorted(out, key=lambda x: x[0])


def past(cars=22):
    return pd.DataFrame([dict(season=2026, round=r, race="Old", driver_id=f"d{n}", code=f"C{n:02}", constructor_id=f"team_{(n + 1) // 2}", position=n, grid=n) for r in (1, 2) for n in range(1, cars + 1)])


@pytest.fixture(scope="module")
def models():
    return load_model("race_frozen.pkl")


def facts(total=12):
    return dict(session_key=KEY, season=2027, round=1, race="Invented Grand Prix", circuit="nowhere", date=iso(ZERO), total=total)


def follow(race, queue, until=float("inf"), extra=300):
    """Hand the messages over second by second, as the server does."""
    i, clock = 0, ZERO - 4000
    while i < len(queue) and clock < until:
        clock += 1 if clock > ZERO - 20 else 60
        batch = []
        while i < len(queue) and queue[i][0] <= clock:
            batch.append(queue[i][1])
            i += 1
        race.apply(batch, clock)
        while lap := race.due(clock):
            race.snapshot(lap, clock)
    for _ in range(extra if until == float("inf") else 0):
        clock += 1
        while lap := race.due(clock):
            race.snapshot(lap, clock)
    return race


def played(models, seed=1, total=12, faults=False, **what):
    return follow(Race(facts(total), past(), models), arrivals(told(**what), seed, faults))


def same(a, b, upto=99):
    keep = lambda r: {k: {x: y for x, y in v.items() if x != "made_utc"} for k, v in r.laps.items() if k <= upto}
    assert keep(a) == keep(b)


# ---------------------------------------------------------------- the state from messages
@pytest.mark.parametrize("cars", (20, 22))
def test_a_race_is_followed_from_the_grid_to_the_flag(models, cars):
    race = played(models, cars=cars, retire={5: 3}, stop={2: 6}, absent=(20,))
    assert list(race.laps) == list(range(1, 13)) and race.over and race.laps[12]["flag"] and race.laps[12]["forecast"] is None
    lap = race.laps[8]
    assert len(lap["codes"]) == cars - 1 and lap["absent"] == ["C20"] and "C20" not in lap["codes"]
    at = lap["codes"].index("C05")
    assert not lap["running"][at] and lap["forecast"]["win"][at] == 0 and lap["stops"][lap["codes"].index("C02")] == 1
    for head, total in dict(win=1, podium=3, points=10).items():
        assert sum(lap["forecast"][head]) == pytest.approx(total, abs=1e-3)
    row = {r["code"]: r for r in race.board()}
    assert row["C02"]["tyre"] == "HARD" and row["C02"]["age"] == 6 and row["C01"]["age"] == 12 and row["C05"]["now"] == "out" and row["C20"]["now"] == "absent"


@pytest.mark.parametrize("seed", range(3))
def test_order_of_arrival_and_repeats_change_nothing(models, seed):
    rng, whole = random.Random(seed), played(models, laps=6, total=6)
    queue = [(at, Event(t, d, i)) for i, (at, t, d) in enumerate(told(laps=6), 1)]
    mixed = sorted(((at + rng.uniform(0, 9.5), e) for at, e in queue + rng.sample(queue, 200)), key=lambda x: x[0])
    race = follow(Race(facts(6), past(), models), mixed)
    same(whole, race)
    assert race.count["repeated"] > 100 and race.count["overtaken"] + race.count["repeated"] >= 200


def test_a_corrected_lap_time_counts_and_an_old_message_does_not():
    race, d = Race(facts(), None, None), dict(session_key=KEY, meeting_key=1, driver_number=1, lap_number=1, date_start=iso(ZERO))
    assert race.take(Event("laps", d | dict(lap_duration=91.), 5), ZERO + 100) == "new" and race.first(1) == ZERO + 91
    assert race.take(Event("laps", d | dict(lap_duration=90.), 9), ZERO + 100) == "corrected" and race.first(1) == ZERO + 90
    assert race.take(Event("laps", d | dict(lap_duration=95.), 7), ZERO + 100) == "overtaken" and race.first(1) == ZERO + 90
    assert race.take(Event("laps", d | dict(lap_duration=90.), 9), ZERO + 100) == "repeated"
    # The start of the next lap ends this one, also when its own time never comes.
    assert race.take(Event("laps", d | dict(lap_number=2, date_start=iso(ZERO + 89)), 11), ZERO + 100) == "new" and race.first(1) == ZERO + 89


def test_bad_messages_are_refused_and_do_no_harm():
    race, d = Race(facts(), None, None), dict(session_key=KEY, meeting_key=1, driver_number=1, lap_number=1, date_start=iso(ZERO), lap_duration=90.)
    for bad in (d | dict(session_key=1), d | dict(driver_number="1"), d | dict(date_start="yesterday"), d | dict(date_start=iso(ZERO + 9999)), {}, d | dict(lap_duration="fast")):
        assert race.take(Event("laps", bad, 1), ZERO + 100) == "refused"
    assert race.take(Event("car_data", d, 1), ZERO) == "other" and not race.rows["laps"] and race.newest == -np.inf
    race.take(Event("laps", d | dict(lap_duration=3.), 2), ZERO + 100)  # impossible, so it is dropped as in the archive
    assert race.first(1) is None


def test_red_flag_safety_car_and_restart(models):
    messages = [(200, "SafetyCar", "SAFETY CAR DEPLOYED"), (300, "SafetyCar", "SAFETY CAR IN THIS LAP"), (500, "Other", "RED FLAG - RACE SUSPENDED"), (501, "SessionStatus", "SESSION ABORTED"), (700, "SessionStatus", "SESSION STARTED")]
    queue = arrivals(told(messages=messages))
    seen = lambda at: follow(Race(facts(), past(), models), queue, until=ZERO + at).situation(ZERO + at)[0]
    assert [seen(t) for t in (-100, 60, 260, 330, 510, 760)] == ["PRE_RACE", "RACING", "SAFETY_CAR", "RACING", "SUSPENDED", "RACING"]


def test_a_substitute_and_a_number_that_nobody_announced(models):
    rows = [(at, t, d) for at, t, d in told(laps=4) if not (t == "drivers" and d["driver_number"] == 7)]
    rows = [(at, t, d | dict(name_acronym="NEW") if t == "drivers" and d["driver_number"] == 3 else d) for at, t, d in rows]
    lap = follow(Race(facts(4), past(), models), arrivals(rows)).laps[3]
    assert {"NEW", "#7"} <= set(lap["codes"]) and "C03" not in lap["codes"] and sum(lap["forecast"]["win"]) == pytest.approx(1, abs=1e-3)


def test_without_a_distance_or_an_archive_there_is_no_forecast_and_the_rest_works(models):
    race = played(models, laps=5, total=None)
    assert race.over and list(race.laps) == [1, 2, 3, 4, 5] and all(r["forecast"] is None for r in race.laps.values()) and "not known" in race.why_no_forecast()
    assert race.laps[3]["distance"] is None and race.situation(ZERO + 330)[1:] == (3, None)
    bare = follow(Race(facts(5), None, None), arrivals(told(laps=5)))
    assert list(bare.laps) == [1, 2, 3, 4, 5] and "missing" in bare.why_no_forecast()


def test_a_race_that_ends_early_ends_at_the_chequered_flag(models):
    race = played(models, laps=9, total=12)
    assert race.over and max(race.laps) == 9 and race.laps[9]["forecast"] is None and race.laps[8]["laps_to_go"] == 4


# ---------------------------------------------------------------- nothing after the cut
def test_messages_after_the_cut_change_no_forecast(models):
    """The same race with another future: every message after the cut of lap 6 is changed, and some of them are already here when the forecast is made."""
    whole, rows = played(models), told()
    cut = whole.laps[6]["cut_utc"]
    other = [(at, t, d if at <= cut or t != "laps" or d["lap_duration"] is None else d | dict(lap_duration=d["lap_duration"] + 25)) for at, t, d in rows]
    other = [(at, t, d | dict(is_pit_out_lap=True) if at > cut and t == "laps" else d) for at, t, d in other]
    same(whole, follow(Race(facts(), past(), models), arrivals(other)), upto=6)
    early = Race(facts(), past(), models)  # everything at once, long after the race
    early.apply([e for _, e in arrivals(rows)], ZERO + 9000)
    while lap := early.due(ZERO + 9000):
        early.snapshot(lap, ZERO + 9000)
    same(whole, early)


def test_a_forecast_is_never_changed_and_late_messages_are_counted(models):
    race = played(models, laps=6, total=6)
    before = json.dumps(race.laps)
    row = race.rows["laps"][1, 3][1]
    assert race.take(Event("laps", row | dict(lap_duration=80.), 10 ** 6), ZERO + 700) == "too late for a forecast" and json.dumps(race.laps) == before


def test_a_forecast_waits_for_late_messages_and_for_a_silent_feed(models):
    race = Race(facts(), past(), models)
    race.apply([Event(t, d, i) for i, (at, t, d) in enumerate(told(), 1) if at < ZERO + 95], ZERO + 95)
    end = race.first(1)
    assert end == pytest.approx(ZERO + 90.1 + .3, abs=.31)
    assert race.due(end + 39) is None and race.due(end + 41) is None  # nothing was heard after the cut, so messages may be missing
    assert race.due(end + 30 + 75) == 1 and race.snapshot(1, end + 105)["quiet"]
    race.apply([Event("weather", dict(session_key=KEY, meeting_key=1, date=iso(end + 31)), 10 ** 6)], end + 41)
    assert race.freshness(end + 41)["data"] == "fresh" and race.freshness(end + 80)["data"] == "late" and race.freshness(end + 200)["data"] == "stale"


# ---------------------------------------------------------------- the archive through the live path
# Las Vegas 2026: the feed shows no sign of LAW before lap 3. Australia 2025: HAD left the road on the formation lap, and the official result counts him as a starter.
EXCEPT = {(2026, 21): (1, 2), (2025, 1): range(1, 99)}


def replayed(models, season, rd, faults=False, stopping=None):
    """An archived race through the live path, second by second in race time."""
    from pitwall import api
    from pitwall.livefeed.sources import happened, names
    f, before = names(api.query, season, rd)
    assert not ((before.season == season) & (before["round"] >= rd)).any()
    race = Race(f, before, models, stopping)
    queue, i, clock = arrivals(happened(api.query, f["session_key"]), faults=faults), 0, 0.
    while not race.over:
        clock = clock + 1 if race.lights else queue[i][0]
        batch = []
        while i < len(queue) and queue[i][0] <= clock:
            batch.append(queue[i][1])
            i += 1
        race.apply(batch, clock)
        while lap := race.due(clock):
            race.snapshot(lap, clock)
    return race


def published(season, rd):
    return pd.read_parquet(STORE / "published" / "forecasts.parquet").query("season == @season and round == @rd")


@real
@pytest.mark.parametrize(("season", "rd"), [(2025, 8), (2025, 13), (2025, 11), (2026, 6), (2026, 16), (2026, 2), (2026, 21)])
def test_a_recorded_race_gives_the_stored_forecasts(models, season, rd):
    from pitwall import api
    race, stored = replayed(models, season, rd), published(season, rd)
    assert [k for k, r in race.laps.items() if r["forecast"]] == sorted(stored.lap.unique())
    rows = api.race_frames(season, rd)["timeline"]["rows"]
    for lap, x in stored.groupby("lap"):
        n = race.laps[lap]
        assert (n["state"], n["distance"], n["laps_to_go"]) == (rows[lap]["state"], rows[lap]["distance"], rows[lap]["laps_to_go"])
        assert n["made_utc"] - n["cut_utc"] < 76
        if lap in EXCEPT.get((season, rd), ()):
            continue
        assert x.code.tolist() == n["codes"] and x.alive.tolist() == n["running"] and x.order.tolist() == n["order"]
        for c in SHOWN:
            np.testing.assert_allclose(n["forecast"][c], x[c], rtol=0, atol=.02 if c == "position" else 2.1e-5, err_msg=f"{c} lap {lap}")


# ---------------------------------------------------------------- pages: numbered changes, a break, a restart
@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setattr(hub, "folder", lambda: tmp_path / "live")
    monkeypatch.setattr(openf1, "LOCAL", tmp_path)
    monkeypatch.setattr(Recorded, "of", classmethod(lambda cls, ask, season, rd, *more: cls(facts(), past(), told(), *more)))
    app = FastAPI()
    app.include_router(hub.router)
    return lambda: TestClient(app)


def hear(ws, picture=None, until=lambda p: p["seq"] >= 5):
    """What the page does with the messages, in Python."""
    while picture is None or not until(picture):
        m = ws.receive_json()
        if m["type"] == "snapshot":
            picture = m
        elif m["type"] == "change":
            assert m["seq"] == picture["seq"] + 1
            picture = merge(picture, m)
    return picture


def merge(p, c):
    p = p | {k: c[k] for k in ("feed", "race", "now", "weather", "seq") if k in c}
    if "board" in c:
        by = {r["code"]: r for r in [*p["board"], *c["board"]]}
        p["board"] = [by[k] for k in c["line"]]
    if "control" in c:
        p["control"] = c["control"] if c.get("control_again") else [*p["control"], *c["control"]]
    if "laps" in c:
        p["laps"] = [*p["laps"], *c["laps"]]
    return p


START = dict(source="recorded", season=2027, round=1, speed=200)


def test_a_reader_that_comes_back_misses_nothing(web):
    with web() as c:
        assert c.post("/api/v1/raceday", json=START).status_code == 200
        with c.websocket_connect("/api/v1/raceday/stream") as ws:
            p = hear(ws)
            assert p["source"]["recording"] and p["source"]["name"] == "recorded" and p["source"]["label"].startswith("Recording")
        time.sleep(1.5)
        with c.websocket_connect(f"/api/v1/raceday/stream?stream={p['stream']}&after={p['seq']}") as ws:
            first = ws.receive_json()
            assert first["type"] == "change" and first["seq"] == p["seq"] + 1
            p = hear(ws, merge(p, first), lambda p: p.get("now", {}).get("over") and p["feed"]["state"] == "over")
        assert [r["lap"] for r in p["laps"]] == list(range(1, 13))
        with c.websocket_connect("/api/v1/raceday/stream") as ws:  # a new reader sees exactly what the old one put together
            q = hear(ws, None, lambda p: True)
        assert {k: p[k] for k in ("feed", "race", "now", "board", "control", "laps", "weather")} == {k: q[k] for k in ("feed", "race", "now", "board", "control", "laps", "weather")}
        for query in ("stream=other&after=3", f"stream={p['stream']}&after=999999"):
            with c.websocket_connect("/api/v1/raceday/stream?" + query) as ws:
                assert ws.receive_json()["type"] == "snapshot"
        assert c.post("/api/v1/raceday/stop").json()["running"] is None
        with c.websocket_connect("/api/v1/raceday/stream") as ws:
            assert ws.receive_json()["type"] == "none"


def test_a_server_that_starts_again_goes_on_and_keeps_its_forecasts(web, tmp_path):
    with web() as c:
        c.post("/api/v1/raceday", json=START | dict(faults=True))
        with c.websocket_connect("/api/v1/raceday/stream") as ws:
            p = hear(ws, None, lambda p: len(p["laps"]) >= 3)
    file = next((tmp_path / "live").glob("*.jsonl"))
    kept = file.read_text().splitlines()
    marked = json.loads(kept[1])
    marked["forecast"]["win"][0] = .12345  # so that a forecast made again would be noticed
    file.write_text("\n".join([kept[0], json.dumps(marked), *kept[2:]]) + '\n{"lap": 9, "half')
    with web() as c:
        now = c.get("/api/v1/raceday").json()["running"]
        assert now["race"]["race"] == "Invented Grand Prix" and now["stream"] != p["stream"]
        with c.websocket_connect(f"/api/v1/raceday/stream?stream={p['stream']}&after={p['seq']}") as ws:
            q = hear(ws, None, lambda q: q.get("now", {}).get("over"))
        assert [r["lap"] for r in q["laps"]] == list(range(1, 13)) and q["laps"][1]["forecast"]["win"][0] == .12345
        c.post("/api/v1/raceday/stop")
    assert not (tmp_path / "live" / "now.json").exists()
    with web() as c:
        assert c.get("/api/v1/raceday").json()["running"] is None


def test_readers_are_limited_and_let_go(web, monkeypatch):
    monkeypatch.setattr(hub, "MOST", 2)
    with web() as c:
        with c.websocket_connect("/api/v1/raceday/stream"), c.websocket_connect("/api/v1/raceday/stream"):
            with pytest.raises(WebSocketDenialResponse) as e, c.websocket_connect("/api/v1/raceday/stream"):
                pass
            assert e.value.status_code == 503 and "limit" in e.value.json()["detail"]
        end = time.monotonic() + 5
        while hub.STAGE.readers and time.monotonic() < end:
            time.sleep(.05)
        assert hub.STAGE.readers == 0


def test_only_this_computer_starts_and_stops(web):
    with web() as c:
        far = TestClient(c.app, client=("192.168.1.20", 5000))
        assert far.post("/api/v1/raceday", json=START).status_code == 403 and far.post("/api/v1/raceday/stop").status_code == 403
        for bad in (START | dict(speed=0), START | dict(speed=1e9), START | dict(source="somewhere"), START | dict(url="http://x")):
            assert c.post("/api/v1/raceday", json=bad).status_code == 422
        assert c.get("/api/v1/raceday").json()["running"] is None


# ---------------------------------------------------------------- OpenF1's live access, imitated on this computer
NAME, WORD = "owner@example.test", "invented-word-for-the-test"


class Imitation:
    """Token, API and broker with an invented race. It speaks the forms that the documentation describes, and no more is known about the real one."""

    def __init__(self):
        self.tokens, self.asked, self.log, self.number, self.sockets, self.refuse = [], [], [], 0, set(), False
        self.rows = {t: {} for t in ("drivers", "laps", "stints", "pit", "position", "intervals", "race_control", "weather")}
        me, self.start = self, time.time()

        class Web(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def answer(self, status, body, **headers):
                raw = json.dumps(body).encode()
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                form = self.rfile.read(int(self.headers["Content-Length"])).decode()
                if self.path != "/token" or me.refuse or form != f"username={NAME.replace('@', '%40')}&password={WORD}":
                    return self.answer(401, dict(detail="no: " + form))
                me.tokens.append(f"token-{len(me.tokens)}")
                self.answer(200, dict(access_token=me.tokens[-1], token_type="bearer", expires_in="3600"))  # noqa: S106 - invented

            def do_GET(self):
                me.asked.append(self.path)
                if self.headers.get("Authorization") != f"Bearer {me.tokens[-1] if me.tokens else ''}":
                    return self.answer(401, dict(detail="no"))
                topic = self.path.split("/v1/")[1].split("?")[0]
                if topic == "sessions":
                    return self.answer(200, [dict(session_key=KEY, session_name="Race", year=2027, location="Nowhere", circuit_key=-5, date_start=iso(me.start), date_end=iso(me.start + 7200), is_cancelled=False)])
                self.answer(200, list(me.rows[topic].values()))
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Web)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.api = f"http://127.0.0.1:{self.http.server_port}"

    async def broker(self, ws):
        buffer = bytearray()
        try:
            async for raw in ws:
                buffer.extend(raw)
                for head, body in openf1.unpack(buffer):
                    if head >> 4 == 1:
                        ok = body.endswith(openf1.text(self.tokens[-1]))
                        await ws.send(openf1.packet(0x20, bytes([0, 0 if ok else 5])))
                    elif head >> 4 == 8:
                        await ws.send(openf1.packet(0x90, body[:2] + b"\0" * 8))
                        self.sockets.add(ws)
        finally:
            self.sockets.discard(ws)

    async def say(self, topic, d, heard=True):
        """Store a record and send it to whoever listens, cut into pieces that do not fit the packets."""
        from pitwall.livefeed.race import key
        self.number += 1
        self.rows[topic][key(topic, d)] = d
        raw = openf1.packet(0x30, openf1.text("v1/" + topic) + json.dumps(d | dict(_id=self.number, _key="x")).encode())
        for ws in list(self.sockets) if heard else ():
            await ws.send(raw[:7])
            await ws.send(raw[7:])


def quick(service, port, folder):
    return openf1.OpenF1(lambda s: (facts(None) | dict(until=time.time() + 60), past()), folder, service.api, f"ws://127.0.0.1:{port}/mqtt", openf1.Limit(((1000, 1),), "test"), pauses=(.05,))


async def until(what, seconds=8):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "it took too long"
        await asyncio.sleep(.02)


def test_the_live_feed_with_a_broken_connection(tmp_path, caplog):
    from websockets.asyncio.server import serve
    caplog.set_level(logging.DEBUG)
    (tmp_path / "openf1.json").write_text(json.dumps(dict(username=NAME, password=WORD, laps=50)))
    lap = lambda k, **more: dict(session_key=KEY, meeting_key=1, driver_number=4, lap_number=k, date_start=iso(ZERO + 90 * k), **more)

    async def main():
        service = Imitation()
        async with serve(service.broker, "127.0.0.1", 0, subprotocols=["mqtt"]) as server:
            await service.say("laps", lap(1, lap_duration=90.))  # before anybody listened
            feed = quick(service, server.sockets[0].getsockname()[1], tmp_path)
            got = []
            await until(lambda: feed.state == "connected")
            assert feed.steady and feed.facts["total"] == 50
            await service.say("laps", lap(2, lap_duration=None))
            await service.say("laps", lap(2, lap_duration=90.) | dict(session_key=5))  # another session
            await until(lambda: feed.inbox.qsize() >= 2)
            got += await feed.next(0)
            assert [(e.topic, e.data["lap_number"], e.id) for e in got] == [("laps", 1, 0), ("laps", 2, 2)] and "_id" not in got[1].data
            for ws in list(service.sockets):
                await ws.close()
            await until(lambda: feed.state == "lost")
            assert not feed.steady and "tries again" in feed.why
            await service.say("laps", lap(2, lap_duration=90.5), heard=False)  # sent while nobody listened
            await until(lambda: feed.state == "connected")
            race = Race(facts(), None, None)
            race.apply(got + await feed.next(0), ZERO + 400)
            assert race.rows["laps"][4, 2][1]["lap_duration"] == 90.5 and feed.reconnects == 1 and len(service.tokens) == 1
            text = repr(feed.why) + repr(vars(feed)) + repr(openf1.login(tmp_path))
            await feed.close()
            assert WORD not in text and NAME not in text
            assert not any(WORD in a or "token-" in a for a in service.asked)
        service.http.shutdown()
    asyncio.run(main())
    assert WORD not in caplog.text and NAME not in caplog.text and "token-0" not in caplog.text


def test_a_refused_account_is_asked_once_and_told_plainly(tmp_path, caplog):
    (tmp_path / "openf1.json").write_text(json.dumps(dict(username=NAME, password=WORD)))

    async def main():
        service = Imitation()
        service.refuse = True
        feed = quick(service, 9, tmp_path)
        await until(lambda: feed.state == "refused")
        assert "did not accept the user name and password" in feed.why and WORD not in feed.why and NAME not in feed.why
        await feed.close()
        service.http.shutdown()
    asyncio.run(main())
    assert WORD not in caplog.text


def test_live_access_is_off_without_a_good_file(web, tmp_path):
    with web() as c:
        said = c.get("/api/v1/raceday").json()["sources"]["openf1"]
        assert not said["ready"] and "no file local/openf1.json" in said["why"]
        r = c.post("/api/v1/raceday", json=dict(source="openf1"))
        assert r.status_code == 409 and r.json()["detail"] == openf1.OFF
        for text in ("not json " + WORD, "[]", '{"username": "a"}', json.dumps(dict(username="a", password=""))):
            (tmp_path / "openf1.json").write_text(text)
            r = c.post("/api/v1/raceday", json=dict(source="openf1"))
            assert r.status_code == 409 and r.json()["detail"] == openf1.UNREAD
    with pytest.raises(InputError):
        openf1.login(tmp_path)


def test_secrets_never_leave_over_an_open_line():
    with pytest.raises(openf1.Refused):
        openf1.ask("http://api.openf1.org/token", form=b"x")
    assert openf1.API == "https://api.openf1.org" and openf1.STREAM.startswith("wss://mqtt.openf1.org:")

    class Elsewhere(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "http://localhost:1/other")
            self.end_headers()
    s = ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    with pytest.raises(ConnectionError, match="302"):  # it does not follow, so the token stays here
        openf1.ask(f"http://127.0.0.1:{s.server_port}/v1/laps", "token")
    s.shutdown()


def test_packets_survive_any_cut():
    whole = b"".join(openf1.packet(0x30, openf1.text("v1/laps") + b"x" * n) for n in (0, 1, 120, 130, 20_000))
    for size in (1, 7, 1000):
        buffer, out = bytearray(), []
        for i in range(0, len(whole), size):
            buffer += whole[i:i + size]
            out += openf1.unpack(buffer)
        assert [len(openf1.published(*p)[1]) for p in out] == [0, 1, 120, 130, 20_000] and not buffer
    with pytest.raises(ConnectionError):
        openf1.unpack(bytearray(b"\x30\xff\xff\xff\xff\xff"))


def test_the_recording_loses_messages_while_it_is_cut_and_fetches_them_after():
    r = Recorded(facts(), past(), told(), 1., 0, True, begun=0.)
    a, b = r.breaks[1]
    before = r.take(a - .001)
    assert r.steady and before
    assert not r.take(a + 60) and r.state == "lost" and not r.steady
    after = r.take(b + 1)
    assert r.steady and len({(e.topic, sources.key(e.topic, e.data)) for e in after}) == len(after) > 10


# ---------------------------------------------------------------- all 47 races, about five minutes: PYTHONPATH=. python tests/test_livefeed.py [--faults] [2025/8 ...]
def audit(args):
    from pitwall.features import dataset
    from pitwall.pits import PitModel
    files, faults = load_model("race_frozen.pkl"), "--faults" in args
    pit = PitModel().fit([d for d in dataset() if d["season"] <= 2024])  # as in publish.py. It is not on file, so the app shows no pit chance
    races = [tuple(map(int, a.split("/"))) for a in args if "/" in a] or list(pd.read_parquet(STORE / "published" / "forecasts.parquet").query("season >= 2025").groupby(["season", "round"]).groups)
    columns, total, equal = (*SHOWN, "pit"), 0, 0
    for season, rd in races:
        race, stored, worst, bad, wait = replayed(files, season, rd, faults, pit), published(season, rd), dict.fromkeys(columns, 0.), [], 0.
        assert [k for k, r in race.laps.items() if r["forecast"]] == sorted(stored.lap.unique())
        for lap, x in stored.groupby("lap"):
            n, x = race.laps[lap], x.set_index("code")
            y = pd.DataFrame(dict(n["forecast"], alive=n["running"], order=n["order"]), index=n["codes"])
            both, gap = x.index.intersection(y.index), {}
            for c in columns:
                gap[c] = float((x.loc[both, c] - y.loc[both, c]).abs()[x.alive[both] | (c != "position")].max())
                worst[c] = max(worst[c], gap[c])
            fine = len(both) == len(x) == len(y) and (x.alive[both] == y.alive[both]).all() and (x.order[both] == y.order[both]).all() and all(v <= (.02 if c == "position" else 2.1e-5) for c, v in gap.items())
            total, equal, wait = total + 1, equal + fine, max(wait, n["made_utc"] - n["cut_utc"])
            bad += [] if fine else [lap]
        print(season, rd, f"{len(stored.lap.unique())} laps, different: {bad or 'none'}, largest", {c: round(v, 5) for c, v in worst.items()}, f"longest wait {wait:.0f} s", dict(race.count), flush=True)
    print(f"{len(races)} races, {total} laps, {equal} equal")


if __name__ == "__main__":
    import sys
    audit(sys.argv[1:])


def test_a_name_cannot_lead_out_of_its_folder(tmp_path):
    from pitwall.config import InputError, inside
    assert inside(tmp_path, "2027-01") == tmp_path / "2027-01"
    for name in ("../x", "a/../../x", "/etc/passwd", "", "."):
        with pytest.raises(InputError):
            inside(tmp_path, name)
