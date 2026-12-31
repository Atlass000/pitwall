"""Race day: follow a race as it happens, or a recorded one as if it did. See docs/LIVE.md.

race.py     the state of the race from messages, and the forecast after each lap
sources.py  a recorded race with the arrival order and delays of a feed
openf1.py   OpenF1's paid live access, off without the owner's own account
hub.py      one race for all pages: numbered changes over a WebSocket, start, stop and restart
"""
from .hub import router

__all__ = ["router"]
