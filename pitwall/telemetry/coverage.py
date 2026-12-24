"""What the archive really holds, per season, meeting, session, driver, endpoint and channel. Only counts, no guesses.

A stretch of more than GAP seconds without a sample is a hole. A lap is complete when it has no hole, so a file that exists proves nothing by itself.
"""
from collections import defaultdict

import numpy as np
import pandas as pd

from .plan import STUCK, epoch, spans

GAP = 2.  # seconds. In the recorded five minutes samples come every 0.24 s, and never more than 1.24 s apart
FEEDS = dict(car_data=("speed", "rpm", "n_gear", "throttle", "brake", "drs"), location=("x", "y", "z"))
MOVING = 5   # km/h
QUIET = 180  # seconds. Weather comes once a minute and live gaps every few seconds, so three minutes without either is a hole
STATES = dict(
    complete="Everything that can be checked is there",
    partial="An answer is stored, but it does not cover the whole session",
    missing="Never asked for, or the last attempt failed",
    cancelled="The session did not take place",
    not_published="The provider was asked and has nothing, or the session lies in the future",
    corrupt="A stored answer no longer matches its checksum",
    blocked="The provider or the network refused the request")
ENDPOINTS = ("drivers", "laps", "stints", "pit", "weather", "race_control", "position", "intervals", "car_data", "location")
KINDS = {"Practice 1": "practice", "Practice 2": "practice", "Practice 3": "practice", "Qualifying": "qualifying", "Sprint Qualifying": "sprint qualifying", "Sprint": "sprint", "Race": "race"}


# ---------------------------------------------------------------- samples
def holes(t):
    """Stretches without data for sorted sample times, as [from, to] rows. The time before the first and after the last sample counts too."""
    if not len(t):
        return np.array([[-np.inf, np.inf]])
    i = np.nonzero(np.diff(t) > GAP)[0]
    return np.vstack([[-np.inf, t[0]], np.column_stack([t[i], t[i + 1]]), [t[-1], np.inf]])


def lost(gaps, start, end):
    """Seconds without data in each span, and the longest single hole. Pieces of up to GAP seconds are normal spacing."""
    cut = np.minimum(gaps[:, 1], end[:, None]) - np.maximum(gaps[:, 0], start[:, None])
    cut = np.where(cut > GAP, cut, 0.)
    return cut.sum(1), cut.max(1, initial=0.)


def measure(session, laps, samples):
    """One row per car and lap of a session: how much of the lap was sampled, for both feeds and every channel. And one row per car and feed.

    `samples(feed, car)` hands over the samples of one car, so that a session never has to fit in memory.
    """
    rows, cars = [], []
    for driver, m in laps.sort_values("lap_number").groupby("driver_number"):
        streams = {feed: g.assign(t=epoch(g.date)).sort_values("t") for feed in FEEDS if len(g := samples(feed, int(driver)))}
        start = epoch(m.date_start)
        end = start + m.lap_duration.to_numpy(float)
        after = np.r_[start[1:], np.nan]
        finished = np.isfinite(end) | np.isfinite(after)
        end = np.where(np.isfinite(end), end, after)
        mine = streams.get("car_data")
        for k in np.nonzero(~finished & np.isfinite(start))[0]:  # the lap a car never finished ends where it last moved
            seen = mine.t[(mine.speed > MOVING) & mine.t.between(start[k], start[k] + STUCK)] if mine is not None else []
            end[k] = seen.max() if len(seen) else start[k]
        length = end - start
        exact = np.where(m.lap_duration.notna(), m.lap_duration, np.round(length, 3))  # the time stamps are too large for exact decimals
        row = dict(session_key=session, driver_number=int(driver), lap_number=m.lap_number.to_numpy(int), seconds=np.where(length > 0, exact, np.nan), finished=finished)
        for feed, channels in FEEDS.items():
            g = streams.get(feed)
            t = np.array([]) if g is None else g.t.to_numpy()
            with np.errstate(invalid="ignore", divide="ignore"):
                gone, longest = lost(holes(t), start, end)
                row |= {f"{feed}_samples": np.searchsorted(t, end) - np.searchsorted(t, start), f"{feed}_share": 1 - gone / length, f"{feed}_hole": longest}
                for c in channels:
                    row[c] = 1 - lost(holes(t[g[c].notna().to_numpy()] if g is not None else t), start, end)[0] / length
            if g is not None:
                low, high = np.nanmin(start), np.nanmax(end)
                inside = (t >= low) & (t <= high)
                moved = g.t[g.speed > MOVING].max() if feed == "car_data" else np.nan
                cars.append(dict(session_key=session, driver_number=int(driver), endpoint=feed, samples=len(t), first=t[0], last=t[-1], before=int((t < low).sum()), during=int(inside.sum()), after=int((t > high).sum()),
                                 holes=int(((np.diff(t) > GAP) & inside[1:] & inside[:-1]).sum()), last_moving=moved))
        rows.append(pd.DataFrame(row))
    laps = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    return laps, pd.DataFrame(cars)


# ---------------------------------------------------------------- sessions and endpoints
def reader(db):
    """Read-only access to a store outside the web server. Same form as api.query."""
    import duckdb

    def query(sql, *args):
        with duckdb.connect(str(db), read_only=True) as con:
            con.execute("SET TimeZone = 'UTC'")
            return con.execute(sql, list(args)).df()
    return query


def has(q, table):
    return bool(q("SELECT count(*) n FROM information_schema.tables WHERE table_name = ?", table).n[0])


def telemetry(q):
    """Coverage by lap and by car. An older store has no such tables, so they are worked out from its samples, one session at a time."""
    if has(q, "telemetry_laps"):
        return q("SELECT * FROM telemetry_laps"), q("SELECT * FROM telemetry_cars")
    keys = q("SELECT DISTINCT session_key FROM car_data UNION SELECT DISTINCT session_key FROM location").session_key
    out = [measure(int(k), q("SELECT * FROM laps WHERE session_key = ?", int(k)), lambda feed, car, k=k: q(f'SELECT * FROM "{feed}" WHERE session_key = ? AND driver_number = ?', int(k), car)) for k in keys]
    return tuple(pd.concat([o[i] for o in out], ignore_index=True) if out else pd.DataFrame() for i in (0, 1))


def tell(state, have=None, need=None, note=""):
    return dict(state=state, have=have, need=need, note=note)


def judge(have, need, note=""):
    """Complete when nothing is lacking. Without anything to compare with, an answer is taken as it is."""
    return tell("complete" if have >= need else "partial", int(have), int(need), note)


def races(q):
    """State of every endpoint for every Grand Prix, judged by content. {(season, round): {endpoint: {...}}}"""
    calendar = q("SELECT * FROM races WHERE session_key IS NOT NULL")
    results, laps = q("SELECT * FROM results"), q("SELECT session_key, driver_number, lap_number, date_start, lap_duration, is_pit_out_lap, source FROM laps")
    small = {t: dict(tuple(q(f'SELECT * FROM "{t}"').groupby("session_key"))) for t in ("drivers", "stints", "pit", "weather", "race_control")}
    place = q("SELECT session_key, driver_number, count(*) n FROM position GROUP BY ALL")
    seen, _ = telemetry(q)
    seen = dict(tuple(seen.groupby("session_key"))) if len(seen) else {}
    times = spans(laps, results, calendar)
    # The feed of live gaps is silent for a car in the garage, so the whole field is looked at together, between lights out and the flag.
    known = [(x["session"], x["lights"], x["finish"]) for x in times.values()]
    live = q("""WITH w AS (SELECT unnest(?::BIGINT[]) session_key, unnest(?::DOUBLE[]) low, unnest(?::DOUBLE[]) high),
                t AS (SELECT session_key, epoch(date) t, low, high FROM intervals JOIN w USING (session_key) WHERE epoch(date) BETWEEN low AND high),
                s AS (SELECT *, t - lag(t, 1, low) OVER (PARTITION BY session_key ORDER BY t) step FROM t)
                SELECT session_key, count(*) n, max(t) last, list(t - step) FILTER (step > ?) a, list(t) FILTER (step > ?) b FROM s GROUP BY 1""", *([list(c) for c in zip(*known)] or [[], [], []]), QUIET, QUIET).set_index("session_key")
    red = q("SELECT * FROM neutral WHERE kind = 'RED'")
    red = red.assign(a=epoch(red.start), b=np.nan_to_num(epoch(red["end"]), nan=np.inf))
    by = dict(tuple(laps.groupby("session_key")))
    out = {}
    for r in calendar.sort_values(["season", "round"]).itertuples():
        key, k = (int(r.season), int(r.round)), int(r.session_key)
        entry = results[(results.season == r.season) & (results["round"] == r.round)]
        started = entry[~entry.status.isin(["Did not start", "Withdrew"])]
        m, s = by.get(k, laps[:0]), times.get(key)
        e = out[key] = {}
        if len(m):
            official = dict(zip(entry.driver_number, entry.laps))
            n = m[m.lap_number <= m.driver_number.map(official)].groupby("driver_number").lap_number.nunique()
            lack = {c: int(v - n.get(d, 0)) for d, c, v in zip(entry.driver_number, entry.code, entry.laps) if v > n.get(d, 0)}
            filled = int((m.source == "jolpica").sum())
            need = int(entry.laps.sum())
            note = "; ".join([f"{len(lack)} cars lack {sum(lack.values())} laps: " + ", ".join(lack)] * bool(lack) + [f"{filled} laps are absent from OpenF1 and were filled from Jolpica, with reconstructed start times"] * bool(filled))
            e["laps"] = judge(need - sum(lack.values()) - filled, need, note)
        if (g := small["drivers"].get(k)) is not None:
            e["drivers"] = judge(len(set(started.driver_number) & set(g.driver_number)), len(started))
        if (g := small["stints"].get(k)) is not None:
            ok = {d for d, x in g.groupby("driver_number") if x.lap_start.min() <= 1 and x.lap_end.max() >= official.get(d, 0)} if len(m) else set()
            need = started[started.laps > 0].driver_number
            e["stints"] = judge(sum(d in ok for d in need), len(need))
        if (g := small["pit"].get(k)) is not None and s:
            outs = m[m.is_pit_out_lap.fillna(False).astype(bool) & (m.lap_number > 1)]
            real = g[epoch(g.date) > s["lights"] - 60]
            e["pit"] = judge(min(len(outs), len(real)), len(outs), f"{len(g) - len(real)} records were made before the start" if len(g) > len(real) else "")
        if (g := small["weather"].get(k)) is not None and s:
            t = epoch(g.date)
            t = np.sort(t[(t > s["lights"] - QUIET) & (t < s["finish"] + QUIET)])
            longest = float(np.diff(np.r_[s["lights"], t, s["finish"]]).max())
            e["weather"] = tell("complete" if longest <= QUIET else "partial", len(t), None, "" if longest <= QUIET else f"longest silence during the race {longest / 60:.0f} minutes")
        if (g := small["race_control"].get(k)) is not None:
            over = g.message.fillna("").str.upper().str.contains("CHEQUERED FLAG").any() or (g.category == "SessionStatus").any() and g.message.fillna("").str.upper().str.contains("SESSION FINISHED").any()
            e["race_control"] = tell("complete" if over else "partial", len(g), None, "" if over else "no message about the chequered flag")
        if k in set(place.session_key):
            e["position"] = judge(len(set(started.driver_number) & set(place[place.session_key == k].driver_number)), len(started))
        if k in live.index:
            x = live.loc[k]
            quiet = np.column_stack([np.r_[x.a, x["last"]], np.r_[x.b, s["finish"]]]) if isinstance(x.a, (list, np.ndarray)) else np.array([[x["last"], s["finish"]]])
            stop = red[red.session_key == k]
            parked = sum(np.clip(np.minimum(quiet[:, 1], b) - np.maximum(quiet[:, 0], a), 0, None) for a, b in zip(stop.a, stop.b))
            longest = float((np.diff(quiet, axis=1)[:, 0] - parked).max())
            e["intervals"] = tell("complete" if longest <= QUIET else "partial", int(x.n), None, f"longest silence during the race {longest / 60:.1f} minutes" if longest > QUIET else "silent while the cars were parked under a red flag" if np.any(parked) else "")
        if (g := seen.get(k)) is not None:
            g = g[g.seconds.notna()]
            for feed in FEEDS:
                need, have = g.seconds.sum(), (g.seconds * g[feed + "_share"]).sum()
                full = int((g[feed + "_hole"] == 0).sum())
                if have > 0:
                    e[feed] = tell("complete" if full == len(g) else "partial", full, len(g), f"{full} of {len(g)} laps without a hole, {100 * have / need:.1f}% of the racing time of all cars")
    return out


def matrix(q, corrupt=(), now=None):
    """The state of every session of the calendar and every endpoint.

    `corrupt` holds (endpoint, session_key) pairs of damaged answers, which only scripts/verify_data.py can know. The database is never built from a damaged answer.
    """
    now = now or pd.Timestamp.now(tz="UTC").timestamp()
    sessions = q("SELECT * FROM sessions ORDER BY date_start")
    sessions["end"] = epoch(sessions.date_end)
    asked = defaultdict(list)
    m = q("SELECT endpoint, url, records, bytes FROM manifest WHERE source = 'open'")
    m["session"] = pd.to_numeric(m.url.str.extract(r"session_key=(\d+)")[0], errors="coerce")
    for x in m.dropna(subset=["session"]).itertuples():
        asked[int(x.session), x.endpoint].append(x)
    trouble = {(int(f.session_key), f.endpoint): f for f in q("SELECT * FROM failures WHERE session_key IS NOT NULL").itertuples()} if has(q, "failures") else {}
    judged = races(q)
    calendar = q("SELECT * FROM races WHERE session_key IS NOT NULL")
    title = {int(r.session_key): (int(r.season), int(r.round), r.race) for r in calendar.itertuples()}
    meeting = {int(s.meeting_key): title[int(s.session_key)] for s in sessions.itertuples() if int(s.session_key) in title}
    out = []
    for s in sessions.itertuples():
        k = int(s.session_key)
        season, rd, race = meeting.get(int(s.meeting_key), (int(s.year), None, None))
        row = dict(season=season, round=rd, meeting=race or f"{s.location}, {'cancelled' if s.is_cancelled else 'pre-season test'}", session=s.session_name, kind=KINDS.get(s.session_name, "test"), session_key=k, start=str(pd.Timestamp(s.date_start).isoformat()), endpoints={})
        for e in ENDPOINTS:
            f = trouble.get((k, e))
            stored = asked.get((k, e), [])
            if s.is_cancelled:
                state = tell("cancelled")
            elif (e, k) in corrupt:
                state = tell("corrupt", note="does not match its SHA-256. Run DOWNLOAD again to replace it")
            elif k in title and e in judged[title[k][:2]]:
                state = judged[title[k][:2]][e]
            elif stored and sum(x.records for x in stored):
                state = tell("partial" if "date" in stored[0].url else "complete", int(sum(x.records for x in stored)), None, "answered, but there is no official count to compare with")
            elif stored or (f and f.kind == "absent"):
                state = tell("not_published", note="the provider answered that it has nothing")
            elif f and f.kind == "refused":
                state = tell("blocked", note=f"{f.detail} on {f.at[:10]}")
            elif s.end > now:
                state = tell("not_published", note="the session has not taken place yet")
            else:
                state = tell("missing", note=f"the last attempt failed: {f.detail}" if f else "")
            row["endpoints"][e] = state
        out.append(row)
    return out


def summary(rows):
    """Sessions counted by season, kind, endpoint and state."""
    out = {}
    for r in rows:
        block = out.setdefault(r["season"], {}).setdefault(r["kind"], dict(sessions=0, endpoints={}))
        block["sessions"] += 1
        for e, s in r["endpoints"].items():
            count = block["endpoints"].setdefault(e, {})
            count[s["state"]] = count.get(s["state"], 0) + 1
    return out
