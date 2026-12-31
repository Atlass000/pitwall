"""The page "Next race" in a real browser, in every state, at 1440 and 390 px. Needs Playwright and a built page, but no server and no data.

cd web && npx vite build --outDir /tmp/v72-page-dist
python tests/browser_next.py /tmp/v72-page-dist [output folder] [chromium|firefox|webkit]

EVERYTHING THE PAGE SHOWS HERE IS INVENTED: the race, the drivers, the news and the numbers. The answers follow docs/CONTRACT_V72.md and
are given by this file in place of the server. They are not part of the app. The clock of the browser is set to a fixed moment.
PITWALL_PORT_NEXT is the port of the small file server (default 8790). AXE may name an axe.min.js for the automatic accessibility audit.
"""
import copy
import hashlib
import json
import os
import re
import sys
import threading
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pitwall.ops import HEADERS  # noqa: E402 - the same rules for scripts and styles as the real server

PORT = int(os.getenv("PITWALL_PORT_NEXT", "8790"))
RACE = datetime(2027, 3, 7, 15, tzinfo=timezone.utc)
iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
before = lambda **k: iso(RACE - timedelta(**k))
sha = lambda x: hashlib.sha256(str(x).encode()).hexdigest()
TEAMS = ["Invented Alpha", "Invented Beta", "Invented Gamma", "Invented Delta", "Invented Epsilon", "Invented Zeta Works Team", "Invented Eta", "Invented Theta", "Invented Iota", "Invented Kappa", "Invented Lambda"]
FIRST = "Ada Bo Cy Dee Eli Fay Gus Hal Ivy Jo Kit Lou Max Ned Ola Pip Quin Ray Sue Tom Uma Vic".split()


def drivers(tilt=0.0, news=True, known=False):
    raw = [0.80 ** k * (1 + (tilt if k == 1 else 0)) for k in range(22)]
    share = lambda n, power: fit([r ** power for r in raw], n)
    win, podium, points = share(1, 1.0), share(3, 0.8), share(10, 0.5)
    out = [dict(driver_id=f"{f.lower()}-example", name=f"{f} Example", code=f[:3].upper().ljust(3, "X"), constructor_id=f"team-{k // 2}", team=TEAMS[k // 2], win=win[k], podium=podium[k], points=points[k], retire=0.08 + 0.004 * k,
                grid=dict(middle=k + 1, low=max(1, k - 3), high=min(22, k + 6), known=known), without_news=dict(win=win[k], podium=podium[k], points=points[k])) for k, f in enumerate(FIRST)]
    if news:  # the second driver loses places, all others gain a little
        d = out[1]
        d["without_news"] = dict(win=d["win"] + 0.07, podium=d["podium"] + 0.11, points=d["points"] + 0.02)
        out[0]["without_news"] = dict(win=out[0]["win"] - 0.05, podium=out[0]["podium"] - 0.03, points=out[0]["points"])
    return sorted(out, key=lambda x: -x["win"])


def fit(raw, total):
    """Shares of `total` with no share above 0.97."""
    low, high = 0.0, 1e6
    for _ in range(80):
        mid = (low + high) / 2
        low, high = (mid, high) if sum(min(0.97, r * mid) for r in raw) < total else (low, mid)
    return [min(0.97, r * low) for r in raw]


def forecast(stage="after_practice", made=None, **k):
    return dict(season=2027, round=1, name="Invented Grand Prix", stage=stage, made_utc=made or before(days=1, hours=21), known_until_utc=made or before(days=1, hours=21, minutes=4), model="Invented model", version="0", kind="predicted", drivers=drivers(**k),
                used=[dict(fact_id="n1", driver_id="bo-example", effect="Starts five places further back.")], ignored=[dict(fact_id="n2", why="New parts have no effect that was ever measured.")], missing=["The third practice session has not been run yet."])


def fact(n, title, **k):
    return {**dict(id=f"n{n}", kind="other", driver_id=None, constructor_id=None, places=None, title=title, source=dict(name="Invented Source", url="https://example.org/news"), published_utc=before(days=2, hours=n), read_utc=before(days=2), status="reported", usable=False, why_not=None), **k}


def answer(**more):
    sessions = [dict(name=n, start_utc=before(**t), state=s) for n, t, s in (("fp1", dict(days=2, hours=3), "done"), ("fp2", dict(days=1, hours=23), "done"), ("fp3", dict(days=1, hours=2), "waiting"), ("qualifying", dict(hours=22), "waiting"), ("race", dict(hours=0), "waiting"))]
    locks = [dict(seq=k + 1, stage=s, made_utc=before(**t), sha256=sha(k), forecast=forecast(s, before(**t), tilt=x)) for k, (s, t, x) in enumerate((("before_weekend", dict(days=6), 0.5), ("before_weekend", dict(days=3), 0.45), ("after_practice", dict(days=1, hours=21), 0.0)))]
    return {**dict(
        race=dict(season=2027, round=1, name="Invented Grand Prix", circuit_id="invented-circuit", circuit="Invented Circuit", race_utc=iso(RACE), sprint=False, sessions=sessions), forecast=forecast(),
        facts=[fact(1, "Bo Example loses five grid places after a gearbox change", kind="grid_penalty", driver_id="bo-example", places=5, status="official", usable=True, source=dict(name="Invented Stewards", url="https://example.org/doc/1")),
               fact(2, "Invented Gamma brings a new floor", kind="upgrade", constructor_id="invented-gamma"),
               fact(3, "<img src=x onerror=\"window.hit=1\"><b>Bold</b> & a_very_long_word_" + "x" * 90, source=dict(name="<script>window.hit=1</script>", url="javascript:window.hit=1"), published_utc=None, why_not="It names no driver of this race.")],
        weather=dict(source="Invented Weather Service", read_utc=before(days=1, hours=21), race=dict(rain_chance=0.35, rain_mm=1.2, air_c=24.4, wind_ms=4.2)),
        sources=[dict(name="Invented Stewards", url="https://example.org/doc", read_utc=before(days=1, hours=21), state="ok", note=None), dict(name="Invented Weather Service", url="https://example.org/w", read_utc=before(days=1, hours=21), state="ok", note=None)],
        locks=locks, circuit_history=[dict(year=y, winner=["ada-example", "Bo Example"][y % 2], pole="cy-example" if y > 2016 else None) for y in range(2014, 2027)],
        calendar=[dict(season=2027, round=r, name=f"Invented Grand Prix {r}" if r > 1 else "Invented Grand Prix", circuit_id="x", race_utc=iso(RACE + timedelta(days=14 * (r - 1))) if r < 23 else None, sprint=r % 5 == 2, has_state=r == 1) for r in range(1, 25)],
        note="Invented answer of a test."), **more}


VALUE = lambda v, w: dict(value=v, low=v - w, high=v + w)
REPORT = dict(note="Invented scores of a test.", period="2014-2022", stages=[dict(stage=s, races=60, scores=dict(nll=VALUE(n, 0.2), top1=VALUE(t, 0.12), podium=0.08, points=0.15, grid_inside=0.9), vs_baseline=dict(name="the points table", nll=dict(mean=-g, low=-g - 0.1, high=-g + 0.1))) for s, n, t, g in (("before_weekend", 1.9, 0.38, 0.05), ("after_practice", 1.8, 0.41, 0.12), ("after_qualifying", 1.4, 0.52, 0.4), ("on_the_grid", 1.35, 0.54, 0.45))], locks=dict(stages=[]))
REPORT["later"] = dict(period="2023-2026", stages={s["stage"]: {k: v for k, v in s.items() if k != "stage"} for s in REPORT["stages"]})
NOTHING = dict(forecast=None, facts=[], weather=None, sources=[], locks=[])
FAILED = [dict(name="Invented Stewards", url="https://example.org/doc", read_utc=before(days=1, hours=21), state="ok", note=None), dict(name="Invented Newspaper", url="http://example.org/plain", read_utc=before(days=1, hours=21), state="refused", note="The site answered 403. It was not asked again."), dict(name="Invented Weather Service", url="https://example.org/w", read_utc=None, state="failed", note="No answer after 20 seconds.")]


def race(**k):
    r = copy.deepcopy(answer()["race"])
    done = k.pop("done", ())
    for s in r["sessions"]:
        s["state"] = "done" if s["name"] in done else s["state"]
    return {**r, **k}


WEEK = ("fp1", "fp2", "fp3", "qualifying")
LOCK = {**forecast("after_practice", before(days=1, hours=21), known=True), "from_lock": True, "sha256": sha(2)}
LOCKED, LATER = f"locked before the start, checksum {sha(2)[:12]}.", "worked out later from what was known before the start, so it proves nothing"
EARLY = "In the first 3 rounds of a season the model was worse than its simple baseline (invented)."
faulty = forecast()
faulty["drivers"][0]["win"] = 0.9
# name: answer or HTTP status, the moment, texts that must be there, texts that must not
STATES = {
    "full": (answer(), before(days=1, hours=20), ["1 day 20 hours", "Sun, 7 Mar 2027, 18:00", "Europe/Istanbul", "15:00 UTC", "podium −11.0", "(−7.0)", "Starts five places further back.", "Not used: New parts have no effect that was ever measured.", "Not used: It names no driver of this race.", "35%", "not of Pitwall", sha(2)[:12], "used before", "2014 to 2022, the seasons that decided", "2023 to 2026, scored with the same settings", "rewritten as a whole", "38% (26% to 50%)", "−0.05 (−0.15 to +0.05)", "add up to 1.00 winners", "after Qualifying, which starts Sat, 6 Mar 2027, 20:00"], ["These data are old", "over", "do not add up"]),
    "no_state": (answer(**NOTHING, race=race(sessions=[])), before(days=66), ["66 days 0 hours", "Nothing has been gathered for this race yet", "No source has been read", "No forecast has been locked", "No weather forecast"], ["Who is likely to win", "What the news changed"]),
    "no_forecast": (answer(forecast=None, locks=[]), before(days=1, hours=20), ["no forecast has been made from them", "Not used: there is no forecast yet"], ["Who is likely to win"]),
    "early_round": (answer(forecast={**forecast("before_weekend"), "missing": [EARLY]}), before(days=1, hours=20), [EARLY], []),
    "calendar_only": (answer(**{**NOTHING, "forecast": forecast("before_weekend", news=False), "sources": [dict(name="Invented calendar", url="https://example.org/c", read_utc=before(days=60), state="ok", note=None)]}, calendar=[{**x, "has_state": False} for x in answer()["calendar"]]), before(days=5), ["No source has been read for this race yet"], ["These data are old", "was found in the sources"]),
    "stale": (answer(), before(hours=10), ["These data are old", "last read 1 day ago", "Load again"], []),
    "no_news": (answer(facts=[], weather=None, forecast={**forecast("before_weekend", news=False), "used": [], "ignored": [], "missing": []}, locks=[{k: v for k, v in x.items() if k != "forecast"} for x in answer()["locks"]]), before(days=1, hours=20), ["No news about this race was found", "No news changed this forecast", "sent no chances with these locks", "There is no weather forecast"], []),
    "failed_source": (answer(sources=FAILED, weather=None), before(days=1, hours=20), ["Invented Newspaper refused to answer.", "Invented Weather Service could not be read.", "answered 403", "at an unknown time"], []),
    "sprint_grid": (answer(race=race(sprint=True, done=WEEK), forecast={**forecast("on_the_grid", before(minutes=50), known=True), "missing": []}, sources=[{**FAILED[0], "read_utc": before(minutes=50)}]), before(minutes=30), ["Sprint weekend", "30 minutes 0 seconds", "set", "Nothing that this forecast looks for is missing"], ["These data are old"]),
    "running": (answer(race=race(done=WEEK), forecast=LOCK), iso(RACE + timedelta(minutes=40)), ["Under way", "started 40 minutes ago", LOCKED], [LATER, "These data are old", "until the start"]),
    "over": (answer(race=race(done=(*WEEK, "race")), forecast=LOCK), iso(RACE + timedelta(days=3)), ["This race is over", LOCKED, "the locked forecast"], [LATER, "These data are old", "until the start"]),
    "over_late": (answer(race=race(done=(*WEEK, "race")), forecast={**forecast("after_qualifying", iso(RACE)), "made_utc": iso(RACE + timedelta(days=3)), "from_lock": False, "sha256": None}), iso(RACE + timedelta(days=3)), [LATER], ["was locked before the start"]),
    "over_empty": (answer(**NOTHING, race=race(done=(*WEEK, "race"))), iso(RACE + timedelta(days=3)), ["Nothing was gathered before this race", "No weather forecast was stored"], []),
    "no_date": (answer(race=race(race_utc=None, sessions=[dict(name="race", start_utc=None, state="unknown")])), before(days=1, hours=20), ["No date yet", "The start time of the race is not published yet"], ["until the start", "Invalid"]),
    "day_only": (answer(race=race(race_utc="2027-03-07", sessions=[])), before(days=5), ["5 days", "until race day", "no start time yet"], ["Invalid"]),
    "faulty_sums": (answer(forecast=faulty), before(days=1, hours=20), ["These chances do not add up"], []),
    "no_race": (answer(**NOTHING, race=None, circuit_history=[]), before(days=1, hours=20), ["No race ahead"], []),
    "status_503": (503, before(days=1, hours=20), ["The calendar is not stored on this computer (invented).", "Try again"], []),
    "status_404": (404, before(days=1, hours=20), ["The calendar is not stored on this computer (invented).", "Try again"], []),
    "offline": (0, before(days=1, hours=20), ["No connection.", "does not answer"], []),
}


# Browsers word a refused request differently. Only such lines are forgiven, and only where the answer is refused on purpose. A script error is never among them.
REFUSED = re.compile(r"Failed to load resource|NetworkError|Load failed|access control checks|Cross-Origin Request Blocked|status (of|code:?) \d+|due to access control", re.I)


class Files(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}  # Windows may name them otherwise

    def end_headers(self):
        for k, v in HEADERS.items():
            self.send_header(k, v)
        super().end_headers()

    def log_message(self, *_):
        pass


def main(dist, out=None, engine="chromium"):
    sys.stdout.reconfigure(errors="replace")
    problems, audit, axe = [], {}, os.getenv("AXE")
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), partial(Files, directory=dist))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = getattr(p, engine).launch()
        for name, width, height in (("desktop", 1440, 900), ("phone", 390, 844)):
            for state, (body, now, want, never) in STATES.items():
                context = browser.new_context(viewport=dict(width=width, height=height), timezone_id="Europe/Istanbul", bypass_csp=bool(axe) and state in ("full", "over"))
                page, live, asked = context.new_page(), dict(body=body), []
                bad = lambda text, where=f"{name} {state}": problems.append(f"{where}: {text}")
                refused = not isinstance(body, dict)

                def serve(route, *, live=live, asked=asked):
                    path = route.request.url.split("/api/v1")[1]
                    asked.append(path)
                    if path == "/races":
                        return route.fulfill(json=[])
                    b = live["body"]
                    if b == 0:
                        return route.abort()
                    if isinstance(b, int):
                        return route.fulfill(status=b, json=dict(detail="The calendar is not stored on this computer (invented)."))
                    if path.startswith(("/championship", "/history/")):
                        return route.fulfill(status=204)  # another page, opened for a moment. What it shows without an answer is not looked at here
                    if path == "/health":
                        return route.fulfill(json=dict(ok=True))
                    if path == "/next/report":
                        return route.fulfill(json=REPORT)
                    if m := re.fullmatch(r"/next/2027/(\d+)", path):
                        other = {**b, **NOTHING, "race": {**race(sessions=[]), "round": int(m[1]), "name": f"Invented Grand Prix {m[1]}"}} if m[1] != "1" else b
                        return route.fulfill(json=other)
                    return route.fulfill(json=b) if path == "/next" else route.fulfill(status=404, json=dict(detail=f"Unknown path {path}"))

                page.route("**/api/v1/**", serve)
                page.on("console", lambda m, *, bad=bad, refused=refused: bad(f"console: {m.text} {m.location.get('url', '')}") if m.type == "error" and not (refused and REFUSED.search(m.text)) else None)
                page.on("pageerror", lambda e, *, bad=bad: bad(f"page error: {e}"))
                page.clock.set_fixed_time(now)
                page.goto(f"http://127.0.0.1:{PORT}/#next/2026/7/20/")
                page.get_by_role("heading", name="How good such forecasts have been").wait_for()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(150)
                text = page.locator("body").inner_text()
                [bad(f"missing text: {t}") for t in want if t not in text]
                [bad(f"text that must not be there: {t}") for t in never if t in page.locator("main").inner_text()]
                if re.search(r"NaN|undefined|Infinity|\[object", text):
                    bad("a broken value is on the page")
                if page.locator(".state").count() != (2 if refused else 0):
                    bad(f"{page.locator('.state').count()} loading or error notes")
                if (extra := page.evaluate("document.documentElement.scrollWidth - innerWidth")) > 1:
                    bad(f"page is {extra}px too wide")
                if unnamed := page.evaluate("[...document.querySelectorAll('button,select,input,a')].filter(e => !(e.labels?.length || e.innerText || e.ariaLabel)).length"):
                    bad(f"{unnamed} controls without a name")
                if out:
                    page.screenshot(path=str(Path(out) / f"{name}_{state}.png"), full_page=True)
                if state == "early_round" and page.locator(".panel", has_text="Who is likely to win").get_by_text(EARLY).count() != 1:
                    bad("the warning does not stand next to the forecast")
                if state == "full":
                    if page.evaluate("window.hit") or page.locator("main img, main script").count():
                        bad("text from outside was run or rendered as HTML")
                    links = page.locator("main a").evaluate_all("l => l.map(a => [a.href, a.rel, a.target])")
                    if not links or any(not h.startswith("https://") or r != "noopener noreferrer" for h, r, _ in links):
                        bad(f"links: {links}")
                    keyboard(page, asked)
                if state == "offline":
                    live["body"] = answer()
                    page.get_by_role("button", name="Try now").click()
                    page.get_by_role("heading", name="Invented Grand Prix 2027").wait_for()
                if axe and state in ("full", "over"):
                    page.evaluate(Path(axe).read_text(encoding="utf8"))
                    found = page.evaluate("axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }).then(r => r.violations.map(v => `${v.id}: ${v.nodes.length}, ${v.nodes[0].html.slice(0, 160)}`))")
                    audit[f"{name} {state}"] = found
                    [bad("axe " + f) for f in found]
                context.close()
        browser.close()
    server.shutdown()
    print("\n".join(problems) or f"Passed: {len(STATES)} states at 2 widths in {engine} with invented data, keyboard, links, untrusted text, back from offline")
    print("axe:", json.dumps(audit) if axe else "skipped, AXE does not name axe.min.js")
    return problems


def keyboard(page, asked):
    """Another race is chosen with the keys alone, and the way back works too."""
    first = page.get_by_role("button", name="2027, 2. Invented Grand Prix 2")
    first.focus()
    page.keyboard.press("Enter")
    page.get_by_role("heading", name="Invented Grand Prix 2 2027").wait_for()
    assert page.evaluate("location.hash") == "#next/2027/2", "the race stands in the address"
    assert "/next/2027/2" in asked, "the chosen race was asked for"
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == "Which race" and page.evaluate("scrollY") == 0, "the focus goes to the top"
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.tagName") == "SELECT", "the race list is next"
    page.get_by_label("Race", exact=True).select_option("2027/3")
    page.get_by_role("heading", name="Invented Grand Prix 3 2027").wait_for()
    page.go_back()
    page.get_by_role("heading", name="Invented Grand Prix 2 2027").wait_for()
    page.go_forward()
    page.reload()
    page.get_by_role("heading", name="Invented Grand Prix 3 2027").wait_for()
    page.get_by_role("button", name="Championship").click()
    page.get_by_role("button", name="Next race", exact=True).click()
    page.get_by_role("heading", name="Invented Grand Prix 3 2027").wait_for()
    page.get_by_role("button", name="Back to the next race").press("Enter")
    page.get_by_role("heading", name="Invented Grand Prix 2027").wait_for()
    expect(page.get_by_role("button", name="Back to the next race")).to_have_count(0)


if __name__ == "__main__":
    raise SystemExit(bool(main(*sys.argv[1:])))
