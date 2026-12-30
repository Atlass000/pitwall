"""What stopping first, stopping together and rejoining really cost, measured on archived stops.

Every gap is a difference between two cars crossing the line at the end of the same lap. The error samples of the training races are kept,
so that an estimate comes with a range and a chance instead of one number.
"""
import numpy as np
import pandas as pd

from .features import race_arrays
from .strategy import pit_losses

NEAR = 5.   # seconds between the two cars on the lap before the first stop
REPLY = 8   # laps within which the other car must answer
TRAFFIC = 2.  # rejoining less than this behind another car means running in its wake


def wet_races():
    """Races in which anyone used wet-weather tyres. Unknown for 2023 and 2024."""
    from .etl import load
    s = load("stints")
    return set(s[s.compound.isin(["INTERMEDIATE", "WET"])].session_key)


def race_tables(laps, teams):
    """Per race: finish time of every lap, laps begun in the pits, slow laps of the field, pit loss of each stop, teams."""
    loss = pit_losses(laps)
    loss = {k: g.set_index(["driver_number", "lap_number"]) for k, g in loss.groupby("session_key")}
    for key, g in laps.groupby("session_key"):
        cars = sorted(g.driver_number.unique())
        end, _, out = race_arrays(g, cars)
        slow = np.zeros(end.shape[1] + 2, bool)
        slow[g.lap_number[g.slow_field].unique().astype(int)] = True
        first = g.iloc[0]
        together = out.sum(0) >= .95 * np.maximum(np.isfinite(end).sum(0), 1)
        yield dict(key=key, season=int(first.season), round=int(first["round"]), circuit=first.circuit, cars=cars, end=end, out=out & ~together, slow=slow, loss=loss.get(key), teams=[teams.get((int(first.season), int(first["round"]), c)) for c in cars],
                   lap=float(np.nanmedian(g.lap_duration)))


def entry_laps(out):
    """In-laps of one car: the lap before each lap begun in the pit lane."""
    return [int(k) - 1 for k in np.flatnonzero(out) if k >= 3]


def pairs(r):
    """Two cars close together, one stops, the other answers within REPLY laps on green laps. gain > 0 means that stopping first paid."""
    end, last, rows = r["end"], r["end"].shape[1] - 1, []
    stops = [entry_laps(o) for o in r["out"]]
    for e, mine in enumerate(stops):
        for s in mine:
            for o, theirs in enumerate(stops):
                q = next((x for x in theirs if x > s), None)
                if o == e or q is None or q > s + REPLY or q + 1 > last or any(s < x <= q + 1 for x in mine) or r["slow"][s - 1:q + 2].any():
                    continue
                before, after = end[o, s - 1] - end[e, s - 1], end[o, q + 1] - end[e, q + 1]
                if s >= 2 and np.isfinite(before) and np.isfinite(after) and abs(before) <= NEAR:
                    age = lambda c, x: x - max((v for v in stops[c] if v < x), default=0)
                    rows.append(dict(race=r["key"], season=r["season"], round=r["round"], circuit=r["circuit"], lap=s, wait=q - s, before=before, gain=after - before, age_first=age(e, s), age_other=age(o, s), from_behind=before < 0, team=r["teams"][e] == r["teams"][o]))
    return rows


def stacks(r):
    """Two cars of one team on the same in-lap. extra = what the second one lost more than the first."""
    rows, stops = [], [set(entry_laps(o)) for o in r["out"]]
    for a in range(len(stops)):
        for b in range(a + 1, len(stops)):
            if r["teams"][a] is None or r["teams"][a] != r["teams"][b]:
                continue
            for s in stops[a] & stops[b]:
                if s < 2 or r["loss"] is None or not np.isfinite(r["end"][[a, b], s - 1]).all():
                    continue
                first, second = (a, b) if r["end"][a, s - 1] <= r["end"][b, s - 1] else (b, a)
                try:
                    x, y = (r["loss"].loss[(r["cars"][i], s)] for i in (first, second))
                except KeyError:
                    continue
                rows.append(dict(race=r["key"], season=r["season"], round=r["round"], circuit=r["circuit"], lap=s, gap=float(r["end"][second, s - 1] - r["end"][first, s - 1]), extra=float(y - x), caution=bool(r["slow"][s] or r["slow"][s + 1])))
    return rows


def rejoin(times, own, loss, lap):
    """Where a stopping car comes out, from the moments at which every car last crossed the line on the same lap.

    `times` holds the other cars, `own` the stopping car. Returns its place among them and the gap to the next car ahead on the road, lapped cars included."""
    ahead = np.asarray(times, float) - own
    ahead = ahead[np.isfinite(ahead)]
    on_road = (loss - ahead) % lap  # a car a whole lap away is on the same piece of road
    return 1 + int((ahead < loss).sum()), float(on_road.min()) if len(on_road) else np.inf


def exits(r):
    """One row per green stop: what could be seen a lap earlier and where the car really came out."""
    end, last, rows = r["end"], r["end"].shape[1] - 1, []
    if r["loss"] is None:
        return rows
    for i, o in enumerate(r["out"]):
        for s in entry_laps(o):
            if s < 2 or s + 1 > last or not np.isfinite(end[i, [s - 1, s + 1]]).all() or r["slow"][s - 1:s + 2].any() or (r["cars"][i], s) not in r["loss"].index:
                continue
            others = np.delete(np.arange(len(end)), i)
            own = end[i, s + 1]
            cross = end[others]
            behind = own - cross[np.isfinite(cross)]
            # The projection uses the last crossing each car had made when this car finished lap s-1, moved on by whole laps.
            rows.append(dict(race=r["key"], season=r["season"], round=r["round"], circuit=r["circuit"], lap=s, now=1 + int((end[others, s - 1] < end[i, s - 1]).sum()), times=end[others, s - 1], own=end[i, s - 1], lap_time=r["lap"],
                             place=1 + int((end[others, s + 1] < own).sum()), ahead=float(behind[behind > 0].min()) if (behind > 0).any() else np.inf, loss=float(r["loss"].loss[(r["cars"][i], s)])))
    return rows


def tables(laps, results):
    teams = {(s, r, n): t for s, r, n, t in zip(results.season, results["round"], results.driver_number, results.constructor)}
    wet, a, b, c = wet_races(), [], [], []
    for r in race_tables(laps, teams):
        if r["key"] in wet:
            continue
        a += pairs(r)
        b += stacks(r)
        c += exits(r)
    return pd.DataFrame(a), pd.DataFrame(b), pd.DataFrame(c)


# ---------------------------------------------------------------- estimates of the gain of stopping first
class NoGain:
    def fit(self, p):
        self.finish(p)
        return self

    def finish(self, p):
        e, behind = p.gain.to_numpy() - self.predict(p), p.before.to_numpy() < 0
        # A car stopping first from behind gains less than one stopping from ahead, so each side keeps its own misses.
        self.error, self.side = np.sort(e), {True: np.sort(e[behind]), False: np.sort(e[~behind])}
        self.n, self.races = len(p), p.race.nunique()

    def predict(self, p):
        return np.zeros(len(p))


class OneMedian(NoGain):
    def fit(self, p):
        self.value = float(p.gain.median())
        return super().fit(p)

    def predict(self, p):
        return np.full(len(p), self.value)


class Line(NoGain):
    names: tuple[str, ...] = ("wait",)

    def fit(self, p):
        from sklearn.linear_model import HuberRegressor
        self.model = HuberRegressor(alpha=1., max_iter=1000).fit(p[list(self.names)].to_numpy(float), p.gain)
        return super().fit(p)

    def predict(self, p):
        return self.model.predict(p[list(self.names)].to_numpy(float))


class LineAges(Line):
    names = ("wait", "age_first", "age_other")


class LineGap(Line):
    """Added after the first run had shown that the plain line promises too much to a car stopping first from behind."""
    names = ("wait", "before")


GAINS = dict(no_gain=NoGain, one_median=OneMedian, line=Line, line_and_gap=LineGap, line_and_ages=LineAges)


def ahead_chance(model, p, by_side=True):
    """Chance that the car stopping first is ahead once both have stopped: the share of training errors that would carry it past."""
    need = -(p.before.to_numpy() + model.predict(p))
    share = lambda e: 1 - np.searchsorted(e, need, side="right") / len(e)
    return np.where(p.before < 0, share(model.side[True]), share(model.side[False])) if by_side else share(model.error)


def estimate(model, gap, wait, age_first, age_other):
    """One chosen pair. `gap` is negative when the car stopping first is behind."""
    p = pd.DataFrame([dict(before=gap, wait=wait, age_first=age_first, age_other=age_other)])
    g = float(model.predict(p)[0])
    low, middle, high = np.percentile(model.side[gap < 0], [10, 50, 90])
    return dict(gain_s=float(g + middle), low_s=float(g + low), high_s=float(g + high), ahead=float(ahead_chance(model, p)[0]))


# ---------------------------------------------------------------- double stack
def lane_stacks(pit, results):
    """Pairs of one team on the same lap from the pit lane records of 2025 and 2026: extra seconds in the lane for the second car.

    Cars without a recorded standstill are left out, because they only drove through behind a safety car."""
    p = pit.merge(results[["season", "round", "driver_number", "constructor"]], on=["season", "round", "driver_number"]).dropna(subset=["stop_duration"])
    p = p[p.lane_duration < 90]
    a = p.merge(p, on=["session_key", "constructor", "lap_number"], suffixes=("", "_2"))
    a = a[a.date < a.date_2]
    a = a.assign(gap=(a.date_2 - a.date).dt.total_seconds(), extra=a.lane_duration_2 - a.lane_duration, race=a.session_key)
    return a[a.gap < 60][["race", "season", "gap", "extra"]]


class NoWait:
    def fit(self, s):
        return self

    def predict(self, s):
        return np.zeros(len(s))


class MedianWait(NoWait):
    def fit(self, s):
        self.value = float(s.extra.median())
        return self

    def predict(self, s):
        return np.full(len(s), self.value)


class Queue(NoWait):
    """The second car waits until the first has left: a fixed service time minus the gap between them, never less than nothing."""

    def fit(self, s):
        grid = [(np.abs(s.extra - b - np.maximum(c - s.gap, 0)).mean(), c, b) for c in np.arange(0, 12.1, .5) for b in np.arange(-1, 1.1, .5)]
        _, self.service, self.base = min(grid)
        return self

    def predict(self, s):
        return self.base + np.maximum(self.service - s.gap.to_numpy(float), 0)


STACKS = dict(no_cost=NoWait, one_median=MedianWait, queue=Queue)
