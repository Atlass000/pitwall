"""Rehearsal of a race day: a whole recorded race at high speed in a real browser, with broken connections and a server that is killed and started again.

PYTHONPATH=. python tests/browser_live.py BUILD_FOLDER [output folder] [season/round] [speed] [chromium|firefox|webkit]
PYTHONPATH=. python tests/browser_live.py --real-speed BUILD_FOLDER [seconds] [readers]      measures two minutes at real speed

Needs the private timing data and Playwright. BUILD_FOLDER comes from `npx vite build --outDir ...`. Ports: PITWALL_PORT, 8800 without it, and the next one.
The browser talks to a small relay, and the relay is what gets cut. Nothing here shows how the real live feed behaves: the messages come from the archive.
"""
import asyncio
import json
import os
import re
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pandas as pd
from playwright.sync_api import expect, sync_playwright

from pitwall.config import STORE

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.getenv("PITWALL_PORT", "8800"))
URL, FRONT = f"http://127.0.0.1:{PORT}", f"http://127.0.0.1:{PORT + 1}"
WATCH = """() => { window.seen = []; const look = () => { const e = document.querySelector('[data-live]'); if (!e) return; const k = e.dataset.stream + '/' + e.dataset.live;
  if (window.last !== k) { window.last = k; window.seen.push([k, Date.now()]) } }; new MutationObserver(look).observe(document.body, { subtree: true, childList: true, attributes: true }); look() }"""


class Relay:
    """Passes bytes on between the browser and the server until it is told to cut."""

    def __init__(self):
        self.writers, self.shut, self.loop = set(), False, asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        asyncio.run_coroutine_threadsafe(asyncio.start_server(self.serve, "127.0.0.1", PORT + 1), self.loop).result(5)

    async def serve(self, reader, writer):
        if self.shut:
            return writer.close()
        try:
            far, back = await asyncio.open_connection("127.0.0.1", PORT)
        except OSError:
            return writer.close()
        self.writers |= {writer, back}

        async def pump(a, b):
            try:
                while data := await a.read(65536):
                    b.write(data)
                    await b.drain()
            except OSError:
                pass
            finally:
                b.close()
        await asyncio.gather(pump(reader, back), pump(far, writer))
        self.writers -= {writer, back}

    def cut(self, shut=True):
        def now():
            self.shut = shut
            if shut:
                for w in self.writers:
                    w.transport.abort()
        self.loop.call_soon_threadsafe(now)


class Pitwall:
    def __init__(self, build, local):
        self.log = (local / "server.log").open("ab")
        env = dict(os.environ, PITWALL_LOCAL=str(local), PITWALL_STORE=str(STORE), PITWALL_PORT=str(PORT), PYTHONPATH=str(ROOT), PYTHONWARNINGS="ignore")
        self.process = subprocess.Popen([sys.executable, str(ROOT / "tests" / "live_server.py"), str(build)], cwd=ROOT, env=env, stdout=self.log, stderr=self.log)  # noqa: S603 - our own server
        end = time.monotonic() + 60
        while True:
            try:
                return void(api("/health"))
            except OSError:
                if self.process.poll() is not None or time.monotonic() > end:
                    raise RuntimeError("the server did not start") from None
                time.sleep(.1)

    def memory(self):
        return round(int(re.search(r"VmRSS:\s+(\d+)", Path(f"/proc/{self.process.pid}/status").read_text())[1]) / 1000)


def void(_):
    return None


def api(path):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(URL + "/api/v1" + path, timeout=10) as r:  # noqa: S310 - fixed local address
        return json.load(r)


async def picture():
    from websockets.asyncio.client import connect
    async with connect(URL.replace("http", "ws") + "/api/v1/raceday/stream", proxy=None, max_size=None) as ws:
        return json.loads(await ws.recv())


class Listener:
    """A second reader without a browser. It notes when each change was ready on the server and when it came."""

    def __init__(self):
        self.ready, self.came, self.got, self.size, self.on = {}, {}, {}, [], True
        self.thread = threading.Thread(target=lambda: asyncio.run(self.run()), daemon=True)
        self.thread.start()

    async def run(self):
        from websockets.asyncio.client import connect
        while self.on:
            try:
                async with connect(URL.replace("http", "ws") + "/api/v1/raceday/stream", proxy=None, max_size=None) as ws:
                    stream = ""
                    while self.on:
                        raw = await asyncio.wait_for(ws.recv(), 5)
                        m = json.loads(raw)
                        stream = m.get("stream", stream)
                        if m["type"] == "change":
                            k = f"{stream}/{m['seq']}"
                            self.ready[k], self.came[k], self.got[k] = m["ready"], time.time(), m["got"]
                            self.size.append(len(raw))
            except Exception:  # the server is down, which is part of the plan
                await asyncio.sleep(.1)


def quantile(v):
    return dict(median=round(1000 * statistics.median(v)), p95=round(1000 * sorted(v)[int(.95 * len(v))]), most=round(1000 * max(v)), changes=len(v)) if v else None


def real_speed(build, seconds="120", readers="30"):
    """Two minutes at real speed with one page and many other readers: delay, processor time and memory."""
    local = Path(tempfile.mkdtemp(prefix="pitwall-live-"))
    server = Pitwall(build, local)
    try:
        body = json.dumps(dict(source="recorded", season=2025, round=8, speed=1, lap=30)).encode()
        ask = urllib.request.Request(URL + "/api/v1/raceday", body, {"Content-Type": "application/json"})  # noqa: S310 - fixed local address
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=30).close()
        with sync_playwright() as p:
            page = p.chromium.launch(args=["--no-proxy-server"]).new_page()
            page.goto(URL + "/#live")
            expect(page.locator("[data-board] .prob").first).to_be_visible(timeout=60_000)
            page.evaluate(WATCH)
            crowd = [Listener() for _ in range(int(readers))]
            time.sleep(3)
            cpu = lambda: sum(map(int, Path(f"/proc/{server.process.pid}/stat").read_text().rsplit(")", 1)[1].split()[11:13])) / os.sysconf("SC_CLK_TCK")
            before, first = cpu(), crowd[0]
            time.sleep(float(seconds))
            used, seen = cpu() - before, dict((k, t / 1000) for k, t in page.evaluate("window.seen"))
            open_now = api("/raceday")["readers"]
            for c in crowd:
                c.on = False
            print(json.dumps(dict(seconds=float(seconds), readers=open_now, cpu_share_of_one_core=round(used / float(seconds), 3), memory_mb=server.memory(), message_to_change_ready=quantile([first.ready[k] - g for k, g in first.got.items() if g]),
                                  ready_to_slowest_reader=quantile([max(c.came.get(k, 0) - t for c in crowd) for k, t in first.ready.items()]), message_to_page=quantile([seen[k] - g for k, g in first.got.items() if g and k in seen]),
                                  bytes_a_minute=round(sum(first.size) * 60 / float(seconds))), indent=1))
    finally:
        server.process.terminate()
        server.process.wait(20)


def main(build, out="/tmp/v72-live", race="2025/8", speed="60", engine="chromium"):  # noqa: S108 - only pictures
    out, (season, rd), speed = Path(out), map(int, race.split("/")), float(speed)
    out.mkdir(parents=True, exist_ok=True)
    problems, facts = [], dict(race=race, speed=speed, engine=engine)
    ok = lambda name, good=True: (print("ok  " if good else "FAIL", name, flush=True), None if good else problems.append(name))
    local = Path(tempfile.mkdtemp(prefix="pitwall-live-"))
    server, relay = Pitwall(build, local), Relay()
    try:
        with sync_playwright() as p:
            browser = getattr(p, engine).launch(**(dict(args=["--no-proxy-server"]) if engine == "chromium" else {}))
            desk, phone = browser.new_page(viewport=dict(width=1440, height=900)), browser.new_page(viewport=dict(width=390, height=844), has_touch=True)
            for page in (desk, phone):
                page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
                page.goto(FRONT + "/#live")
            shot = lambda name: [page.screenshot(path=str(out / f"{name}-{who}.png"), full_page=who == "phone") for who, page in (("laptop", desk), ("phone", phone))]
            expect(desk.get_by_role("heading", name="No race is running")).to_be_visible()
            expect(desk.get_by_text("Live access is off")).to_be_visible()
            shot("1-no-race")
            ok("without a race and without an account the page says so")
            idle = server.memory()
            desk.get_by_label("Season").select_option(str(season))
            desk.get_by_label("Race", exact=True).select_option(str(rd))
            desk.get_by_label("Speed").select_option(str(int(speed)))
            desk.get_by_label("With faults", exact=False).check()
            listener = Listener()
            desk.get_by_role("button", name="Play the recording").click()
            for page in (desk, phone):
                expect(page.get_by_text("Recording, not live")).to_be_visible(timeout=20_000)
                page.evaluate(WATCH)
            peak, plan, begun = idle, {12: "cut", 30: "kill", 45: "cut", 60: "stop feed"}, None
            lap = lambda: int(desk.locator(".lapno").first.inner_text().split()[0].replace("Grid", "0")) if desk.locator(".lapno").count() else 0
            end, done, feed_lost = time.monotonic() + 9000 / speed * 1.6 + 120, set(), False
            while time.monotonic() < end:
                peak = max(peak, server.memory())
                k = lap()
                if desk.get_by_text("The connection to the feed is broken").count() and not feed_lost:
                    feed_lost = True
                    shot("4-feed-lost")
                due = next((x for x, what in plan.items() if k >= x and x not in done and what != "stop feed"), None)
                if due:
                    done.add(due)
                    before = desk.evaluate("document.querySelector('[data-live]').dataset.stream")
                    if plan[due] == "cut":
                        relay.cut()
                        expect(desk.get_by_text("The page has lost the Pitwall server")).to_be_visible(timeout=10_000)
                        if due == 12:
                            shot("3-connection-lost")
                        time.sleep(3)
                        relay.cut(False)
                    else:
                        kept = len((next((local / "live").glob("*.jsonl"))).read_text().splitlines())
                        server.process.send_signal(signal.SIGKILL)
                        server.process.wait()
                        expect(desk.get_by_text("The page has lost the Pitwall server")).to_be_visible(timeout=10_000)
                        time.sleep(5)
                        begun = time.monotonic()
                        server = Pitwall(build, local)
                        facts["restart"] = dict(server_up_s=round(time.monotonic() - begun, 1), laps_kept=kept)
                    for page in (desk, phone):
                        expect(page.get_by_text("The page has lost the Pitwall server")).to_have_count(0, timeout=15_000)
                    after = desk.evaluate("document.querySelector('[data-live]').dataset.stream")
                    if begun and "all_back_s" not in facts["restart"]:
                        facts["restart"]["all_back_s"] = round(time.monotonic() - begun, 1)
                    ok(f"lap {k}: {plan[due]}, and both pages came back{' to the same stream' if after == before else ' to a new stream'}", (after == before) == (plan[due] == "cut"))
                if k >= 20 and "shown" not in facts:
                    facts["shown"] = k
                    shot("2-race")
                    fits = "() => { const s = document.querySelector('[data-board]').parentElement; return s.scrollWidth <= s.clientWidth + 1 }"
                    seen_first = "() => { const s = document.querySelector('[data-board]').parentElement.getBoundingClientRect(); return [...document.querySelectorAll('[data-board] th')].filter(h => ['Win', 'Podium'].includes(h.innerText) && h.getBoundingClientRect().right <= s.right).length }"
                    ok("laptop: all columns of the running order fit", desk.evaluate(fits))
                    ok("phone: win and podium are seen without scrolling", phone.evaluate(seen_first) == 2)
                    ok("a recording is never called live", desk.get_by_text("Recording, not live").count() == 1 and not desk.locator("main span", has_text=re.compile("^Live$")).count())
                if desk.get_by_text("The race is over.").count() and desk.get_by_text("The recording has ended").count():
                    break
                time.sleep(.3)
            time.sleep(2)
            shot("5-over")
            ok("the race came to its end on the page", desk.get_by_text("The race is over.").count() == 1)
            ok("the feed broke during the race, and the page said so", feed_lost)
            ok("after the flag the table shows no forecast any more", not desk.locator("[data-board] .prob").count())
            whole = asyncio.run_coroutine_threadsafe(picture(), relay.loop).result(20)
            for who, page in (("laptop", desk), ("phone", phone)):
                ok(f"{who}: number of the last change is that of the server", page.evaluate("+document.querySelector('[data-live]').dataset.live") == whole["seq"])
                ok(f"{who}: nothing is wider than the window", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                rows = page.locator("[data-board] tbody tr").all_inner_texts()
                ok(f"{who}: the table has every car in the order of the server", [re.search(r"[A-Z]{3}", r)[0] for r in rows] == [r["code"] for r in whole["board"]])
            desk.locator("details.numbers summary").first.click()
            forecasts = [r for r in whole["laps"] if r["forecast"]]
            expect(desk.locator("details.numbers tbody tr").first).to_be_visible()
            ok("the chart on the page has every forecast lap", desk.locator("details.numbers tbody tr").count() == len(forecasts))
            stored = pd.read_parquet(STORE / "published" / "forecasts.parquet").query("season == @season and round == @rd")
            ok("every lap of the stored forecasts was made", [r["lap"] for r in forecasts] == sorted(stored.lap.unique()))
            off = {}
            for r in forecasts:
                x = stored[stored.lap == r["lap"]].set_index("code").win
                off[r["lap"]] = max(abs(x[c] - w) for c, w in zip(r["codes"], r["forecast"]["win"]))
            facts["laps"] = dict(all=len(forecasts), equal=sum(v <= 2.1e-5 for v in off.values()), different=[k for k, v in off.items() if v > 2.1e-5], largest_win_difference=round(max(off.values()), 5))
            facts["waited_s_race_time"] = dict(median=statistics.median(r["waited"] for r in forecasts), longest=max(r["waited"] for r in forecasts))
            seen = dict((k, t / 1000) for k, t in desk.evaluate("window.seen"))
            facts["delay_ms"] = dict(message_to_change_ready=quantile([listener.ready[k] - g for k, g in listener.got.items() if g]), ready_to_other_reader=quantile([listener.came[k] - t for k, t in listener.ready.items()]),
                                     message_to_page=quantile([seen[k] - g for k, g in listener.got.items() if g and k in seen]))
            facts["change_bytes"] = dict(median=statistics.median(listener.size), most=max(listener.size))
            facts["snapshot_bytes"] = len(json.dumps(whole))
            facts["memory_mb"] = dict(before=idle, peak=peak, end=server.memory())
            facts["messages"] = api("/raceday")["running"]["messages"]
            listener.on = False
            desk.get_by_role("button", name="Stop").click()
            expect(desk.get_by_role("heading", name="No race is running")).to_be_visible(timeout=10_000)
            ok("stopped")
            browser.close()
        errors = [line for line in (local / "server.log").read_text(errors="replace").splitlines() if '"level": "ERROR"' in line]
        ok("no error in the server log", not errors)
    finally:
        server.process.terminate()
        server.process.wait(20)
    facts["problems"] = problems
    (out / "result.json").write_text(json.dumps(facts, indent=1, default=float))
    print(json.dumps(facts, indent=1, default=float))
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(real_speed(*(a for a in sys.argv[1:] if a != "--real-speed")) if "--real-speed" in sys.argv else main(*sys.argv[1:]))
