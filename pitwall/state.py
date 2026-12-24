"""One contract for race distance and race state. Pages, endpoints and simulations read lengths from here and nowhere else.

Four different numbers were once treated as one:
  scheduled   the published distance, known before the weekend
  known       the distance as known at a moment. An aborted start or an extra formation lap before lights out takes one lap off
  completed   the laps the winner has finished so far. It equals the race distance only after the flag
  forecasts   snapshots with at least one racing lap left. The snapshot at the flag is a result and never a forecast
"""
from dataclasses import dataclass
from enum import StrEnum

from .features import DELAY


class State(StrEnum):
    PRE_RACE = "PRE_RACE"
    FORMATION_LAP = "FORMATION_LAP"
    RACING = "RACING"
    SAFETY_CAR = "SAFETY_CAR"
    VIRTUAL_SAFETY_CAR = "VIRTUAL_SAFETY_CAR"
    RED_FLAG = "RED_FLAG"
    SUSPENDED = "SUSPENDED"
    RESTARTING = "RESTARTING"
    FINAL_LAP = "FINAL_LAP"
    FINISHED = "FINISHED"
    CLASSIFIED = "CLASSIFIED"


S = State
RUNNING = {S.RACING, S.SAFETY_CAR, S.VIRTUAL_SAFETY_CAR, S.FINAL_LAP}
OVER = {S.FINISHED, S.CLASSIFIED}
NEXT = {
    S.PRE_RACE: {S.FORMATION_LAP, S.RACING, S.SAFETY_CAR},  # a race can start behind the safety car
    S.FORMATION_LAP: {S.PRE_RACE, S.RACING, S.SAFETY_CAR},  # an aborted start goes back to the grid
    S.RACING: {S.SAFETY_CAR, S.VIRTUAL_SAFETY_CAR, S.RED_FLAG, S.FINAL_LAP, S.FINISHED},
    S.SAFETY_CAR: {S.RACING, S.VIRTUAL_SAFETY_CAR, S.RED_FLAG, S.FINAL_LAP, S.FINISHED},
    S.VIRTUAL_SAFETY_CAR: {S.RACING, S.SAFETY_CAR, S.RED_FLAG, S.FINAL_LAP, S.FINISHED},
    S.RED_FLAG: {S.SUSPENDED, S.RESTARTING, S.FINISHED},  # a stopped race need not be resumed
    S.SUSPENDED: {S.RESTARTING, S.FINISHED},
    S.RESTARTING: {S.RACING, S.SAFETY_CAR, S.VIRTUAL_SAFETY_CAR, S.RED_FLAG, S.FINAL_LAP, S.FINISHED},
    S.FINAL_LAP: {S.SAFETY_CAR, S.VIRTUAL_SAFETY_CAR, S.RED_FLAG, S.RACING, S.FINISHED},
    S.FINISHED: {S.CLASSIFIED},
    S.CLASSIFIED: set(),
}


class Machine:
    """Applies events in time order. An event that is not allowed from the present state is kept in `rejected`, never applied."""

    def __init__(self):
        self.state, self.log, self.rejected = S.PRE_RACE, [], []

    def to(self, state, at, why):
        if state == self.state:
            return True
        if state not in NEXT[self.state]:
            self.rejected.append(dict(at=at, state=self.state, wanted=state, why=why))
            return False
        self.state = state
        self.log.append(dict(at=at, state=state, why=why))
        return True


@dataclass
class Distance:
    """The race length as it became known. `changes` holds (seconds from lights out, laps)."""
    scheduled: int
    changes: tuple = ()

    def known(self, at=0.):
        return next((laps for t, laps in reversed(self.changes) if t <= at), self.scheduled)


SHORTER = ("ABORTED START", "EXTRA FORMATION LAP")


def distance(total, messages):
    """`messages` = [(seconds from lights out, category, text)]. Only messages before lights out can shorten the race here."""
    laps, changes = total, []
    for at, _, text in messages:
        if at < 0 and text.upper().startswith(SHORTER):
            laps -= 1
            changes.append((at, laps))
    return Distance(total, tuple(changes))


def follow(first, messages, dist, finished, neutral=()):
    """Run the state machine over one race.

    first     [lap] seconds at which the first car completed each lap
    messages  [(seconds, category, text)] from race control, empty when none were archived
    finished  True once the winner has completed the last of these laps under the flag
    neutral   used only for races whose windows came without messages
    """
    events = []  # (time, order within the same second, kind, text)
    add = lambda at, kind, text, order=5: events.append((float(at), order, kind, text))
    add(0, "lights", "lights out", 1)
    for at, category, text in messages:
        u = text.upper()
        if category == "SafetyCar" and "DEPLOYED" in u:
            add(at, "vsc" if "VSC" in u or "VIRTUAL" in u else "sc", text)
        elif category == "SafetyCar" and ("ENDING" in u or "IN THIS LAP" in u):
            add(at, "clear", text)
        elif u.startswith("RED FLAG") and at >= 0:
            add(at, "red", text, 2)
        elif u == "SESSION ABORTED" and at >= 0:
            add(at, "stopped", text, 3)
        elif u.startswith("RACE WILL RESUME"):
            add(at, "resume", text)
        elif u == "SESSION STARTED" and at > 1:
            add(at, "restart", text)
        elif at < 0 and u.startswith(("EXTRA FORMATION LAP", "FORMATION LAP(S) BEHIND")):
            add(at, "formation", text)
        elif at < 0 and u.startswith(("ABORTED START", "STARTING PROCEDURE SUSPENDED")):
            add(at, "aborted", text)
    if not messages:
        for kind, start, end in neutral:
            add(start, {"SC": "sc", "VSC": "vsc", "RED": "red"}[kind], "from the archive")
            if end is not None:
                add(end, "restart" if kind == "RED" else "clear", "from the archive")
    for k, at in enumerate(first, 1):
        add(at, "flag" if finished and k == len(first) else "lap", k, 8)
    m, lap, caution, red = Machine(), 0, None, False
    for at, _, kind, text in sorted(events, key=lambda e: e[:2]):
        if m.state in OVER:
            break
        if kind == "formation":
            m.to(S.FORMATION_LAP, at, text)
        elif kind == "aborted" and m.state == S.FORMATION_LAP:
            m.to(S.PRE_RACE, at, text)
        elif kind == "lights":
            m.to(S.RACING, at, text)
        elif kind == "red" and red:
            continue  # the feed repeats itself
        elif kind == "red":
            red, caution = True, None  # the cars park, so an open safety car period ends here
            m.to(S.RED_FLAG, at, text)
        elif kind == "stopped" and (red or m.state in RUNNING):
            if not red:
                red, caution = True, None
                m.to(S.RED_FLAG, at, text)
            m.to(S.SUSPENDED, at, text)
        elif kind == "restart" and red:
            red = False
            m.to(S.RESTARTING, at, text)
        elif kind in ("sc", "vsc"):
            caution = S.SAFETY_CAR if kind == "sc" else S.VIRTUAL_SAFETY_CAR
            if not red:
                m.to(caution, at, text)
        elif kind == "clear":
            caution = None
            if not red and m.state in (S.SAFETY_CAR, S.VIRTUAL_SAFETY_CAR):
                m.to(S.FINAL_LAP if lap == dist.known(at) - 1 else S.RACING, at, text)
        elif kind == "flag":
            lap = text
            m.to(S.FINISHED, at, "the winner completed the distance")
        elif kind == "lap":
            lap = text
            if not red:  # a caution stays on show during the last lap, `laps_to_go` tells the rest
                m.to(caution or (S.FINAL_LAP if lap == dist.known(at) - 1 else S.RACING), at, f"lap {lap} completed")
    return m


def timeline(first, messages, total, finished, neutral=(), delay=DELAY):
    """State at every snapshot: before the start, after each completed lap, and at the flag.

    Every row uses only what had been announced by its own moment, so removing later laps or messages cannot change it.
    """
    dist = distance(total, messages)
    m = follow(first, messages, dist, finished, neutral)
    at = lambda t: next((e["state"] for e in reversed(m.log) if e["at"] <= t), S.PRE_RACE)
    rows = [dict(lap=0, at=None, state=S.PRE_RACE, distance=dist.known(0.), laps_to_go=dist.known(0.), forecast=False)]
    for k, t in enumerate(first, 1):
        last = finished and k == len(first)
        known = dist.known(t)
        rows.append(dict(lap=k, at=round(float(t) + delay, 1), state=S.FINISHED if last else at(t + delay) if at(t + delay) not in OVER else at(t),
                         distance=k if last else known, laps_to_go=0 if last else max(known - k, 0), forecast=not last))
    return dict(scheduled=dist.scheduled, at_start=dist.known(0.), rows=rows, changes=[dict(at=round(a, 1), distance=n) for a, n in dist.changes],
                transitions=[dict(e, at=round(e["at"], 1)) for e in m.log], rejected=m.rejected, messages=bool(messages))


def snapshot_limits(rows):
    """First and last lap from which the rest of the race can still be simulated."""
    ok = [r["lap"] for r in rows if r["forecast"]]
    return (min(ok), max(ok)) if ok else (0, 0)
