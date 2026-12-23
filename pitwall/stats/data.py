"""Shared inputs: F1DB history (CC BY 4.0), caution windows and a race-level bootstrap."""
import re
from functools import lru_cache

import numpy as np
import pandas as pd

from ..etl import load
from ..history import table

NOT_STARTED = ("DNS", "DNQ", "DNPQ", "DNP", "EX")

ACCIDENT = {"collision", "collision damage", "accident", "accident damage", "accident on formation lap", "spun off", "spin", "car damaged",
            "puncture damage", "fatal accident", "fatal collision"}
OTHER = {"out of fuel", "fuel", "withdrew", "injury", "physical", "unwell", "unfit", "illness", "safety concerns", "retirement", "pit stop issue", "push start",
         "push start in pits", "received outside assistance", "wrong tyres", "tyre shortage", "technical infringements", "car underweight", "fuel sample",
         "additional brake fluid", "failed scrutineering", "missed weight check", "incorrect grid formation", "incorrect starting procedure", "reversed in pits",
         "overtaking on formation lap", "caused collision with trulli", "misled stewards"}
OTHER_START = ("illegal", "ignored", "failed to serve", "rejoined", "car raced by", "injury in", "accident in", "fatal accident in", "car damaged in")
MECHANICAL = re.compile(r"engine|gearbox|electric|suspension|brake|transmission|hydraulic|turbo|clutch|throttle|fuel (system|pressure|pump|leak|injection|cell|rig)|overheat|wheel|oil|puncture"
                        r"|power|shaft|handling|tyre|exhaust|steering|alternator|water|radiator|ignition|differential|battery|chassis|mechan|mechen|fire|injection|wing|vibration"
                        r"|distributor|undertray|spark|pneumatic|technical defect|floor|launch|electronic|coolant|drivetrain|safety (belt|switch)|traction|track rod|kers|airbox|hybrid|cooling|seat")


def classify_reason(reason):
    """F1DB reasonRetired -> 'accident', 'mechanical', 'other', or None when the car was not retired."""
    if reason is None or (isinstance(reason, float) and np.isnan(reason)) or not str(reason).strip():
        return None
    text = str(reason).strip().lower()
    if text in OTHER or text.startswith(OTHER_START):
        return "other"
    if text in ACCIDENT:
        return "accident"
    return "mechanical" if MECHANICAL.search(text) else "unlisted"


@lru_cache(maxsize=2)
def history(first=1980, last=2026):
    """One row per car that started a World Championship race."""
    r = table("results")
    r = r[r.year.between(first, last) & ~r.position_text.isin(NOT_STARTED)]
    races = table("races").set_index("id")
    d = pd.DataFrame(dict(season=r.year.astype(int), race=r.year.astype(str) + "-" + r["round"].astype(str).str.zfill(2), circuit=r.race_id.map(races.circuit_id).astype(str), position=r.position_text.astype(str),
                          driver=r.driver_id.astype(str), constructor=r.constructor_id.astype(str), laps=pd.to_numeric(r.laps), grid=r.grid_position_text.astype(object), reason=r.reason_retired.astype(object).where(r.reason_retired.notna(), None)))
    d["cause"] = d.reason.map(classify_reason)
    return d.reset_index(drop=True)


def caution_windows(race_control=None):
    """Safety car, VSC and red-flag windows with every end filled.

    Differs from etl.neutral_windows in two ways: a red flag closes an open safety car, and a red flag ends when the
    session restarts. The remaining open windows close at the chequered flag.
    """
    rc = load("race_control") if race_control is None else race_control
    rows = []
    for key, g in rc.sort_values("date").groupby("session_key"):
        start = {}

        def close(kind, when, start=start, key=key):
            if kind in start:
                rows.append((key, kind, start.pop(kind), when))
        for m in g.itertuples():
            text, flag = str(m.message).upper(), str(m.flag)
            if m.category == "SafetyCar":
                kind = "VSC" if "VSC" in text or "VIRTUAL" in text else "SC"
                if "DEPLOYED" in text:
                    if kind == "SC":
                        close("VSC", m.date)
                    start.setdefault(kind, m.date)
                elif "ENDING" in text or "IN THIS LAP" in text:
                    close(kind, m.date)
            elif flag == "RED" or text.startswith("RED FLAG"):
                close("SC", m.date)
                close("VSC", m.date)
                start.setdefault("RED", m.date)
            elif "RED" in start and (text == "SESSION STARTED" or flag == "GREEN"):
                close("RED", m.date)
            elif flag == "CHEQUERED":
                for kind in list(start):
                    close(kind, m.date)
        for kind in list(start):
            close(kind, g.date.max())
    return pd.DataFrame(rows, columns=["session_key", "kind", "start", "end"])


def race_bootstrap(frame, race, statistic, draws=400, seed=1):
    """Percentile intervals that resample whole races. `statistic` maps a frame to a float or a 1-D array."""
    rng = np.random.default_rng(seed)
    order = np.argsort(frame[race].to_numpy(), kind="stable")
    _, first, count = np.unique(frame[race].to_numpy()[order], return_index=True, return_counts=True)
    blocks = [order[a:a + n] for a, n in zip(first, count)]
    out = []
    for _ in range(draws):
        pick = rng.integers(0, len(blocks), len(blocks))
        out.append(np.asarray(statistic(frame.iloc[np.concatenate([blocks[i] for i in pick])]), float))
    return np.nanpercentile(np.array(out), [2.5, 97.5], axis=0)


def benjamini_hochberg(p):
    """Adjusted p-values controlling the false discovery rate."""
    p = np.asarray(p, float)
    order = np.argsort(p)
    q = p[order] * len(p) / np.arange(1, len(p) + 1)
    q = np.minimum(np.minimum.accumulate(q[::-1])[::-1], 1)
    out = np.empty_like(q)
    out[order] = q
    return out
