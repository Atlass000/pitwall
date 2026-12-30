"""The mandatory Monaco scenario in a real browser against a running server. Needs the private timing data and Playwright.

python tests/browser_monaco.py [output folder] [season] [chromium|firefox|webkit] [round of another race, for example a synthetic one]
"""
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

URL = os.getenv("PITWALL_URL", "http://127.0.0.1:8765/")
SIZES = ((1920, 1080), (1536, 864), (1440, 900), (1366, 768), (1024, 768), (768, 1024), (390, 844))


def api(path):
    with urllib.request.urlopen(URL + "api/v1" + path) as r:  # noqa: S310 - fixed local address
        return json.load(r)


def main(out="monaco", season="2025", engine="chromium", rd=None):
    out, season = Path(out), int(season)
    out.mkdir(parents=True, exist_ok=True)
    rd = int(rd) if rd else next(r["round"] for r in api("/races") if r["season"] == season and r["circuit"] == "monaco")
    race, result = api(f"/races/{season}/{rd}"), api(f"/races/{season}/{rd}/result")
    laps, codes = race["laps"], race["codes"]
    known, near = race["timeline"]["at_start"], rd - 1 if rd > 1 else rd + 1  # near: another race to switch to
    log, problems, asked = [], [], []
    step = lambda name, ok=True, **more: (log.append(dict(step=name, ok=bool(ok), **more)), problems.append(name) if not ok else None, print(("ok  " if ok else "FAIL"), name, more or ""))
    with sync_playwright() as p:
        browser = getattr(p, engine).launch()
        page = browser.new_page(viewport=dict(width=1440, height=900))
        page.on("console", lambda m: problems.append("console: " + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
        page.on("request", lambda r: asked.append(r.url))
        page.on("response", lambda r: problems.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)
        lapno = lambda: page.locator(".lapno").inner_text().split()[0]
        state = lambda: page.locator("[data-state]").get_attribute("data-state")
        on_lap = lambda n: expect(page.locator(".lapno")).to_have_text(re.compile(rf"^{n} "), timeout=30000)  # the page forbids eval
        set_lap = lambda n: page.get_by_label("Lap", exact=True).fill(str(n))
        page.goto(URL)
        page.get_by_label("Season").select_option(str(season))
        page.get_by_label("Race", exact=True).select_option(str(rd))
        on_lap(1)
        step("open, season, Monaco, lap 1", lapno() == "1" and f"of {known}" in page.locator(".lapno").inner_text())
        # Every lap is watched from inside the page, so a skipped or repeated lap cannot hide.
        page.evaluate("""() => { window.seen = []; const e = document.querySelector('.clock'); const f = () => {
            const n = document.querySelector('.lapno').innerText.split(' ')[0], s = document.querySelector('[data-state]').dataset.state
            if (seen.at(-1)?.[0] !== n) seen.push([n, s, !!document.querySelector('#result'), performance.now()]) }
            f(); window.watch = new MutationObserver(f); watch.observe(document.querySelector('main'), { subtree: true, childList: true, characterData: true, attributes: true }) }""")
        page.get_by_role("button", name="Play", exact=True).click()
        page.wait_for_selector("#result", timeout=1000 * (laps + 30))
        seen = page.evaluate("(watch.disconnect(), seen)")
        step("played every lap once, in order", [int(s[0]) for s in seen] == list(range(1, laps + 1)), laps=len(seen), seconds=round((seen[-1][3] - seen[0][3]) / 1000, 1))
        by = {int(s[0]): s for s in seen}
        for n in (n for n in (30, 60, 72, 76, 77) if n < laps):
            step(f"lap {n} is a forecast lap, no result on the page", not by[n][2] and by[n][1] != "FINISHED", state=by[n][1])
        step("the lap before the flag is the last lap", by[laps - 1][1] == ("FINAL_LAP" if known == laps else "RACING"), known_distance=known)
        step(f"lap {laps} is the flag", state() == "FINISHED" and lapno() == str(laps))
        shown = [r.split("\t") for r in page.locator("#result tbody").inner_text().split("\n") if r.strip()]
        want = [[f"{r['position']}. {r['driver']}" if r["classified"] else f"– {r['driver']}", r["constructor"], str(r["laps"]), str(r["grid"] or "pit lane")] for r in result["results"]]
        step("all rows of the official result match", [r[:4] for r in shown] == want, rows=len(shown))
        step("points match", [float(r[5]) for r in shown] == [r["points"] for r in result["results"]])
        page.screenshot(path=str(out / "lap_last.png"), full_page=True)
        step("the button says it can play again", page.get_by_role("button", name="Play again from lap 1").count() == 1)
        page.get_by_role("button", name="Back one lap").click()
        expect(page.locator("#result")).to_have_count(0)
        text = page.locator("main").inner_text()
        step("back on the lap before the flag", lapno() == str(laps - 1) and ("Win probability by lap" in text) == bool(race["forecast"]) and "Official result" not in text and "Chequered" not in text)
        page.screenshot(path=str(out / "lap_before.png"), full_page=True)
        asked.clear()
        page.get_by_role("button", name="Restart").click()
        on_lap(1)
        step("restart shows lap 1", state() in ("RACING", "SAFETY_CAR", "VIRTUAL_SAFETY_CAR"))
        set_lap(40)
        for code in (codes * 3)[:40]:  # rapid driver changes
            page.get_by_role("button", name=code, exact=True).click()
        name = next(e["driver"] for e in race["entrants"] if e["code"] == code)
        page.wait_for_timeout(1500)
        step("40 rapid driver changes end on the last one", page.get_by_role("button", name=code, exact=True).get_attribute("aria-pressed") == "true" and (not race["forecast"] or name in page.locator("main").inner_text()), driver=code)
        step("no result was requested before the flag", not any(u.endswith("/result") for u in asked))
        # race switches during playback
        page.get_by_role("button", name="Play", exact=True).click()
        page.get_by_label("Race", exact=True).select_option(str(near))
        page.wait_for_timeout(1500)
        other = api(f"/races/{season}/{near}")
        step("a race change during playback resets the clock", lapno() == "1" and f"of {other['timeline']['rows'][1]['distance']}" in page.locator(".lapno").inner_text())
        # strategy and simulation from the lap before the flag
        winner = codes[race["order"][laps - 2].index(1)]
        page.goto(f"{URL}#strategy/{season}/{rd}/{laps - 1}/{winner}")
        page.reload()
        page.wait_for_load_state("networkidle")
        body = page.locator("main").inner_text()
        if race["stints"]:
            step("strategy from the last forecast lap", ("One lap is left" in body) == (known == laps) or "nothing to base a strategy on" in body)
        else:
            step("strategy without tyre data says so", "No tyre data for this race" in body)
        page.goto(f"{URL}#simulator/{season}/{rd}/{laps - 1}/{winner}")
        page.reload()
        with page.expect_response(lambda r: "/simulator/" in r.url and "lap=" in r.url) as got:
            page.reload()
        r = got.value.json()
        page.wait_for_selector("text=from lap")
        body = page.locator("main").inner_text()
        step("simulation from the last forecast lap has the laps known then", r["laps_to_go"] == known - laps + 1 and r["total"] == known and (r["stop_window"] is None) == ("No stop is possible" in body))
        step("a stop slider only when a stop is possible", (page.get_by_text("First stop on lap").count() == 0) == (known == laps))
        page.screenshot(path=str(out / "simulator_last.png"), full_page=True)
        if "SYNTHETIC" in race["race"]:
            log.append(dict(step="3D circuit", ok=None, skipped="a synthetic race has no circuit"))
        else:  # 3D circuit through the finish
            page.goto(f"{URL}#circuit/{season}/{rd}/{laps - 2}/")
            page.reload()
            page.wait_for_selector("canvas")
            page.get_by_label("Playing speed").select_option(label="3 s a lap")
            page.get_by_role("button", name="Play", exact=True).click()
            on_lap(laps)
            page.wait_for_timeout(500)
            step("3D circuit reaches the flag", state() == "FINISHED" and "takes the flag" in page.locator("main").inner_text())
            page.screenshot(path=str(out / "circuit_last.png"), full_page=True)
            step("selected lap survives a page change", page.evaluate("location.hash").split("/")[3] == str(laps))
        for w, h in SIZES:
            page.set_viewport_size(dict(width=w, height=h))
            for n in (1, laps - 1, laps):
                page.goto(f"{URL}#race/{season}/{rd}/{n}/")
                page.reload()
                page.wait_for_load_state("networkidle")
                extra = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                step(f"{w}x{h} lap {n} fits", extra <= 1 and lapno() == str(n) and not page.locator(".state.bad").count())
            page.screenshot(path=str(out / f"race_{w}x{h}.png"))
        version = browser.version
        if "SYNTHETIC" in race["race"] and rd == 1:  # the first race of all: the server rightly refuses to invent a strategy, and the browser logs that answer
            log.append(dict(step="strategy refused for the first race", ok=True))
            problems[:] = [x for x in problems if "/strategy?" not in x and "422" not in x]
        browser.close()
    report = dict(kind=("SYNTHETIC" if "SYNTHETIC" in race["race"] else "real race data") + ", real browser, real server", season=season, race=race["race"], laps=laps, engine=engine, version=version, when=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), passed=not problems, steps=log, problems=problems)
    (out / "report.json").write_text(json.dumps(report, indent=1))
    print("\nPassed" if not problems else "\nFAILED: " + "; ".join(problems), f"({len(log)} steps)")
    return problems


if __name__ == "__main__":
    raise SystemExit(bool(main(*sys.argv[1:])))
