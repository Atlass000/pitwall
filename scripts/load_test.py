"""Measure answer times and memory of a real server, and compare them with limits that were written down before the first run.

python scripts/load_test.py                  about 10,000 requests, ten minutes on two old cores. Results go to local/bench
python scripts/load_test.py --quick          about 1,000 requests, for a first look
python scripts/load_test.py --publish        also writes reports/performance_v7.json and docs/PERFORMANCE_REPORT.md

What happens: every kind of request is asked once on a server that has just started (cold). Then six readers at a time ask a fixed random mix, first to warm up,
then for the measurement, then once more with other requests, to see whether the memory keeps growing. At the end twenty WebSocket replays run side by side.
The readers never pause, which nobody does. The time budget per address would refuse them (status 429), so it is switched off here.
"""
import argparse
import gzip
import http.client
import json
import os
import random
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pitwall import registry, system  # noqa: E402
from pitwall.config import LOCAL, REPORTS, STORE  # noqa: E402

READERS = 6  # a browser opens at most six connections to one server

# Limits, in seconds and MB. A reader feels 0.1 s as instant, stays in the flow up to about 1 s and gives up after about 10 s.
# "data" is read or remembered, "step" runs at every lap while a replay plays, "work" is a calculation the reader asked for.
LIMITS = dict(
    data=dict(p50=.1, p95=.5, p99=1., cold=2.),
    step=dict(p50=.25, p95=1., p99=2., cold=5.),
    work=dict(p50=2., p95=5., p99=10., cold=10.),
    start=10., memory_start=300., memory_peak=1000., memory_growth=50., errors=0, replay_late_p95=1.,
)
# name: (kind, share of the mix, what is asked)
MIX = {
    "race": ("data", 16), "races": ("data", 5), "before": ("data", 5), "result": ("data", 5), "laps": ("data", 9), "circuit cars": ("data", 5), "circuit shape": ("data", 2),
    "history season": ("data", 4), "history race": ("data", 4), "history seasons": ("data", 2), "history drivers": ("data", 3), "tyres by age": ("data", 1), "telemetry list": ("data", 1), "models": ("data", 1), "statistics": ("data", 1),
    "research": ("data", 3), "wing study": ("data", 1), "data status": ("data", 1), "health": ("data", 2), "page files": ("data", 4), "lap file": ("data", 1),
    "explain": ("step", 14), "strategy": ("work", 3), "simulator": ("work", 2), "title": ("work", 2), "lap model": ("work", 1), "tyres": ("work", 1), "drivers": ("work", 1),
}


class Asker:
    """Builds requests from what the archive holds, so that nearly all of them are valid."""

    def __init__(self, get):
        self.races = json.loads(get("/api/v1/races")[1])
        self.detail, self.get = {}, get
        self.asset = next(iter(sorted(f.name for f in (ROOT / "web" / "dist" / "assets").glob("*.js"))), "")

    def race(self, rng, late=False):
        r = rng.choice([x for x in self.races if x["season"] >= 2025] if late and any(x["season"] >= 2025 for x in self.races) else self.races)
        key = r["season"], r["round"]
        if key not in self.detail:
            d = json.loads(self.get(f"/api/v1/races/{key[0]}/{key[1]}")[1])
            self.detail[key] = dict(laps=d["laps"], up=[[c for c, on in zip(d["codes"], row) if on] for row in d["alive"]], known=[x["distance"] for x in d["timeline"]["rows"]])
        return *key, self.detail[key]

    def make(self, name, rng):
        a = "/api/v1"
        if name in ("explain", "strategy", "simulator", "laps"):
            s, r, d = self.race(rng, late=name != "laps")
            lap = rng.randint(2, d["laps"] - 1)
            code = rng.choice(d["up"][lap - 1])
            return dict(explain=f"{a}/races/{s}/{r}/explain?code={code}&lap={lap}&back=3", strategy=f"{a}/strategy?season={s}&rd={r}&lap={lap}&code={code}",
                        simulator=f"{a}/simulator/{s}/{r}?lap={lap}&code={code}&stops={rng.choice(['', str(min(lap + 5, d['known'][lap] - 1))]) if lap < d['known'][lap] - 1 else ''}",
                        laps=f"{a}/races/{s}/{r}/laps?codes={code},{rng.choice(d['up'][0])}")[name], None
        if name in ("race", "before", "result", "circuit cars", "lap file"):
            s, r, _ = self.race(rng)
            return {"race": f"{a}/races/{s}/{r}", "before": f"{a}/races/{s}/{r}/before", "result": f"{a}/races/{s}/{r}/result", "circuit cars": f"{a}/circuit/cars/{s}/{r}", "lap file": f"{a}/export/laps.csv?season={s}&rd={r}"}[name], None
        if name == "lap model":
            return f"{a}/engineering/lap", dict(era=rng.choice(["2025", "2026"]), mass_kg=rng.choice([780, 800, 850]))
        if name == "title":
            return f"{a}/history/title/{rng.randint(2023, 2026)}/{rng.randint(1, 22)}", None
        if name == "history season":
            return f"{a}/history/seasons/{rng.randint(1950, 2026)}", None
        if name == "history race":
            return f"{a}/history/races/{rng.randint(1950, 2026)}/{rng.randint(1, 6)}", None
        fixed = {"races": "/races", "circuit shape": "/circuit/shape/monaco", "history seasons": "/history/seasons", "history drivers": f"/history/drivers?q={rng.choice(['ver', 'ham', 'sen', ''])}", "tyres by age": "/tyres/age", "telemetry list": "/telemetry", "models": "/models",
                 "statistics": "/statistics", "research": f"/research?q={rng.choice(['tyre', 'pit+stop', 'safety+car', 'wing'])}", "wing study": "/cfd", "data status": "/data", "health": "/health", "tyres": "/tyres", "drivers": "/drivers"}
        return (rng.choice(["/", f"/assets/{self.asset}"]), None) if name == "page files" else (a + fixed[name], None)


class Server:
    def __init__(self, store):
        self.port = free_port()
        if system.port_owner(self.port) != "free":  # another server would answer in its place, and its numbers would be reported
            raise SystemExit(f"Port {self.port} is in use. Close the program that uses it.")
        begin = time.perf_counter()
        self.log = open(LOCAL / "bench" / "server.log", "ab")
        self.process = subprocess.Popen([sys.executable, "-m", "pitwall.api"], cwd=ROOT, stdout=self.log, stderr=subprocess.STDOUT, env=dict(os.environ, PITWALL_STORE=str(store), PITWALL_PORT=str(self.port), PITWALL_BUDGET="1e9", PYTHONWARNINGS="ignore"))  # noqa: S603 - our own server
        while not system.health(self.port, 5):
            if self.process.poll() is not None:
                raise SystemExit("The server did not start. See local/bench/server.log")
            time.sleep(.02)
        self.started = time.perf_counter() - begin
        self.local = threading.local()

    def ask(self, path, body=None):
        """(status, body, seconds) over a connection that stays open, as in a browser. The server closes idle ones, and then a new one is opened, also as in a browser."""
        begin = time.perf_counter()
        for _ in range(2):
            c = getattr(self.local, "c", None)
            fresh = c is None
            if fresh:
                c = self.local.c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
            try:
                c.request("POST" if body else "GET", path, json.dumps(body) if body else None, {"Accept-Encoding": "gzip"} | ({"Content-Type": "application/json"} if body else {}))
                r = c.getresponse()
                raw = r.read()
                seconds = time.perf_counter() - begin
                return r.status, gzip.decompress(raw) if r.getheader("Content-Encoding") == "gzip" else raw, seconds
            except (http.client.HTTPException, OSError):
                c.close()
                self.local.c = None
                if fresh:
                    break
        return 0, b"", time.perf_counter() - begin

    def number(self, name):
        text = self.ask("/metrics")[1].decode()
        return float(next(line for line in text.splitlines() if line.startswith(f"pitwall_{name} ")).split()[-1])

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.terminate()
        self.process.wait(30)
        self.log.close()


def free_port():
    import socket
    if os.getenv("PITWALL_PORT"):
        return int(os.environ["PITWALL_PORT"])
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def percentile(values, p):
    """The nearest measured value, so no number is made up between two."""
    v = sorted(values)
    return v[min(len(v) - 1, int(p / 100 * len(v)))]


def block(server, asker, count, seed, watch):
    """Six readers work through `count` requests. Returns [(name, status, seconds)]."""
    rng = random.Random(seed)
    names = rng.choices(list(MIX), [w for _, w in MIX.values()], k=count)
    todo, out, lock = [(n, *asker.make(n, rng)) for n in names], [], threading.Lock()
    place = iter(range(count))

    def reader():
        while True:
            with lock:
                i = next(place, None)
            if i is None:
                return
            name, path, body = todo[i]
            status, _, seconds = server.ask(path, body)
            with lock:
                out.append((name, status, seconds, path))
    threads = [threading.Thread(target=reader) for _ in range(READERS)]
    begin = time.perf_counter()
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        watch.append((round(time.perf_counter() - begin, 1), server.number("memory_bytes") / 1e6))
        print(f"\r  {len(out):>6} of {count}, {watch[-1][1]:.0f} MB ", end="", flush=True)
        time.sleep(.5)
    print()
    return out, time.perf_counter() - begin


def replays(server, asker, readers=20, speed=240):
    """How late the messages of parallel replays arrive, against their own plan."""
    try:
        import asyncio
        import inspect

        from websockets.asyncio.client import connect
    except ImportError:
        return None
    direct = dict(proxy=None) if "proxy" in inspect.signature(connect.__init__).parameters else {}
    race = next((r for r in asker.races if r["circuit"] == "monaco" and r["season"] == 2025), asker.races[0])
    url = f"ws://127.0.0.1:{server.port}/api/v1/live/{race['season']}/{race['round']}?lap=3&speed={speed}"

    async def one():
        late, last, before = [], None, None
        async with connect(url, **direct) as ws:
            async for text in ws:
                now, m = time.perf_counter(), json.loads(text)
                if last is not None:
                    late.append(now - last - (m["at"] - before) / speed)
                last, before = now, m["at"]
        return late

    async def everybody():
        return await asyncio.gather(*(one() for _ in range(readers)))
    late = [v for one_reader in asyncio.run(everybody()) for v in one_reader]
    return dict(readers=readers, messages=len(late), race=f"{race['season']} round {race['round']}", speed=speed, late_p50=round(percentile(late, 50), 4), late_p95=round(percentile(late, 95), 4), late_max=round(max(late), 4))


def cold(store, asker, names):
    """The first question of its kind to a server that has just started."""
    rng, out = random.Random(77), {}
    for name in names:
        path, body = asker.make(name, rng)
        with Server(store) as s:
            status, _, seconds = s.ask(path, body)
        out[name] = dict(seconds=round(seconds, 3), status=status, start=round(s.started, 2))
        print(f"  {name:16} {seconds:6.2f} s")
    return out


def judge(r):
    """Every limit with its measured value. Nothing is left out because it failed."""
    rows = []
    add = lambda what, value, limit: rows.append(dict(what=what, value=round(value, 3), limit=limit, ok=bool(value <= limit)))
    for name, m in r["warm"].items():
        limit = LIMITS[MIX[name][0]]
        for p in ("p50", "p95", "p99"):
            add(f"{name} {p}", m[p], limit[p])
    for name, c in r["cold"].items():
        add(f"{name} cold", c["seconds"], LIMITS[MIX[name][0]]["cold"])
    m = r["memory_mb"]
    add("start in seconds", r["start_seconds"], LIMITS["start"])
    add("memory at the start", m["start"], LIMITS["memory_start"])
    add("memory at the peak", m["peak"], LIMITS["memory_peak"])
    add("memory growth in the last block", m["end"] - m["after_measurement"], LIMITS["memory_growth"])
    add("failed requests", r["failed"], LIMITS["errors"])
    if r["replays"]:
        add("replay messages late p95", r["replays"]["late_p95"], LIMITS["replay_late_p95"])
    return rows


def report(r):
    bad = [x for x in r["limits"] if not x["ok"]]
    s = lambda v: f"{1000 * v:.0f} ms" if v < 1 else f"{v:.2f} s"
    out = ["# Performance report", "", "## Server", "", f"Measured on {r['created_utc'][:10]} with `python scripts/load_test.py --publish`. Raw numbers: [performance_v7.json](../reports/performance_v7.json).", "",
           f"**{len(r['limits']) - len(bad)} of {len(r['limits'])} limits held.** " + ("Not held: " + ", ".join(f"{x['what']} ({x['value']} against {x['limit']})" for x in bad) + "." if bad else "The limits were committed before this run."), "",
           f"- Machine: {r['machine']['cpu']}, {r['machine']['memory_gb']} GB, {r['machine']['system']}. Other programs used it at the same time: load {r['machine']['load_before']} before and {r['machine']['load_after']} after. A laptop of today is faster.",
           f"- {r['requests']['measured']} measured requests from {r['readers']} readers at a time, after {r['requests']['warm_up']} to warm up. {r['requests']['after']} more followed to watch the memory. Seeds 1, 2 and 3. {r['requests_per_second']:.0f} requests a second.",
           f"- Start to first answer: {r['start_seconds']:.1f} s. Memory: {r['memory_mb']['start']:.0f} MB at the start, {r['memory_mb']['peak']:.0f} at the peak, {r['memory_mb']['after_measurement']:.0f} after the measurement and {r['memory_mb']['end']:.0f} at the end.",
           "- The six readers never pause, so this is the server at its limit and not a normal evening. Simulations and lap models share one lane on two cores, so one of 1 to 2 seconds waits for those of the others. The time budget per address is switched off for the test.",
           f"- Failed requests: {r['failed']}. Answers by status: {', '.join(f'{k}: {v}' for k, v in sorted(r['status'].items()))}. Status 422 is a correct answer, for example when no legal plan fits any more.",
           *([f"- {r['replays']['readers']} WebSocket replays at the same time: messages came {s(max(r['replays']['late_p50'], 0))} late in the middle and {s(max(r['replays']['late_p95'], 0))} at P95."] if r["replays"] else []), "",
           "Warm: the same server under the full mix. Cold: the first question to a server that has just started.", "",
           "| Request | Asked | P50 | P95 | P99 | Limits for P50, P95, P99 | Cold | Limit for cold |", "|---|---|---|---|---|---|---|---|"]
    for name, m in sorted(r["warm"].items(), key=lambda kv: -kv[1]["p95"]):
        limit, c = LIMITS[MIX[name][0]], r["cold"].get(name)
        mark = lambda v, lim: s(v) + ("" if v <= lim else " **over**")
        out.append(f"| {name} | {m['count']} | {mark(m['p50'], limit['p50'])} | {mark(m['p95'], limit['p95'])} | {mark(m['p99'], limit['p99'])} | {s(limit['p50'])}, {s(limit['p95'])}, {s(limit['p99'])} | {mark(c['seconds'], limit['cold']) if c else '–'} | {s(limit['cold'])} |")
    file = REPORTS / "performance_v7_earlier.json"
    if file.exists():
        out += ["", "**Earlier full runs.** The limits were written before the first one and never changed.", "", "| Run | Load of the machine | Limits held | What happened |", "|---|---|---|---|"]
        out += [f"| {x['created_utc'][:16].replace('T', ' ')} UTC | {x['load']} | {x['held']} | {x['note']} |" for x in json.loads(file.read_text(encoding="utf8"))]
    return "\n".join(out + pages()) + "\n"


def pages():
    """Frame times and memory of the pages, from the stored record of tests/browser_workstation.py."""
    file = ROOT / "docs/evidence/v7/browser_endurance.json"
    if not file.exists():
        return []
    d = json.loads(file.read_text(encoding="utf8"))
    out = ["", "## Pages", "", f"Measured on {d['when'][:10]} with `python tests/browser_workstation.py <folder> endurance` in Chromium {d['version']}, on two processor cores without a graphics card. The limits stand in the file and were written before the first run. "
           f"{sum(x['ok'] for x in d['steps'])} of {len(d['steps'])} steps passed. A first run on the busy machine missed one limit: a lap took 76 ms to paint instead of 50.", "", "| Step | Median | P95 | Longest | Growth in memory, page elements, listeners |", "|---|---|---|---|---|"]
    ms = lambda x, k: f"{x[k]} ms" if k in x else ""
    grown = lambda g: f"{g['heap_mb']} MB, {g['nodes']}, {g['listeners']}" if g else ""
    return out + [f"| {x['step']} | {ms(x, 'median_ms')} | {ms(x, 'p95_ms')} | {ms(x, 'worst_ms')} | {grown(x.get('growth'))} |" for x in d["steps"]]


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--store", type=Path, default=STORE)
    a = ap.parse_args(argv)
    (LOCAL / "bench").mkdir(parents=True, exist_ok=True)
    sizes = (200, 500, 300) if a.quick else (2500, 5000, 2500)
    load = lambda: round(os.getloadavg()[0], 1) if hasattr(os, "getloadavg") else None
    before = load()
    with Server(a.store) as server:
        first = server.started
        memory = dict(start=server.number("memory_bytes") / 1e6)
        if server.ask("/api/v1/races")[0] != 200:
            print("Yarış zaman verisi yok, bu yüzden ölçüm yapılamaz.\nThere is no race timing data, so nothing can be measured.")
            return 2
        asker = Asker(lambda path: server.ask(path)[:2])
        print("Isınma / warm-up")
        watch = []
        block(server, asker, sizes[0], 1, watch)
        print("Ölçüm / measurement")
        rows, seconds = block(server, asker, sizes[1], 2, watch)
        memory["after_measurement"] = server.number("memory_bytes") / 1e6
        print("Bellek için tekrar / again, for the memory")
        more, _ = block(server, asker, sizes[2], 3, watch)
        time.sleep(1)
        memory["end"] = server.number("memory_bytes") / 1e6
        print("WebSocket")
        streams = replays(server, asker)
        memory["after_replays"], memory["peak"] = server.number("memory_bytes") / 1e6, max(m for _, m in watch)
        threads = server.number("threads")
    print("Soğuk başlangıç / cold")
    first_answers = cold(a.store, asker, list(MIX)[:6] if a.quick else list(MIX))
    times = defaultdict(list)
    for name, _, sec, _ in rows:
        times[name].append(sec)
    status = Counter(str(x[1]) for x in rows + more)
    failed = [x for x in rows + more if x[1] not in (200, 404, 409, 422)]  # a refusal for load is a failure too
    total, _ = system.memory()
    r = dict(created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), kind="measured", code=registry.commit(), data=registry.data_id(a.store), readers=READERS, requests=dict(warm_up=sizes[0], measured=sizes[1], after=sizes[2]), seeds=[1, 2, 3],
             machine=dict(cpu=system.cpu(), memory_gb=round(total / 1e9, 1), system=f"{sys.platform}, Python {sys.version.split()[0]}", load_before=before, load_after=load()), versions={p: metadata.version(p) for p in ("fastapi", "starlette", "uvicorn", "duckdb", "numpy", "pandas")},
             start_seconds=round(first, 2), memory_mb={k: round(v, 1) for k, v in memory.items()}, threads=threads, requests_per_second=round(sizes[1] / seconds, 1), status=dict(status), failed=len(failed), failures=[dict(name=x[0], status=x[1], path=x[3]) for x in failed[:20]],
             warm={n: dict(count=len(v), p50=round(percentile(v, 50), 4), p95=round(percentile(v, 95), 4), p99=round(percentile(v, 99), 4), max=round(max(v), 4)) for n, v in sorted(times.items())}, cold=first_answers, replays=streams, memory_by_time=watch[::max(1, len(watch) // 120)])
    r["limits"] = judge(r)
    bad = [x for x in r["limits"] if not x["ok"]]
    file = LOCAL / "bench" / f"performance-{datetime.now():%Y%m%d-%H%M%S}.json"
    file.write_text(json.dumps(r, indent=1), encoding="utf8")
    if a.publish:
        (REPORTS / "performance_v7.json").write_text(json.dumps(r, indent=1), encoding="utf8")
        (ROOT / "docs" / "PERFORMANCE_REPORT.md").write_text(report(r), encoding="utf8")
    for name, m in sorted(r["warm"].items(), key=lambda kv: -kv[1]["p95"]):
        print(f"{name:16} {m['count']:>5}  P50 {1000 * m['p50']:7.0f} ms   P95 {1000 * m['p95']:7.0f} ms   P99 {1000 * m['p99']:7.0f} ms")
    print(f"Bellek / memory: {memory['start']:.0f} MB, {memory['peak']:.0f} MB, {memory['end']:.0f} MB. Başarısız / failed: {len(failed)}")
    print(f"{len(r['limits']) - len(bad)} / {len(r['limits'])} sınır tutuldu / limits held" + "".join(f"\n  {x['what']}: {x['value']} > {x['limit']}" for x in bad))
    print(file)
    return int(bool(bad))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
