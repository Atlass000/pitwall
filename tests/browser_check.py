"""Opens every dashboard section at desktop and phone width. Needs a running server and Playwright.

python tests/browser_check.py [output folder]
"""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = os.getenv("PITWALL_URL", "http://127.0.0.1:8765/")
VIEWS = ["race", "live", "charts", "multi", "circuit", "strategy", "plan", "simulator", "whole", "next", "championship", "history", "drivers", "fingerprint", "tyres", "telemetry", "engineering", "stint", "wing", "models", "phases", "forecasts", "statistics", "research", "data", "coverage"]


def main(out=None):
    problems = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, width, height in (("desktop", 1440, 900), ("phone", 390, 844)):
            page = browser.new_page(viewport=dict(width=width, height=height))
            page.on("console", lambda m: problems.append(f"{name} console: {m.text}") if m.type == "error" else None)
            page.on("pageerror", lambda e: problems.append(f"{name} error: {e}"))
            for view in VIEWS:
                page.goto(f"{URL}#{view}/2026/7/30/")
                page.reload()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(400)
                if page.locator(".state").count():
                    problems.append(f"{name} {view}: still loading or failed: {page.locator('.state').first.inner_text()}")
                extra = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                if extra > 1:
                    problems.append(f"{name} {view}: page is {extra}px too wide")
                unnamed = page.evaluate("[...document.querySelectorAll('button,select,input')].filter(e => !(e.labels?.length || e.innerText || e.ariaLabel)).length")
                if unnamed:
                    problems.append(f"{name} {view}: {unnamed} controls without a name")
                if out:
                    page.screenshot(path=str(Path(out) / f"{name}_{view}.png"), full_page=True)
            if name == "desktop":
                page.goto(f"{URL}#race/2025/24/10/")
                page.reload()
                page.wait_for_selector(".lapno")
                page.get_by_role("button", name="Forward one lap").click()
                assert page.locator(".lapno").inner_text().startswith("11"), "lap button"
                page.get_by_role("button", name="NOR", exact=True).click()
                page.get_by_role("heading", name="Lando Norris").wait_for()
                page.get_by_role("button", name="Compare strategies from here").click()
                page.get_by_role("heading", name="simulated plan for NOR").wait_for()
                page.locator("nav button").first.focus()
                page.keyboard.press("Tab")
                page.keyboard.press("Enter")
            page.close()
        browser.close()
    print("\n".join(problems) or f"Passed: {len(VIEWS)} sections at 2 widths, lap stepping, driver selection, strategy hand-off")
    return problems


if __name__ == "__main__":
    raise SystemExit(bool(main(*sys.argv[1:])))
