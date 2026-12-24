"""SYNTHETIC OpenF1 and Jolpica answers from a port on this computer, to test the collector. Every value is made up and nothing here is a download.

python tests/fake_provider.py 8771       serve until stopped, then in another window
set PITWALL_TEST_SERVER=http://127.0.0.1:8771 and PITWALL_LOCAL=<an empty folder>, and run python -m pitwall.collector --run --yes

The season is 2025: Grands Prix, a practice and a qualifying session, and one cancelled race. The sample rates are those of the real feed, 3.75 and 3.9 a second.
"""
import gzip
import json
import socket
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlsplit

import numpy as np

STEPS = dict(car_data=(.2, .24, .24, .28, .24, .2, .4, .24, .24, .39), location=(.22, .24, .22, .3, .24, .2, .42, .24, .24, .24))  # seconds between samples, as in the recorded five minutes
LENGTH = 3337.  # metres


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


class World:
    """One made-up season. Race n has session key 9000 + n. The last car of every race retires, car 2 lacks lap 3 in OpenF1 and has it in Jolpica."""

    def __init__(self, laps=6, cars=4, races=2, seconds=62., retire=True, start="2025-03-02T13:00:00+00:00", hole=True):
        self.n, self.cars, self.races, self.pace, self.retire, self.hole = laps, cars, races, seconds, retire, hole
        self.zero = datetime.fromisoformat(start).timestamp()
        self.dropouts = []   # (car, from, to) in seconds after lights out: no samples at all
        self.dead = set()    # (car, channel): the sensor sends a value outside its range
        self.empty = set()   # (endpoint, session): the provider has nothing
        self.times = {rd: self.make(rd) for rd in range(1, races + 1)}

    def lights(self, rd):
        return self.zero + 7 * 86400 * (rd - 1) + 180.4  # the formation lap starts on the hour

    def make(self, rd):
        """[car][lap] = (start, seconds, out lap). Seconds is None for the lap a car never finished."""
        out = {}
        for c in range(1, self.cars + 1):
            t, rows, stop = self.lights(rd) - .5, [], max(1, self.n // 3) + c % 2
            for k in range(1, self.n + 1):
                d = round(self.pace + .3 * c + .2 * np.sin(k * c) + (6 if k == 1 else 0) + (20 if k == stop + 1 else 0), 3)
                if self.retire and c == self.cars and k == self.n // 2 + 1:
                    rows.append((t, None, False))
                    break
                rows.append((t, d, k == stop + 1))
                t += d
            out[c] = rows
        return out

    def finish(self, rd):
        return min(r[-1][0] + r[-1][1] for r in self.times[rd].values() if len(r) == self.n and r[-1][1])

    def order(self, rd):
        done = lambda c: sum(r[1] is not None for r in self.times[rd][c])
        end = lambda c: next(a + d for a, d, _ in reversed(self.times[rd][c]) if d)
        return sorted(self.times[rd], key=lambda c: (-done(c), end(c)))

    # ------------------------------------------------ OpenF1
    def sessions(self, year):
        if year != 2025:
            return []
        rows = []
        for rd in range(1, self.races + 2):
            day = self.zero + 7 * 86400 * (rd - 1)
            for name, kind, key, at in (("Practice 1", "Practice", 8000 + rd, day - 2 * 86400), ("Qualifying", "Qualifying", 8500 + rd, day - 86400), ("Race", "Race", 9000 + rd, day)):
                rows.append(dict(session_key=key, session_type=kind, session_name=name, date_start=iso(at), date_end=iso(at + (7200 if kind == "Race" else 3600)), meeting_key=100 + rd, circuit_key=1, circuit_short_name="Nowhere",
                                 country_key=1, country_code="SYN", country_name="Synthetic", location="Nowhere", gmt_offset="00:00:00", year=2025, is_cancelled=rd > self.races))
        return rows

    def race(self, key):
        return key - 9000 if 9001 <= key <= 9000 + self.races else None

    def laps(self, key):
        rd = self.race(key)
        rows = []
        for c, laps in (self.times[rd] if rd else self.times[1]).items():
            for k, (t, d, out) in enumerate(laps, 1):
                if self.hole and rd == 1 and c == 2 and k == 3:
                    continue
                s = [None] * 3 if d is None else [round(d * .3, 3), round(d * .4, 3), round(d - round(d * .3, 3) - round(d * .4, 3), 3)]
                rows.append(dict(meeting_key=100, session_key=key, driver_number=c, lap_number=k, date_start=iso(t), duration_sector_1=s[0], duration_sector_2=s[1], duration_sector_3=s[2], i1_speed=280, i2_speed=270, is_pit_out_lap=out,
                                 lap_duration=d, segments_sector_1=[2048, 2049], segments_sector_2=[2048], segments_sector_3=[2048], st_speed=300))
        return rows

    def stints(self, key):
        rows = []
        for c, laps in self.times[self.race(key) or 1].items():
            out = next((k for k, x in enumerate(laps, 1) if x[2]), None)
            for n, (a, b) in enumerate([(1, out - 1), (out, len(laps))] if out else [(1, len(laps))], 1):
                rows.append(dict(meeting_key=100, session_key=key, stint_number=n, driver_number=c, lap_start=a, lap_end=b, compound=("MEDIUM", "HARD")[n - 1], tyre_age_at_start=0))
        return rows

    def pit(self, key):
        return [dict(date=iso(t + 1), session_key=key, pit_duration=20., meeting_key=100, driver_number=c, lap_number=k, lane_duration=20., stop_duration=2.5)
                for c, laps in self.times[self.race(key) or 1].items() for k, (t, _, out) in enumerate(laps) if out]

    def weather(self, key):
        rd = self.race(key) or 1
        return [dict(date=iso(t), session_key=key, rainfall=0, pressure=1000., wind_speed=1., humidity=50., wind_direction=90, meeting_key=100, track_temperature=30., air_temperature=20.) for t in np.arange(self.lights(rd) - 600, self.finish(rd) + 300, 60)]

    def race_control(self, key):
        rd = self.race(key) or 1
        row = lambda t, category, text, flag=None: dict(meeting_key=100, session_key=key, date=iso(t), driver_number=None, lap_number=1, category=category, flag=flag, scope=None, sector=None, qualifying_phase=None, message=text)
        return [row(self.lights(rd), "SessionStatus", "SESSION STARTED"), row(self.finish(rd), "Flag", "CHEQUERED FLAG", "CHEQUERED")]

    def position(self, key):
        return [dict(date=iso(self.lights(self.race(key) or 1)), session_key=key, meeting_key=100, driver_number=c, position=c) for c in range(1, self.cars + 1)]

    def drivers(self, key):
        return [dict(meeting_key=100, session_key=key, driver_number=c, broadcast_name=f"S {c}", full_name=f"Synthetic {c}", name_acronym=self.code(c), team_name=f"Team {(c - 1) // 2 + 1}", team_colour="888888", first_name="Synthetic",
                     last_name=str(c), headshot_url=None, country_code=None) for c in range(1, self.cars + 1)]

    def intervals(self, key):
        rd = self.race(key) or 1
        return [dict(date=iso(t + .1 * c), session_key=key, driver_number=c, gap_to_leader="+1 LAP" if c == 3 else float(c - 1), interval=1., meeting_key=100) for t in np.arange(self.lights(rd) - 60, self.finish(rd), 4) for c in range(1, self.cars + 1)]

    # ------------------------------------------------ high-rate data
    def samples(self, endpoint, key, car, low, high):
        """Every car has the same time stamps, like in the real feed. A car stands before the start, slows down after the flag and is silent some minutes after it stopped."""
        laps = self.times[self.race(key) or 1][car]
        lights = self.lights(self.race(key) or 1)
        step = np.array(STEPS[endpoint])
        turn, edge = step.sum(), np.cumsum(step) - step[0]
        first = lights - 3600
        blocks = np.arange(np.floor((low - first) / turn), np.ceil((high - first) / turn) + 1)
        t = (first + blocks[:, None] * turn + edge).ravel()
        starts = np.array([a for a, _, _ in laps])
        last_start, last_length, _ = laps[-1]
        end = last_start + (last_length or .4 * self.pace)  # a retired car stops after 40% of its last lap
        t = t[(t >= low) & (t <= high) & (t <= end + 180)]
        for c, a, b in self.dropouts:
            if c == car:
                t = t[(t < lights + a) | (t > lights + b)]
        k = np.clip(np.searchsorted(starts, t, "right") - 1, 0, len(starts) - 1)
        length = np.array([d or self.pace for _, d, _ in laps])[k]
        phase = np.clip((np.minimum(t, end) - starts[k]) / length, 0, 1)
        way = phase + .4 / (4 * np.pi) * (1 - np.cos(4 * np.pi * phase))  # share of the lap that is behind the car
        on = (t >= starts[0]) & (t <= end)
        speed = np.where(on, LENGTH / length * (1 + .4 * np.sin(4 * np.pi * phase)) * 3.6, 0)
        stamps = [datetime.fromtimestamp(x, timezone.utc).isoformat(timespec="microseconds") for x in t]
        if endpoint == "location":
            x, y, z = (np.round(v).astype(int).tolist() for v in (8000 * np.cos(2 * np.pi * way), 5000 * np.sin(2 * np.pi * way), 100 + 50 * np.sin(2 * np.pi * way)))
            return [dict(date=d, session_key=key, driver_number=car, meeting_key=100, z=c, x=a, y=b) for d, a, b, c in zip(stamps, x, y, z)]
        full = np.sin(4 * np.pi * phase) > -.2
        columns = dict(drs=np.zeros(len(t)), n_gear=np.where(on, 2 + speed // 60, 0), speed=speed, rpm=np.where(on, 9000 + 20 * speed, 0), brake=np.where(full, 0, 100) * on, throttle=np.where(full, 100, 0) * on)
        for c, name in self.dead:
            if c == car:
                columns[name] = np.full(len(t), 104 if name in ("brake", "throttle") else 99999)
        values = {n: np.round(v).astype(int).tolist() for n, v in columns.items()}
        return [dict(date=d, session_key=key, drs=a, meeting_key=100, driver_number=car, n_gear=g, speed=s, rpm=r, brake=b, throttle=h) for d, a, g, s, r, b, h in zip(stamps, *values.values())]

    # ------------------------------------------------ Jolpica
    def code(self, c):
        return "S" + chr(64 + (c - 1) // 26 + 1) + chr(65 + (c - 1) % 26)

    def result_races(self):
        for rd in range(1, self.races + 1):
            won = None
            rows = []
            for place, c in enumerate(self.order(rd), 1):
                laps = [x for x in self.times[rd][c] if x[1] is not None]
                gone = len(laps) < len(self.times[rd][c])
                total = round(1000 * (laps[-1][0] + laps[-1][1] - self.lights(rd)))
                won = won or total
                rows.append(dict(number=str(c), position=str(place), positionText="R" if gone else str(place), points=str(max(0, 26 - place)), grid=str(c), laps=str(len(laps)), status="Retired" if gone else "Finished", Driver=dict(driverId=f"s{c}", code=self.code(c), givenName="Synthetic", familyName=str(c)),
                                 Constructor=dict(constructorId=f"t{(c - 1) // 2}", name=f"Team {(c - 1) // 2 + 1}"), **({} if gone else dict(Time=dict(millis=str(total))))))
            yield dict(season="2025", round=str(rd), raceName=f"SYNTHETIC Grand Prix {rd}", date=iso(self.lights(rd))[:10], Circuit=dict(circuitId="monaco", circuitName="Nowhere", Location=dict(lat="0", long="0"))), rows

    def jolpica(self, path, limit, offset):
        parts = path.strip("/").split("/")
        if parts[0] != "2025":
            return dict(MRData=dict(limit=str(limit), offset=str(offset), total="0", RaceTable=dict(Races=[]), StandingsTable=dict(StandingsLists=[])))
        if parts[-1].endswith("standings"):
            kind = "Driver" if parts[-1].startswith("driver") else "Constructor"
            who = [dict(driverId=f"s{c}") for c in range(1, self.cars + 1)] if kind == "Driver" else [dict(constructorId=f"t{c}") for c in range((self.cars + 1) // 2)]
            table = dict(season="2025", round=str(self.races)) | {kind + "Standings": [dict(position=str(n), points="1", wins="0") | {kind: w} for n, w in enumerate(who, 1)]}
            return dict(MRData=dict(limit=str(limit), offset="0", total=str(len(who)), StandingsTable=dict(StandingsLists=[table])))
        if parts[-1] == "laps":
            rd = int(parts[1])
            flat = [(k, c, self.times[rd][c][k - 1][1]) for k in range(1, self.n + 1) for c in self.times[rd] if len(self.times[rd][c]) >= k and self.times[rd][c][k - 1][1]]
            page = flat[offset:offset + limit]
            laps = [dict(number=str(k), Timings=[dict(driverId=f"s{c}", position="1", time=f"{int(d // 60)}:{d % 60:06.3f}") for j, c, d in page if j == k]) for k in sorted({k for k, _, _ in page})]
            return dict(MRData=dict(limit=str(limit), offset=str(offset), total=str(len(flat)), RaceTable=dict(Races=[dict(season="2025", round=str(rd), Laps=laps)] if laps else [])))
        flat = [(race, row) for race, rows in self.result_races() for row in rows]
        races = {}
        for race, row in flat[offset:offset + limit]:
            races.setdefault(race["round"], dict(race, Results=[]))["Results"].append(row)
        return dict(MRData=dict(limit=str(limit), offset=str(offset), total=str(len(flat)), RaceTable=dict(Races=list(races.values()))))

    def answer(self, path, query):
        """Status and body, as the providers would send them."""
        if path.startswith("/ergast/f1/"):
            return 200, self.jolpica(path[len("/ergast/f1/"):], min(int(query.get("limit", 30)), 100), int(query.get("offset", 0)))
        name = path.rsplit("/", 1)[-1]
        if name == "sessions":
            return 200, self.sessions(int(query["year"]))
        key = int(query["session_key"])
        if (name, key) in self.empty:
            return 200, []
        if name in STEPS:
            data = self.samples(name, key, int(query["driver_number"]), *(datetime.fromisoformat(query[k]).timestamp() for k in ("date>", "date<")))
            return (200, data) if data else (404, dict(detail="No results found."))
        return 200, getattr(self, name)(key)


class Provider(ThreadingHTTPServer):
    """Serves a world. `faults` holds (part of the URL, what goes wrong) and each is used up by the first request that matches."""
    daemon_threads = True

    def __init__(self, world=None, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.world, self.faults, self.log, self.longest, self.packed = world or World(), deque(), [], None, False
        self.url = f"http://127.0.0.1:{self.server_address[1]}"
        self.guard = threading.Lock()

    def __enter__(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.shutdown()
        self.server_close()

    def fault(self, url):
        with self.guard:
            for f in self.faults:
                if f[0] in url:
                    self.faults.remove(f)
                    return f[1:]
        return None

    def asked(self, status=200):
        return [u for _, u, s in self.log if s == status]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def send(self, status, body, headers=(), length=None):
        self.server.log.append((time.time(), unquote(self.path), status))
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body) if length is None else length))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlsplit(self.path)
        query = dict(parse_qsl(u.query))
        what = self.server.fault(unquote(self.path))
        if what and isinstance(what[0], int):  # (429, {"Retry-After": "1"})
            return self.send(what[0], b'{"detail": "synthetic fault"}', list((what[1] if len(what) > 1 else {}).items()))
        if what and what[0] == "html":
            return self.send(200, b"<html>Please log in</html>")
        if what and what[0] == "slow":
            time.sleep(what[1])
        if self.server.longest and "date>" in query:
            a, b = (datetime.fromisoformat(query[k]).timestamp() for k in ("date>", "date<"))
            if b - a > self.server.longest:
                return self.send(422, b'{"detail": "too much data"}')
        status, data = self.server.world.answer(u.path, query)
        body = json.dumps(data).encode()
        if what and what[0] == "wrong":
            body = json.dumps(what[1]).encode()
        if what and what[0] == "half":  # valid HTTP, half of the JSON
            return self.send(status, body[:len(body) // 2])
        if what and what[0] == "cut":  # the connection dies in the middle of the answer
            self.send(status, body[:len(body) // 2], length=len(body))
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True
            return None
        if self.server.packed and "gzip" in self.headers.get("Accept-Encoding", ""):
            return self.send(status, gzip.compress(body), [("Content-Encoding", "gzip")])
        return self.send(status, body)


if __name__ == "__main__":
    with Provider(port=int(sys.argv[1]) if len(sys.argv) > 1 else 8771) as p:
        print(f"SYNTHETIC provider on {p.url}. Stop with Ctrl+C.", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
