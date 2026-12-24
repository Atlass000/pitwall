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
LIMITS = dict(replay_frame_ms_median=20, replay_frame_ms_p95=50, circuit_frame_ms_median=34, lap_paint_ms_median=50, lap_paint_ms_p95=100,
              heap_growth_mb=5, node_growth=50, listener_growth=5, open_timers=1)
