"""The race workstation in a real browser: timeline, shared clock, multiview, states, accessibility and endurance.

python tests/browser_workstation.py [output folder] [parts, separated by commas]

Parts: timeline, clock, multi, circuit, access, sizes, states, endurance. Default is all of them.
PITWALL_URL names a running server. The part `states` starts and stops a server of its own on PITWALL_PORT2 (default 8774).
With PITWALL_SYNTHETIC=1 the timeline part walks the invented races of 44 to 150 laps instead of the real ones.
AXE may name an axe.min.js. Without it the part `access` skips the automatic audit and says so.
"""

import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

URL = os.getenv("PITWALL_URL", "http://127.0.0.1:8765/")
ROOT = Path(__file__).resolve().parent.parent
SIZES = ((1920, 1080), (1536, 864), (1440, 900), (1366, 768), (1024, 768), (768, 1024), (390, 844))
RACE_PAGES = ("race", "charts", "multi", "circuit", "strategy", "simulator")
# Set before the first measurement, for a machine with two shared processor cores and no graphics card. Do not move them to fit a result.
LIMITS = dict(
    replay_frame_ms_median=20, replay_frame_ms_p95=50, circuit_frame_ms_median=34, lap_paint_ms_median=50, lap_paint_ms_p95=100, heap_growth_mb=5, node_growth=50, listener_growth=5, open_timers=1
)

# Counts what the page has ordered but not yet received, and lets the test hide the window.
WATCH = """(() => {
  const open = new Set(), frames = new Set(), T = window.setTimeout, C = window.clearTimeout, R = window.requestAnimationFrame, K = window.cancelAnimationFrame, I = window.setInterval
  window.setTimeout = (f, ms, ...a) => { const id = T(() => { open.delete(id); f(...a) }, ms); open.add(id); return id }
  window.clearTimeout = (id) => { open.delete(id); C(id) }
  window.requestAnimationFrame = (f) => { const id = R((t) => { frames.delete(id); f(t) }); frames.add(id); return id }
  window.cancelAnimationFrame = (id) => { frames.delete(id); K(id) }
  let intervals = 0; window.setInterval = (...a) => { intervals++; return I(...a) }
  window.__open = () => ({ timeouts: open.size, frames: frames.size, intervals })
  window.__raf = R
  let state = 'visible'; Object.defineProperty(document, 'visibilityState', { get: () => state })
  window.__hide = (v) => { state = v ? 'hidden' : 'visible'; document.dispatchEvent(new Event('visibilitychange')) }
})()"""


def api(path, url=URL):
    with urllib.request.urlopen(url + "api/v1" + path) as r:  # noqa: S310 - a server on this computer
        return json.load(r)


class Desk:
    """A browser window with a log. Console errors, page errors and failed requests are problems unless a step expects them."""

    def __init__(self, browser, out, log, problems, size=(1440, 900), url=URL, script="", **more):
        self.out, self.log, self.problems, self.url, self.quiet = out, log, problems, url, False
        self.context = browser.new_context(viewport=dict(width=size[0], height=size[1]), **more)
        self.context.add_init_script(WATCH + ";" + script)
        self.page = p = self.context.new_page()
        p.on("console", lambda m: self.bad("console: " + m.text) if m.type == "error" else None)
        p.on("pageerror", lambda e: self.bad(f"page error: {e}"))

    def bad(self, text):
        if not self.quiet:
            self.problems.append(text)

    def step(self, name, ok=True, **more):
        self.log.append(dict(step=name, ok=bool(ok), **more))
        if not ok:
            self.problems.append(name)
            self.page.screenshot(path=str(self.out / f"FAIL_{re.sub('[^a-z0-9]+', '_', name.lower())[:50]}.png"))
        print("ok  " if ok else "FAIL", name, more or "", flush=True)

    def open(self, address):
        self.page.goto(self.url + "#" + address)
        self.page.reload()
        self.page.wait_for_load_state("networkidle")

    def lap(self):
        text = self.page.locator(".lapno").inner_text().split()[0]
        return 0 if text == "Grid" else int(text)

    def on(self, lap):
        expect(self.page.locator(".lapno")).to_have_text(re.compile(rf"^{lap or 'Grid'} "), timeout=30000)

    def button(self, name, exact=True):
        return self.page.get_by_role("button", name=name, exact=exact)

    def view(self):
        e = self.page.locator("#timeline")
        return float(e.get_attribute("data-from")), float(e.get_attribute("data-to"))

    def x(self, lap):
        """Where a lap stands on the timeline, in pixels of the window."""
        b, (a, z) = self.page.locator("#timeline").bounding_box(), self.view()
        side = 34 if b["width"] < 520 else 74
        return b["x"] + side + 13 + (lap - a) * (b["width"] - side - 26) / (z - a), b["y"] + 20

    def said(self):
        return self.page.locator(".said").inner_text()

    def shot(self, name, **more):
        self.page.screenshot(path=str(self.out / f"{name}.png"), **more)

    def close(self):
        self.context.close()


def timeline(browser, out, log, problems):
    synthetic = os.getenv("PITWALL_SYNTHETIC") == "1"
    races = [(r["season"], r["round"]) for r in api("/races")] if synthetic else [(2025, 8), (2023, 12), (2023, 14), (2026, 6)]
    for season, rd in races:
        d, f = api(f"/races/{season}/{rd}"), api(f"/replay/{season}/{rd}")
        n, rows, known, tag = d["laps"], d["timeline"]["rows"], d["timeline"]["at_start"], f"{season}/{rd}, {d['laps']} of {d['timeline']['at_start']} laps:"
        w = Desk(browser, out, log, problems)
        p, half = w.page, n // 2
        car = d["codes"][d["order"][0].index(1)]
        w.open(f"race/{season}/{rd}/{half}/{car}")
        w.on(half)
        marks = p.evaluate("[...document.querySelectorAll('#timeline svg svg > path')].slice(0, 2).map(e => (e.getAttribute('d').match(/M/g) ?? []).length)")
        numbers = p.evaluate("[...document.querySelectorAll('#timeline svg svg > text')].map(e => e.textContent).filter(t => /^\\d+$/.test(t))")
        w.step(f"{tag} a mark for every lap and the last number is the known distance", sum(marks) == known + 1 and numbers[-1] == str(known), marks=sum(marks))
        i = d["codes"].index(car)
        w.step(f"{tag} only stops so far are marked", p.locator("#timeline .stop").count() == sum(x["known"] <= half for x in f["pits"][i]))
        led = [d["codes"][o.index(1)] for o in d["order"]]
        w.step(
            f"{tag} an early end is not given away",
            p.get_by_label("Lap", exact=True).get_attribute("max") == str(known) and f"of {known}" in p.locator(".lapno").inner_text() and "not run" not in p.locator("#timeline").inner_text(),
        )
        # numbers, steps and the flag
        go = lambda lap: (p.get_by_label("Go to lap").fill(str(lap)), w.button("Go").click())
        for lap in (1, n - 1, 0, half):
            go(lap)
            w.on(lap)
        w.button("Forward one lap").click()
        w.on(half + 1)
        w.button("Back one lap").click()
        w.on(half)
        w.step(f"{tag} laps by number and one by one")
        go(n + 1 if n < known else n)
        w.on(n)
        w.step(
            f"{tag} the flag comes at lap {n}",
            p.locator("[data-state]").get_attribute("data-state") == "FINISHED"
            and (n == known or (f"The race ended after lap {n}" in w.said() and p.locator("#timeline").get_by_text("not run").count() == 1)),
        )
        w.shot(f"timeline_{season}_{rd}_flag", clip=dict(x=0, y=195, width=1440, height=190))
        # events: the button never tells whether there is another one
        states = [r["state"] for r in rows]
        first = lambda t: next((r["lap"] for r in rows if r["at"] is not None and r["at"] >= t), None)
        cautions = sorted({x for x in (first(c["start"]) for c in d["neutral"] if c["end"] is None or c["end"] > 0) if x})
        lead = [k + 1 for k in range(1, len(led)) if led[k] != led[k - 1]]
        stops = sorted({x["known"] for x in f["pits"][i]})
        for kind, want in (("lead", lead), ("mine", stops), ("caution", cautions)):
            option = p.locator(f"#jump option[value={kind}]")
            if option.is_disabled():
                w.step(f"{tag} {kind} is said to be missing", "not recorded" in option.inner_text() and not d["timeline"]["messages"])
                continue
            p.get_by_label("Jump to", exact=True).select_option(kind)
            go(1)
            got, ahead = [], p.get_by_role("group", name="Jump to an event").get_by_role("button", name=re.compile("^Next"))
            label = ahead.get_attribute("aria-label")
            for _ in range(60):
                before = w.lap()
                quiet = ahead.is_enabled() and ahead.get_attribute("aria-label") == label and not re.search(r"\d", label)
                ahead.click()
                if w.lap() == before:
                    break
                got.append(w.lap())
            w.step(f"{tag} next {kind} finds {len(want)} laps and its button gives nothing away", got == [x for x in want if x > 1] and quiet and "none after" in w.said(), laps=got)
        # zoom and move with wheel, buttons, bar and keys
        go(half)
        x, y = w.x(half)
        p.mouse.move(x, y)
        p.wait_for_timeout(300)
        p.mouse.wheel(0, -600)
        p.wait_for_timeout(150)
        a, z = w.view()
        # A wheel event reports whole pixels, and one pixel before the zoom is this many after it.
        w.step(f"{tag} the wheel zooms around the pointer", z - a < known * 0.5 and abs(w.x(half)[0] - x) <= known / (z - a), view=[a, z], off_px=round(w.x(half)[0] - x, 2))
        p.keyboard.down("Shift")
        p.mouse.wheel(0, 300)
        p.keyboard.up("Shift")
        p.wait_for_timeout(150)
        w.step(f"{tag} Shift and the wheel move the view", w.view()[0] > a)
        w.button("Show earlier laps").click()
        moved = w.view()
        w.button("Zoom in").click()
        w.button("Zoom out").click()
        bar = p.get_by_role("scrollbar", name="Laps in view")
        b = bar.bounding_box()
        p.mouse.move(b["x"] + b["width"] / 2, b["y"] + 5)
        p.mouse.down()
        p.mouse.move(b["x"] + b["width"] / 2 + 120, b["y"] + 5, steps=4)
        p.mouse.up()
        w.step(f"{tag} the bar below can be dragged", w.view()[0] > moved[0], view=list(w.view()))
        bar.focus()
        before = w.view()
        p.keyboard.press("ArrowLeft")
        w.step(f"{tag} and moved with keys", w.view()[0] < before[0] and w.lap() == half)
        go(2 if w.view()[0] > 2 else known - 2)
        a, z = w.view()
        w.step(f"{tag} the view follows the chosen lap", a <= w.lap() <= z)
        w.button("All laps").click()
        w.step(f"{tag} and shows the whole race again", w.view() == (0, known))
        # pointer
        go(half)
        x, y = w.x(10)
        p.mouse.click(x, y)
        w.on(10)
        p.mouse.move(x, y)
        p.mouse.down()
        p.mouse.move(w.x(20)[0], y, steps=5)
        w.on(20)
        p.mouse.up()
        w.step(f"{tag} click and drag choose laps")
        # keys
        p.keyboard.press("ArrowRight")
        w.on(21)
        p.keyboard.press("Shift+ArrowLeft")
        w.on(11)
        p.keyboard.press("Home")
        w.on(0)
        p.keyboard.press("End")
        w.on(n)
        p.keyboard.press("ArrowLeft")
        w.on(n - 1)
        p.keyboard.press("+")
        near = w.view()
        p.keyboard.press("0")
        w.step(f"{tag} keys step, jump and zoom", near[1] - near[0] < known and w.view() == (0, known), states=sorted(set(states)))
        w.close()
        # a finger
        t = Desk(browser, out, log, problems, size=(390, 844), has_touch=True, is_mobile=True)
        t.open(f"race/{season}/{rd}/{half}/{car}")
        t.on(half)
        t.page.locator("#timeline").scroll_into_view_if_needed()
        cdp, (x, y) = t.context.new_cdp_session(t.page), t.x(15)
        touch = lambda kind, *at: (cdp.send("Input.dispatchTouchEvent", dict(type=kind, touchPoints=[dict(x=a, y=b, id=k) for k, (a, b) in enumerate(at)])), t.page.wait_for_timeout(40))
        touch("touchStart", (x, y))
        touch("touchEnd")
        w1 = t.lap()
        touch("touchStart", (x, y))
        [touch("touchMove", (x + k * 12, y)) for k in range(1, 8)]
        touch("touchEnd")
        w2 = t.lap()
        touch("touchStart", (150, y))
        touch("touchStart", (150, y), (190, y))
        [touch("touchMove", (150 - 8 * k, y), (190 + 8 * k, y)) for k in range(1, 8)]
        touch("touchEnd")
        t.step(f"{tag} a finger taps, drags and pinches", abs(w1 - 15) <= 1 and w2 > w1 + 5 and t.lap() == w2 and t.view()[1] - t.view()[0] < known * 0.7, laps=[w1, w2], view=list(t.view()))
        t.shot(f"timeline_{season}_{rd}_phone")
        t.close()


def clock(browser, out, log, problems):
    w = Desk(browser, out, log, problems)
    p = w.page
    tab = lambda name: p.get_by_role("navigation", name="Pages in this area").get_by_role("button", name=name, exact=True)
    w.open("race/2025/8/5/NOR")
    p.get_by_label("Playing speed").select_option(label="2 laps/s")
    w.button("Play").click()
    laps, most, still = [w.lap()], 0, True
    for name in ("Charts by lap", "Multiview", "Circuit in 3D", "Strategy", "What if", "Race replay"):
        tab(name).click()
        for _ in range(6):
            p.wait_for_timeout(200)
            laps.append(w.lap())
            most = max(most, p.evaluate("__open().frames"))
        still &= w.button("Pause").count() == 1 and "NOR" in p.evaluate("location.hash + ' '") or name != "Race replay"
    w.step(
        "the replay runs on through all six race pages, with one timer",
        laps == sorted(laps) and laps[-1] > laps[0] + 10 and most <= LIMITS["open_timers"] and still,
        laps=[laps[0], laps[-1]],
        frames_ordered=most,
    )
    p.evaluate("__hide(true)")
    p.wait_for_timeout(200)
    a = w.lap()
    p.wait_for_timeout(1800)
    b, waiting = w.lap(), p.evaluate("__open().frames")
    p.evaluate("__hide(false)")
    p.wait_for_timeout(700)
    w.step("a hidden window stops the clock, and it does not catch up", a == b and waiting == 0 and b <= w.lap() <= b + 3, laps=[a, b, w.lap()])
    p.get_by_role("navigation", name="Areas").get_by_role("button", name="Season").click()
    p.wait_for_timeout(300)
    w.step("leaving the race pages pauses it", p.evaluate("__open().frames") == 0)
    p.go_back()
    expect(p.locator(".lapno")).to_be_visible()
    w.step("the back button returns to the race page, paused", w.button("Play").count() == 1 and p.evaluate("location.hash").startswith("#race/2025/8/"))
    # answers that come late, in the wrong order
    held = []
    hold = lambda route: held.append(route)
    p.route("**/api/v1/races/2024/8", hold)
    seen = """() => { window.titles = []; new MutationObserver(() => titles.push([document.querySelector('.lapno')?.innerText, document.querySelectorAll('tr.pick').length, location.hash])).observe(document.body, { subtree: true, childList: true, characterData: true }) }"""
    p.evaluate(seen)
    p.get_by_label("Season").select_option("2024")
    p.get_by_label("Race", exact=True).select_option("8")
    p.wait_for_timeout(300)
    w.step("while a race loads, no other race is on show", p.locator(".state").count() == 1 and p.locator("tr.pick").count() == 0 and len(held) == 1)
    p.get_by_label("Race", exact=True).select_option("14")  # Belgium, 44 laps
    expect(p.locator(".lapno")).to_contain_text("of 44")
    for r in held:
        try:
            r.continue_()
        except Exception as e:  # noqa: BLE001 - the page has hung up, which is what should happen
            print("     (the page had already hung up:", type(e).__name__, ")")
    p.wait_for_timeout(800)
    bad = [x for x in p.evaluate("titles") if x[2].startswith("#race/2024/14") and x[0] and "of 78" in x[0]]
    w.step("the late race is never painted", not bad and "of 44" in p.locator(".lapno").inner_text())
    p.unroute("**/api/v1/races/2024/8")
    w.open("race/2025/8/40/NOR")
    held.clear()
    p.route("**/explain?**", hold)
    for code in ("LEC", "PIA", "VER", "HAM"):
        w.button(code).first.click()
        p.wait_for_timeout(350)
    waiting = len(held)
    held[0].continue_()
    p.wait_for_timeout(1200)
    asked = [re.search("code=([A-Z]{3})", r.request.url).group(1) for r in held]
    held[-1].continue_()
    p.get_by_role("heading", name=re.compile("What moved the win forecast")).wait_for()
    shown, want = p.get_by_role("heading", name=re.compile("What moved")).inner_text(), api("/races/2025/8/explain?code=HAM&lap=40&back=3")
    pc = lambda v: "<1%" if 0 < v < 0.01 else f"{round(100 * v)}%"
    w.step(
        "one explanation is asked at a time, and only the last driver's is painted",
        waiting == 1 and asked == ["LEC", "HAM"] and pc(want["before"]) in shown and pc(want["after"]) in shown and p.get_by_role("heading", name="Lewis Hamilton").count() == 1,
        asked=asked,
    )
    w.close()


def multi(browser, out, log, problems):
    w = Desk(browser, out, log, problems)
    p = w.page
    slots = lambda: p.locator(".slot > .head > select").evaluate_all("e => e.sort((a, b) => a.ariaLabel < b.ariaLabel ? -1 : 1).map(x => x.value)")
    w.open("multi/2025/8/45/NOR")
    for n in (2, 3, 4):
        w.button(str(n)).click()
        w.step(f"{n} panels", len(slots()) == n == len(set(slots())))
    kinds = p.get_by_label("Panel 1", exact=True).locator("option").evaluate_all("e => e.map(x => x.value)")
    for k in kinds:
        p.get_by_label("Panel 1", exact=True).select_option(k)
        p.wait_for_load_state("networkidle")
        p.wait_for_timeout(350)
        body = p.locator(".slot").first.locator(".body")
        w.step(f"panel {k} has content", slots()[0] == k and len(set(slots())) == 4 and not p.locator(".state.bad").count() and (body.locator("svg, canvas, table, li, .facts").count() > 0))
    for k, id_ in enumerate(("order", "places", "circuit", "stints"), 1):
        p.get_by_label(f"Panel {k}", exact=True).select_option(id_)
    share = lambda name: int(p.get_by_role("separator", name=name).get_attribute("aria-valuenow"))
    col, b = "Size of the first column", p.get_by_role("separator", name="Size of the first column").bounding_box()
    before, wide = share(col), p.locator(".slot").first.bounding_box()["width"]
    p.mouse.move(b["x"] + 7, b["y"] + b["height"] / 2)
    p.mouse.down()
    p.mouse.move(b["x"] + 207, b["y"] + 40, steps=5)
    p.mouse.up()
    dragged = share(col)
    w.step("the columns can be dragged", dragged > before + 10 and p.locator(".slot").first.bounding_box()["width"] > wide + 150, share=[before, dragged])
    p.get_by_role("separator", name=col).focus()
    p.keyboard.press("ArrowLeft")
    p.keyboard.press("Shift+ArrowLeft")
    keyed = share(col)
    p.keyboard.press("Home")
    low = share(col)
    p.keyboard.press("End")
    high = share(col)
    p.keyboard.press("Enter")
    w.step("and sized with keys", keyed == dragged - 12 and (low, high, share(col)) == (20, 80, 50), share=keyed)
    row = p.get_by_role("separator", name=re.compile("^Height of")).first
    row.focus()
    [p.keyboard.press("ArrowDown") for _ in range(5)]
    w.step("rows too", int(row.get_attribute("aria-valuenow")) >= 58)
    p.get_by_label("Save as").fill("  Atlas   test ")
    w.button("Save").click()
    was = slots()
    w.button("Reset").click()
    w.step("reset brings the first layout back", slots() == ["order", "win", "circuit", "control"])
    p.get_by_label("Layout").select_option("Atlas test")
    p.reload()
    p.wait_for_load_state("networkidle")
    w.step("a named layout survives a reload", slots() == was and p.get_by_label("Layout").input_value() == "Atlas test" and share("Size of the first column") == 50)
    # all panels on one lap while it plays
    p.get_by_label("Playing speed").select_option(label="2 laps/s")
    w.button("Play").click()
    ok = True
    for _ in range(12):
        p.wait_for_timeout(230)
        got = p.evaluate(
            "[document.querySelector('.lapno').innerText, ...[...document.querySelectorAll('.slot svg[role=img], .slot canvas')].map(e => e.getAttribute('aria-label'))].map(t => +(t.match(/lap (\\d+)/) ?? t.match(/^(\\d+)/))[1])"
        )
        ok &= len(got) == 4 and len(set(got)) == 1
    w.button("Pause").click()
    w.step("all panels show the lap of the clock at every moment", ok, last=got)
    w.shot("multiview")
    w.button("Full screen").click()
    p.wait_for_timeout(400)
    w.step("the page fills the screen", p.evaluate("!!document.fullscreenElement") and p.locator(".multi.full .wall").bounding_box()["height"] > 600 and p.locator(".lapno").is_visible())
    p.keyboard.press("Escape")
    p.evaluate("document.fullscreenElement && document.exitFullscreen()")  # a test browser has no window that would act on the key
    expect(p.locator(".multi.full")).to_have_count(0)
    w.button("Full screen: Positions by lap").click()
    p.wait_for_timeout(400)
    one = p.locator(".slot").count()
    p.keyboard.press("ArrowRight")
    w.step("one panel fills the screen and the clock still works", one == 1 and p.locator(".lapno").is_visible() and w.lap() == got[0] + 1)
    w.shot("multiview_one_panel")
    w.button("Leave full screen", exact=True).first.click()
    expect(p.locator(".slot")).to_have_count(4)
    w.button("Delete Atlas test").click()
    w.step("a named layout can be deleted", p.get_by_label("Layout").locator("option", has_text="Atlas test").count() == 0)
    p.evaluate('localStorage.setItem(\'pitwall.layouts.1\', \'{"now":{"panels":["x"],"split":"y"}}\')')
    p.reload()
    p.wait_for_load_state("networkidle")
    w.step("a damaged store gives the first layout", slots() == ["order", "win", "circuit", "control"])
    w.open("multi/2025/8/78/NOR")
    w.step(
        "at the flag the order panel holds the official result, without the label predicted",
        p.locator(".slot #result").count() == 1 and "predicted" not in p.locator(".slot").first.locator(".tags").inner_text(),
    )
    w.close()
    b = Desk(browser, out, log, problems, script="Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('denied', 'SecurityError') } })")
    b.open("multi/2025/8/45/NOR")
    b.button("2").click()
    b.step("a browser that stores nothing still works and says so", b.page.locator(".slot").count() == 2 and "does not let Pitwall store" in b.page.locator("main").inner_text())
    b.close()


def circuit(browser, out, log, problems):
    w = Desk(browser, out, log, problems)
    p = w.page
    cars = api("/circuit/cars/2025/8")
    picture = lambda: p.evaluate(
        "(() => { const c = document.querySelector('canvas'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let h = 0, n = 0; for (let i = 0; i < d.length; i += 4) { h = (h * 31 + d[i] * 3 + d[i + 1] * 5 + d[i + 2]) | 0; if (d[i + 1] > 90) n++ } return [h, n] })()"
    )
    w.open("circuit/2025/8/76/HAM")
    p.wait_for_timeout(300)
    gone = lambda lap: [c["code"] for c, b in zip(cars["cars"], cars["behind"][lap - 1]) if b is None]
    w.step("cars without times are named and not drawn", all(c in p.locator(".under").inner_text() for c in gone(76)) and gone(76) != [], out=gone(76))
    w.step(
        "the picture is labelled as estimated", p.locator(".panel", has=p.locator("canvas")).locator(".tag.estimated").count() == 1 and "Estimated from the gaps" in p.locator(".under").inner_text()
    )
    a = picture()
    p.get_by_label("Playing speed").select_option(label="3 s a lap")
    w.button("Play").click()
    p.wait_for_timeout(700)
    b = picture()
    w.on(78)
    p.wait_for_timeout(300)
    end = picture()
    p.wait_for_timeout(400)
    rows = p.locator("table").first.locator("tbody tr").all_inner_texts()
    want = sorted((b, c["code"]) for c, b in zip(cars["cars"], cars["behind"][-1]) if b is not None)
    w.step(
        "the cars move, stop at the flag, and stand in the order of the line",
        a != b and b[1] > 1000 and end == picture() and [re.search(r"[A-Z]{3}", r).group() for r in rows[: len(want)]] == [c for _, c in want] and "takes the flag" in p.locator("main").inner_text(),
        cars=len(want),
    )
    w.shot("circuit_flag")
    lapped = [r for r in rows if "lap" in r]
    w.step("lapped cars are listed with whole laps", len(lapped) == sum(b >= 1 for b, _ in want), lapped=len(lapped))
    w.button("Play again", exact=False).click()
    p.wait_for_timeout(500)
    p.get_by_label("Race", exact=True).select_option("13")
    expect(p.get_by_role("heading", name=re.compile("Spa"))).to_be_visible()
    w.step("another race during play starts at lap 1 and waits", w.lap() == 1 and w.button("Play").count() == 1 and p.evaluate("__open().frames") == 0)
    p.get_by_label("Camera").select_option("car")
    w.button("Play").click()
    p.wait_for_timeout(900)
    a = picture()
    p.evaluate("__hide(true)")
    p.wait_for_timeout(250)
    b = picture()
    p.wait_for_timeout(900)
    c = picture()
    p.evaluate("__hide(false)")
    p.wait_for_timeout(500)
    w.step("following a car works, and a hidden window draws nothing", a != b == c != picture())
    p.get_by_label("Playing speed").select_option(label="5 laps/s")
    p.wait_for_timeout(250)
    w.step("at high speed the page says that cars are drawn at lap ends only", "drawn at each lap end only" in p.locator(".under").inner_text())
    w.close()
    r = Desk(browser, out, log, problems, reduced_motion="reduce")
    p = r.page
    r.open("circuit/2025/8/30/NOR")
    p.get_by_label("Playing speed").select_option(label="3 s a lap")
    r.button("Play").click()
    p.wait_for_timeout(400)
    a = picture()
    p.wait_for_timeout(1200)
    same = a == picture()
    r.on(32)
    p.wait_for_timeout(100)
    r.step("with reduced motion the cars step from lap to lap", same and a != picture())
    r.close()


def access(browser, out, log, problems):
    w = Desk(browser, out, log, problems)
    p = w.page
    w.open("race/2025/8/30/NOR")
    p.evaluate("document.body.focus()")
    ring = "(() => { const e = document.activeElement, box = e.matches('.ghost') ? e.closest('.line') : e, s = getComputedStyle(box); return [e.getAttribute('aria-label') || e.labels?.[0]?.innerText || e.innerText || e.tagName, s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2] })()"
    way = []
    for _ in range(36):
        p.keyboard.press("Tab")
        way.append(p.evaluate(ring))
    names = [n for n, _ in way]
    w.step("every stop of the Tab key shows where it is", all(ok for _, ok in way), stops=len(way), hidden=[n for n, ok in way if not ok])
    w.step(
        "the Tab key reaches the timeline and every control of the clock",
        all(any(n.startswith(x) for n in names) for x in ("Lap", "Laps in view", "Zoom in", "Play", "Forward one lap", "Playing speed", "Restart", "Go to lap", "Jump to", "Next", "Keys")),
    )
    p.get_by_label("Lap", exact=True).focus()
    p.keyboard.press("Space")
    expect(w.button("Pause")).to_be_visible()
    p.keyboard.press("Space")
    expect(w.button("Play")).to_be_visible()
    p.keyboard.press("?")
    expect(p.locator("#keyhelp")).to_be_visible()
    w.shot("keys")
    p.get_by_label("Single letters").uncheck()
    p.get_by_label("Lap", exact=True).focus()
    lap = w.lap()
    p.keyboard.press("s")
    same = w.lap() == lap
    p.keyboard.press("ArrowRight")
    w.step("Space, the list of keys, and a switch for single letters", same and w.lap() == lap + 1)
    p.get_by_label("Single letters").check()
    for key, kind in (("s", "Pit stop, any car"), ("c", "Caution"), ("l", "New leader")):
        p.get_by_label("Go to lap").fill("1")
        p.keyboard.press("Enter")
        p.keyboard.press(key)
        w.step(f"key {key}: {kind.lower()}", w.lap() > 1 or "none after" in w.said(), said=w.said())
    p.keyboard.press("g")
    p.wait_for_timeout(50)
    p.keyboard.type("33")
    p.keyboard.press("Enter")
    w.on(33)
    w.step("a lap by number with keys only")
    charts = numbers = 0
    unnamed = []
    for view in RACE_PAGES + ("championship", "tyres", "drivers", "models", "statistics", "wing", "engineering", "telemetry", "forecasts"):
        w.open(f"{view}/2025/8/40/NOR")
        p.wait_for_timeout(200)
        charts += p.locator(".chart > svg").count()
        numbers += p.locator(".chart > .numbers").count()
        unnamed += [
            f"{view}: {t}"
            for t in p.evaluate(
                "[...document.querySelectorAll('button,select,input,[role=separator],[role=scrollbar],[role=img],canvas')].filter(e => !(e.labels?.length || e.innerText?.trim() || e.ariaLabel || e.getAttribute('aria-label') || e.title)).map(e => e.outerHTML.slice(0, 80))"
            )
        ]
    w.step("every chart has its numbers in a table", charts == numbers > 20, charts=charts)
    w.step("every control and picture has a name", not unnamed, unnamed=unnamed)
    w.open("charts/2025/8/40/NOR")
    p.get_by_label("Numbers: Place of every car by lap").click()
    expect(p.locator(".places .numbers tbody tr")).to_have_count(41)
    w.step("the table holds the places of every lap")
    axe = os.getenv("AXE")
    if not axe:
        log.append(dict(step="automatic accessibility audit", ok=None, skipped="AXE does not name axe.min.js"))
        print("skip automatic accessibility audit: AXE does not name axe.min.js")
    else:
        source, found = Path(axe).read_text(encoding="utf8"), {}
        for size in ((1440, 900), (390, 844)):
            p.set_viewport_size(dict(width=size[0], height=size[1]))
            for view in RACE_PAGES + ("championship", "history", "drivers", "tyres", "telemetry", "engineering", "wing", "models", "forecasts", "statistics", "research", "data"):
                w.open(f"{view}/2025/8/40/NOR")
                p.evaluate(source)
                for v in p.evaluate(
                    "axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }).then(r => r.violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, first: v.nodes[0].html.slice(0, 120), why: v.nodes[0].failureSummary.slice(0, 200) })))"
                ):
                    found.setdefault(v["id"], []).append(dict(page=view, width=size[0], **v))
        w.step("automatic audit against WCAG 2.2 A and AA, 18 pages at 2 widths", not found, violations=found)
    w.close()


def sizes(browser, out, log, problems):
    cut = "[...document.querySelectorAll('main button, main select, main input:not(.ghost), main h2')].filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.right > innerWidth + 1 || r.left < -1) && !e.closest('.scroll, .body') }).map(e => e.getAttribute('aria-label') || e.innerText || e.tagName)"
    for width, height in SIZES:
        w = Desk(browser, out, log, problems, size=(width, height), has_touch=width < 800)
        for view in RACE_PAGES:
            for lap in (45, 78):
                w.open(f"{view}/2025/8/{lap}/NOR")
                w.page.wait_for_timeout(250)
                extra, clipped = w.page.evaluate("document.documentElement.scrollWidth - innerWidth"), w.page.evaluate(cut)
                if extra > 1 or clipped or w.page.locator(".state.bad").count():
                    w.step(f"{width}x{height} {view} lap {lap} fits", False, extra=extra, clipped=clipped)
                w.shot(f"{view}_{width}x{height}_lap{lap}")
        w.step(f"{width}x{height}: six race pages at laps 45 and 78 fit")
        w.close()


def serve(port, store=None):
    env = dict(os.environ, PITWALL_PORT=str(port), **({"PITWALL_STORE": str(store)} if store else {}))
    s = subprocess.Popen([sys.executable, "-m", "pitwall.api"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603 - our own server
    for _ in range(120):
        try:
            api("/health", f"http://127.0.0.1:{port}/")
            return s
        except OSError:
            time.sleep(0.25)
    raise RuntimeError("the server did not start")


def halt(server):
    server.send_signal(signal.SIGTERM)
    server.wait(20)


def states(browser, out, log, problems):
    import shutil
    import tempfile

    port = int(os.getenv("PITWALL_PORT2", "8774"))
    server = serve(port)
    try:
        w = Desk(browser, out, log, problems, url=f"http://127.0.0.1:{port}/")
        p = w.page
        w.open("race/2025/8/40/NOR")
        halt(server)
        w.quiet = True  # the browser itself logs refused connections from here on
        w.button("LEC").first.click()
        expect(p.locator(".offline")).to_be_visible(timeout=10000)
        text = p.locator(".offline").inner_text()
        w.step("with the server gone the page says so and what to do", "does not answer" in text and "START.cmd" in text)
        w.button("Play").click()
        p.wait_for_timeout(2500)
        w.step("the loaded race plays on without a server", w.lap() >= 42 and p.locator("tr.pick").count() == 20)
        w.button("Pause").click()
        p.get_by_label("Race", exact=True).select_option("9")
        expect(p.locator(".state.bad")).to_be_visible()
        w.shot("offline")
        p.wait_for_timeout(3000)
        waits = p.evaluate("__open()")
        server = serve(port)
        expect(p.locator(".offline")).to_have_count(0, timeout=20000)
        expect(p.locator(".lapno")).to_contain_text("of 66", timeout=20000)
        w.step("when the server is back the page goes on by itself", p.locator(".state.bad").count() == 0 and waits["timeouts"] <= 1, open_timers=waits)
        w.quiet = False
        # loading, errors, partial data
        held = []
        p.route("**/api/v1/races/2025/10", lambda r: held.append(r))
        p.get_by_label("Race", exact=True).select_option("10")
        expect(p.locator(".state")).to_have_text("Loading the race…")
        w.step("loading is announced", p.locator(".state").get_attribute("role") == "status")
        held[0].continue_()
        expect(p.locator(".lapno")).to_contain_text("of 70")
        p.unroute("**/api/v1/races/2025/10")
        w.quiet = True
        p.route("**/api/v1/races/2025/12", lambda r: r.fulfill(status=500, body="Internal Server Error"))
        p.get_by_label("Race", exact=True).select_option("12")
        expect(p.locator(".state.bad")).to_contain_text("cannot read")
        p.unroute("**/api/v1/races/2025/12")
        w.button("Try again").first.click()
        expect(p.locator(".lapno")).to_contain_text("of 52")
        w.step("a broken answer is named and can be asked again")
        w.open("race/2025/39/1/")
        w.step("a race that does not exist is named", "No such race" in p.locator(".state.bad").first.inner_text())
        p.route("**/api/v1/replay/**", lambda r: r.fulfill(status=500, content_type="application/json", body='{"detail":"broken for the test"}'))
        w.open("race/2025/8/40/NOR")
        w.step("without tyre facts the order still shows, and the gap in the data is named", p.locator("tr.pick").count() == 20 and "broken for the test" in p.locator("main").inner_text())
        p.unroute("**/api/v1/replay/**")
        w.quiet = False
        w.open("race/2023/6/40/")
        text = p.locator("main").inner_text()
        w.step(
            "a race without forecast, tyres and messages says what is missing",
            all(x in text for x in ("no forecasts for 2023", "Laps since stop", "Race control messages have not been downloaded", "Weather has not been downloaded"))
            and p.locator("#timeline").get_by_text("not recorded for this race").count() == 1,
        )
        w.shot("partial_2023", full_page=True)
        w.open("charts/2023/6/40/")
        w.step("its chart of stints does not invent tyres", "Tyres were not recorded" in p.locator("main").inner_text() and p.get_by_role("heading", name="Stints of every car").count() == 1)
        w.open("strategy/2024/8/40/")
        w.step("no strategy without tyres", "No tyre data for this race" in p.locator("main").inner_text())
        w.close()
        halt(server)
        store = Path(os.getenv("PITWALL_STORE", ROOT / "local" / "store"))
        if not (store / "history.duckdb").exists():
            log.append(dict(step="a copy without timing data", ok=None, skipped="no history database"))
            return
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(store / "history.duckdb", folder)
            shutil.copytree(store / "history", Path(folder) / "history")
            server = serve(port, folder)
            w = Desk(browser, out, log, problems, url=f"http://127.0.0.1:{port}/")
            w.quiet = True
            w.page.goto(w.url)
            expect(w.page.get_by_role("heading", name="Every champion")).to_be_visible()
            w.open("race/2025/8/40/")
            text = w.page.locator("main").inner_text()
            w.open("circuit/2025/8/40/")
            w.step("a copy without timing data opens on history, explains itself and still draws circuits", "licence" in text and w.page.locator("canvas").count() == 1)
            w.close()
    finally:
        if server.poll() is None:
            halt(server)


def endurance(browser, out, log, problems):
    w = Desk(browser, out, log, problems)
    p, cdp = w.page, w.context.new_cdp_session(w.page)
    cdp.send("Performance.enable")
    cdp.send("HeapProfiler.enable")

    def read(clean=False):
        if clean:
            if p.evaluate("location.hash").startswith("#race") and not p.locator("#result").count():  # compare finished pages, not one that is still loading
                expect(p.get_by_role("heading", name=re.compile("What moved the win forecast"))).to_have_count(1)  # wait_for() would hold on to the page it saw
                expect(p.locator(".state")).to_have_count(0)
            p.wait_for_timeout(300)
            for _ in range(3):
                cdp.send("HeapProfiler.collectGarbage")
        m = {x["name"]: x["value"] for x in cdp.send("Performance.getMetrics")["metrics"]}
        return dict(heap_mb=round(m["JSHeapUsedSize"] / 1e6, 2), nodes=int(m["Nodes"]), listeners=int(m["JSEventListeners"]))

    frames = """(ms) => new Promise(done => { const at = [], stop = performance.now() + ms, f = (t) => { at.push(t); t < stop ? __raf(f) : done(at.slice(1).map((v, i) => v - at[i])) }; __raf(f) })"""
    mid = lambda v, q=0.5: round(sorted(v)[min(len(v) - 1, int(q * len(v)))], 1)
    w.open("race/2025/8/1/NOR")
    # time from the click to the first frame that shows the new lap
    paint = p.evaluate(
        """async () => { const go = document.querySelector('[aria-label="Forward one lap"]'), out = []; for (let k = 0; k < 70; k++) { const a = performance.now(); go.click(); await new Promise(f => __raf(() => { const c = new MessageChannel(); c.port1.onmessage = f; c.port2.postMessage(0) })); out.push(performance.now() - a); await new Promise(f => setTimeout(f, 60)) } return out }"""
    )
    w.step(
        "time to paint a lap",
        mid(paint) <= LIMITS["lap_paint_ms_median"] and mid(paint, 0.95) <= LIMITS["lap_paint_ms_p95"],
        laps=len(paint),
        median_ms=mid(paint),
        p95_ms=mid(paint, 0.95),
        worst_ms=round(max(paint), 1),
    )
    p.get_by_label("Playing speed").select_option(label="2 laps/s")
    w.button("Restart").click()
    w.button("Play").click()
    gaps = p.evaluate(frames, 15000)
    w.step(
        "frames of the replay page at 2 laps/s",
        mid(gaps) <= LIMITS["replay_frame_ms_median"] and mid(gaps, 0.95) <= LIMITS["replay_frame_ms_p95"],
        median_ms=mid(gaps),
        p95_ms=mid(gaps, 0.95),
        worst_ms=round(max(gaps), 1),
        per_second=round(1000 * len(gaps) / sum(gaps), 1),
    )
    w.button("Pause").click()
    p.get_by_label("Playing speed").select_option(label="10 laps/s")
    runs, peak, timers, seconds = [], 0, 0, []
    for k in range(11):  # the first one warms the page up and is not compared
        w.button("Restart").click() if w.lap() > 1 else None
        w.on(1)
        begin = time.perf_counter()
        w.button("Play").click()
        while not p.locator("#result").count():
            p.wait_for_timeout(400)
            peak, timers = max(peak, read()["heap_mb"]), max(timers, p.evaluate("__open().frames"))
        seconds.append(round(time.perf_counter() - begin, 1))
        p.wait_for_load_state("networkidle")
        runs.append(read(clean=True))
        print("     replay", k, runs[-1], seconds[-1], "s", flush=True)
    grown = {x: round(runs[-1][x] - runs[0][x], 2) for x in runs[0]}
    fits = lambda g: g["heap_mb"] <= LIMITS["heap_growth_mb"] and g["nodes"] <= LIMITS["node_growth"] and g["listeners"] <= LIMITS["listener_growth"]
    w.step(
        "10 full replays of 78 laps leave nothing behind",
        fits(grown) and timers <= LIMITS["open_timers"],
        start=runs[0],
        end=runs[-1],
        growth=grown,
        peak_heap_mb=peak,
        frames_ordered=timers,
        seconds_each=seconds[1:],
        after_each=[r["heap_mb"] for r in runs],
    )
    w.open("race/2025/8/40/NOR")
    codes = api("/races/2025/8")["codes"]
    p.wait_for_load_state("networkidle")
    change = lambda n: [w.button(codes[k % len(codes)]).first.click() for k in range(n)]
    change(20)
    p.wait_for_load_state("networkidle")
    first = read(clean=True)
    change(200)
    p.wait_for_load_state("networkidle")
    last = read(clean=True)
    grown = {x: round(last[x] - first[x], 2) for x in first}
    w.step("200 driver changes leave nothing behind", fits(grown) and p.evaluate("__open()")["timeouts"] == 0, start=first, end=last, growth=grown)
    tab = lambda name: p.get_by_role("navigation", name="Pages in this area").get_by_role("button", name=name, exact=True).click()
    names = ("Charts by lap", "Multiview", "Circuit in 3D", "Race replay")
    walk = lambda n: [(tab(names[k % 4]), p.wait_for_timeout(120)) for k in range(n)]
    walk(8)
    p.wait_for_load_state("networkidle")
    first = read(clean=True)
    walk(80)
    p.wait_for_load_state("networkidle")
    last = read(clean=True)
    grown = {x: round(last[x] - first[x], 2) for x in first}
    w.step("80 page changes leave nothing behind", fits(grown), start=first, end=last, growth=grown)
    for page, speed, limit in (("circuit", "8 s a lap", "circuit_frame_ms_median"), ("multi", "8 s a lap", None)):
        w.open(f"{page}/2025/8/20/NOR")
        for camera in ("all", "car"):
            p.get_by_label("Camera").select_option(camera)
            p.get_by_label("Playing speed").select_option(label=speed)
            w.button("Play").click()
            p.wait_for_timeout(300)
            a, gaps = read(clean=True), p.evaluate(frames, 10000)
            p.wait_for_timeout(20000 if page == "circuit" and camera == "all" else 100)
            b = read(clean=True)
            w.button("Pause").click()
            w.step(
                f"frames of {page}, camera {camera}",
                limit is None or mid(gaps) <= LIMITS[limit],
                median_ms=mid(gaps),
                p95_ms=mid(gaps, 0.95),
                worst_ms=round(max(gaps), 1),
                per_second=round(1000 * len(gaps) / sum(gaps), 1),
                heap_mb=[a["heap_mb"], b["heap_mb"]],
            )
    w.close()


PARTS = dict(timeline=timeline, clock=clock, multi=multi, circuit=circuit, access=access, sizes=sizes, states=states, endurance=endurance)


def main(out="workstation", parts=""):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    wanted, log, problems = [x for x in parts.split(",") if x] or list(PARTS), [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name in wanted:
            print(f"\n{name}")
            PARTS[name](browser, out, log, problems)
        version = browser.version
        browser.close()
    report = dict(
        kind=("SYNTHETIC races" if os.getenv("PITWALL_SYNTHETIC") == "1" else "real race data") + ", real browser, real server",
        parts=wanted,
        engine="chromium",
        version=version,
        processors=os.cpu_count(),
        limits=LIMITS,
        when=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        passed=not problems,
        steps=log,
        problems=problems,
    )
    (out / f"report_{'_'.join(wanted) if len(wanted) < len(PARTS) else 'all'}.json").write_text(json.dumps(report, indent=1))
    print("\nPassed" if not problems else "\nFAILED: " + "; ".join(problems), f"({len(log)} steps)")
    return problems


if __name__ == "__main__":
    raise SystemExit(bool(main(*sys.argv[1:])))
