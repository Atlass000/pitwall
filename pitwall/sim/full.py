"""A whole race from lights out to the flag, for a field of generic cars. Everything it produces is simulated.

`fit` reads records of earlier races only (facts.py). `Race` keeps the state of many races at once, [draw, car], and goes lap by lap:

    r = Race(p, grid, form, laps=78, draws=1000, seed=1)
    while r.on.any():
        r.begin()          # what happens on this lap: caution, weather, retirements. A strategist sees it
        r.finish(action)   # the lap is driven, then cars stop: -1 stay out, 0 to 2 a dry compound, 3 and 4 the wet ones

The luck of a lap depends on (seed, lap) and never on a decision, so two strategies meet exactly the same cautions, retirements, noise
and pit crew errors. `imagine(seed)` gives the same present with another future, which is all a planner is allowed to look at.
"""
import copy
from dataclasses import asdict, dataclass, field

import numpy as np

from ..planner import AFTER, COUNT, PLAIN, Rules
from ..season import POINTS

COMPOUNDS = ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET")
NONE, SC, VSC, RED = range(4)
KINDS = ("SC", "VSC", "RED")
FLAG, SHORTENED, TIME = "the full distance", "stopped and not resumed", "the two-hour limit"
HOLD = .5       # seconds behind a car that could not be passed
STEP = 1.       # seconds between cars in a closed-up field
BINS = np.array([0, .1, .2, .35, .5, 2])  # tyre age as a share of the distance, for the reaction to a caution
OUT = 1e6

# Points if a race is stopped for good, by share of the distance. From the 2022 sporting rules as remembered, not checked: the network is closed.
SHORT_POINTS = ((.25, (6, 4, 3, 2, 1)), (.50, (13, 10, 8, 6, 5, 4, 3, 2, 1)), (.75, (19, 14, 12, 9, 8, 6, 5, 3, 2, 1)))

# Percent of lap time lost against the right tyre. Rows: dry, wet, heavy rain. Columns: slick, intermediate, full wet. ASSUMED: six races are too few to fit it.
WRONG = np.array([[0., 4., 8.], [7., 0., 2.], [20., 3., 0.]])
TRACK = np.array([0., 12., 20.])  # percent the whole field loses in rain, ASSUMED
CLASS = np.array([0, 0, 0, 1, 2])


@dataclass
class Parameters:
    """Every number of the simulator. SOURCE says for each whether it is estimated from the archive or assumed."""
    pace: np.ndarray                 # weights of (1, grid terms, form), percent of lap time
    pace_sd: float                   # what grid and form cannot tell about race pace
    lap_sd: float
    trend: float                     # percent per lap, fuel and track together
    wear: float                      # percent per lap of tyre age
    wear_sd: float                   # spread of that rate between races, as a share of it
    start_step: float                # seconds per grid place after lap 1
    start_sd: float
    start_trouble: float             # share of cars that lose more than 12 s on lap 1
    passing: tuple                   # logit: intercept, per percent of pace advantage
    circuit_passing: dict            # odds against the average circuit
    first_caution: float             # chance that lap 2 is slow because of lap 1
    caution: float                   # per lap, without a retirement
    caution_retired: float           # a retirement brings one out
    circuit_caution: dict
    kinds: np.ndarray                # shares of SC, VSC, RED
    lengths: np.ndarray              # mean laps of each
    slow_lap: float                  # length of a slow lap against a normal one
    closed: float                    # what is left of a gap after four laps behind the safety car
    retire_first: float
    retire: float                    # per car and lap
    abandon: float                   # a red flag ends the race
    pit: dict                        # seconds by circuit
    pit_mean: float
    pit_slow: float                  # under SC or VSC
    pit_errors: np.ndarray           # real stops minus the median of their circuit
    react: np.ndarray                # chance per lap to stop in the first two laps of a caution, by tyre age
    plans: list                      # [(circuit, [[share of distance, ...] per car in grid order])] one entry per earlier race
    lap_time: dict
    lap_time_mean: float
    react_wet: float = .5            # chance per lap to change to the right kind of tyre
    wet_hazard: float = 2.           # cautions and retirements in rain against the dry
    wet_spread: float = 1.5          # lap noise in rain against the dry
    races: int = 0
    counts: dict = field(default_factory=dict)


SOURCE = dict(
    pace=("estimated", "ridge of clean-lap pace on grid and form"), pace_sd=("estimated", "robust spread of what is left. It includes time lost in traffic"),
    lap_sd=("estimated", "clean laps against the car's own average"), trend=("estimated", "fuel and track cannot be told apart"), wear=("estimated", "cars on the same lap with tyres of different age"),
    wear_sd=("estimated", "race fits, so it includes their error"), start_step=("estimated", "gaps after lap 1"), start_sd=("estimated", "gaps after lap 1"), start_trouble=("estimated", "gaps after lap 1"),
    passing=("estimated", "neighbours within 1.5 s"), circuit_passing=("estimated", "steadied by 5 expected passes"), first_caution=("estimated", "slow laps"), caution=("estimated", "slow laps, which include heavy rain"),
    caution_retired=("estimated", "slow laps next to a retirement"), circuit_caution=("estimated", "steadied by 3 expected cautions"), kinds=("estimated", "2025 and later, steadied by an assumed 5 : 5 : 0.5"),
    lengths=("estimated", "2025 and later, steadied by assumed 5, 2 and 2 laps"), slow_lap=("estimated", "slow laps"), closed=("estimated", "gaps behind the safety car"),
    retire_first=("estimated", "results"), retire=("estimated", "results"), abandon=("assumed", "no red flag of the archive ended a race. Half a case in ten is added"),
    pit=("estimated", "lap times around a stop, steadied by 8 stops"), pit_mean=("estimated", "the same"), pit_slow=("estimated", "the same, against the slow field"), pit_errors=("measured", "real stops, drawn as they are"),
    react=("estimated", "stops in the first two slow laps"), plans=("measured", "stop laps of real races, drawn race by race"), lap_time=("measured", "median clean lap"), lap_time_mean=("measured", "median clean lap"),
    react_wet=("assumed", "no fit"), wet_hazard=("assumed", "no fit"), wet_spread=("assumed", "no fit"))


def inputs(grid, form):
    g = np.asarray(grid, float)
    return np.column_stack([np.log1p(g), g / 10, form])


def fit(records, spread=1., ease=1.):
    """`records` must hold races before the simulated one only. `spread` and `ease` are the two settings of the test plan."""
    from sklearn.linear_model import LogisticRegression, Ridge
    F = list(records)
    cat = lambda name: np.concatenate([np.asarray(f[name], float) for f in F])
    med = lambda name: float(np.nanmedian([f[name] for f in F]))
    x, y, w = [], [], []
    for f in F:
        ok = np.isfinite(f["pace"])
        x.append(inputs(f["grid"], f["form"])[ok])
        y.append(f["pace"][ok] - np.median(f["pace"][ok]) if ok.any() else f["pace"][ok])
        w.append(np.full(ok.sum(), 20 / max(ok.sum(), 1)))
    x, y, w = np.concatenate(x), np.clip(np.concatenate(y), -3, 3), np.concatenate(w)
    centre, scale = x.mean(0), x.std(0) + 1e-9
    m = Ridge(alpha=20.).fit((x - centre) / scale, y, sample_weight=w)
    pace = np.r_[m.intercept_ - (centre / scale) @ m.coef_, m.coef_ / scale]
    left = y - np.column_stack([np.ones(len(x)), x]) @ pace
    robust = lambda v: float(1.4826 * np.median(np.abs(v - np.median(v))))
    # Start: gaps after lap 1, races whose first lap was timed normally.
    g, place = cat("first_gap"), cat("grid")
    ok = np.isfinite(g) & (g < 60)
    step = float(np.median(g[ok & (place > 0)] / place[ok & (place > 0)]))
    off = g[ok] - step * place[ok]
    px, py = np.clip(cat("pass_x"), -2, 2)[:, None], cat("pass_y")
    lr = LogisticRegression(C=1.).fit(px, py)
    expected = lr.predict_proba(px)[:, 1]
    at = np.concatenate([[f["circuit"]] * len(f["pass_y"]) for f in F])
    circuits = sorted({f["circuit"] for f in F})
    passing = {c: float((py[at == c].sum() + 5) / (expected[at == c].sum() + 5)) for c in circuits}
    # Cautions. Lap 1 trouble shows as a slow lap 2. Later ones either sit next to a retirement or come on their own.
    n1 = later = beside = quiet = cases = 0
    seen, length = np.array([5., 5., .5]), np.array([5., 2., 2.]) * 5
    weight, own, green = np.full(3, 5.), {c: 0. for c in circuits}, {c: 0. for c in circuits}
    for f in F:
        gone = np.array([k for k in f["retired"].values() if k > 2])
        starts = [a for a, _, _ in f["cautions"]]
        n1 += any(a <= 2 for a in starts)
        for a in (a for a in starts if a > 2):
            later += 1
            own[f["circuit"]] += 1
            if len(gone) and np.abs(gone - a).min() <= 1:
                beside += 1
            else:
                quiet += 1
        cases += len(gone)
        green[f["circuit"]] += (~f["slow"]).sum()
        for _, n, kind in f["cautions"]:
            if kind in KINDS:
                j = KINDS.index(kind)
                seen[j] += 1
                weight[j] += 1
                length[j] += n
    rate = later / max(sum(green.values()), 1)
    circuit_caution = {c: float((own[c] + 3) / (green[c] * rate + 3)) for c in circuits}
    first = sum(sum(k == 1 for k in f["retired"].values()) for f in F)
    gone = sum(len(f["retired"]) for f in F)
    # Stops.
    loss, slow = (np.concatenate([f["losses"][j] for f in F]) for j in (0, 1))
    where = np.concatenate([[f["circuit"]] * len(f["losses"][0]) for f in F])
    overall = float(np.median(loss[~slow]))
    pit = {}
    for c in circuits:
        v = loss[(where == c) & ~slow]
        pit[c] = float((np.median(v) * len(v) + overall * 8) / (len(v) + 8)) if len(v) else overall
    errors = loss[~slow] - np.array([pit[c] for c in where[~slow]])
    age, came = np.concatenate([np.array(f["react"], float).reshape(-1, 2) for f in F]).T
    cell = np.digitize(age, BINS[1:-1])
    react = np.array([(came[cell == j].sum() + 1) / ((cell == j).sum() + 10) for j in range(len(BINS) - 1)])
    wear, known = med("wear"), [f for f in F if np.isfinite(f["wear"])]
    bunch = cat("bunch")
    red = seen[2] - .5
    lap_time = {c: float(np.median([f["typical"] for f in F if f["circuit"] == c])) for c in circuits}
    return Parameters(
        pace=pace, pace_sd=robust(left) * spread, lap_sd=robust(cat("noise")), trend=med("trend"), wear=max(wear, .01), wear_sd=min(robust(np.array([f["wear"] for f in known])) / max(wear, .01), .5),
        start_step=step, start_sd=robust(off), start_trouble=float((off > 12).mean()), passing=(float(lr.intercept_[0] + np.log(ease)), float(lr.coef_[0, 0])), circuit_passing=passing,
        first_caution=float((n1 + 1) / (len(F) + 4)), caution=float(quiet / max(sum(green.values()), 1)), caution_retired=float((beside + 1) / (cases + 4)), circuit_caution=circuit_caution,
        kinds=seen / seen.sum(), lengths=length / weight, slow_lap=min(med("slow_ratio"), 2.), closed=float(np.median(bunch)) if len(bunch) > 20 else .25,
        retire_first=float(first / sum(f["cars"] for f in F)), retire=float((gone - first) / sum(f["car_laps"] for f in F)), abandon=float(.5 / (red + 10)),
        pit=pit, pit_mean=overall, pit_slow=float(np.median(loss[slow])), pit_errors=np.clip(errors, -5, 30), react=react, plans=[plans(f) for f in F], lap_time=lap_time, lap_time_mean=float(np.median([f["typical"] for f in F])),
        races=len(F), counts=dict(passes=int(py.sum()), chances=len(py), cautions=later, retirements=gone, stops=len(loss)))


def plans(f):
    """Stop laps of the cars that saw the flag, as shares of the distance, front of the grid first."""
    ran = [i for i in range(f["cars"]) if i not in f["retired"]]
    order = np.argsort(f["grid"][ran])
    return f["circuit"], [[s for s, _ in f["plans"][j]] for j in order]


def odds(p, ratio):
    return p * ratio / (1 - p + p * ratio)


class Race:
    def __init__(self, p, grid, form, laps, circuit=None, draws=1000, seed=0, lap_time=None, rules=None, beta=None, weather=None, limit=7200., stop_after=None, trace=False, pace=None, bend=None):
        """grid [car] place from 0, form [car, 4] as in features.form_table.

        weather     None: not modelled, rain shows only in the stop laps drawn from real races. Otherwise [(lap, 0 dry | 1 wet | 2 heavy), ...]
        limit       seconds of racing after which the next lap is the last. None switches it off
        stop_after  the race is stopped for good after this lap
        beta        tyre costs in the order of planner.Costs.beta, percent. None: all dry compounds alike, wear from `p`
        bend        tyre wear levels off after about this many laps, as measured in docs/TYRES.md. None: a straight line
        pace        [car] percent against the field, instead of grid and form
        """
        if not isinstance(laps, (int, np.integer)) or laps < 1:
            raise ValueError("a race needs at least one lap")
        self.p, self.m, self.n, self.seed, self.circuit = p, len(grid), int(draws), int(seed), circuit
        self.scheduled, self.limit, self.rules, self.bend = int(laps), limit, rules or Rules(), bend
        self.stop_after, self.weather = stop_after, sorted(weather) if weather else None
        n, m, rng = self.n, self.m, self.rng(0)
        self.grid = np.asarray(grid, float)
        self.unit = (lap_time or p.lap_time.get(circuit, p.lap_time_mean)) / 100
        mean = np.asarray(pace, float) if pace is not None else np.column_stack([np.ones(m), inputs(grid, form)]) @ p.pace
        self.base = (mean + rng.normal(0, p.pace_sd, (n, m)))
        beta = PLAIN * [0, 1, 1, 0, 0, 0] + [0, 0, 0, p.wear, p.wear, p.wear] if beta is None else np.asarray(beta, float)
        self.beta = beta  # what everybody knows before the race
        true = np.exp(rng.normal(0, p.wear_sd, (n, 1)) - p.wear_sd ** 2 / 2)
        self.offset = np.r_[beta[1], 0., beta[2], 0., 0.]
        self.wear = np.column_stack([np.maximum(beta[3:6], 0) * true, np.full((n, 2), p.wear)])
        self.loss = p.pit.get(circuit, p.pit_mean)
        self.lap, self.on, self.why = 0, np.ones(n, bool), np.full(n, FLAG, object)
        self.last = np.full(n, self.scheduled)      # the last lap as known now
        self.time, self.clock = np.zeros((n, m)), np.zeros(n)
        self.age, self.stops, self.sets = (np.zeros((n, m), int) for _ in range(3))
        self.sets += 1
        self.running, self.gone = np.ones((n, m), bool), np.zeros((n, m))
        self.kind, self.since = np.zeros(n, int), np.zeros(n, int)
        self.sky = 0
        self.held = np.zeros((n, m), bool)
        self.lost = np.zeros((n, m))                # seconds lost to tyres, traffic and stops, for the books of an agent
        self.cautions, self.slow_laps, self.passes = (np.zeros(n, int) for _ in range(3))
        self.trace = [] if trace else None
        self.habits(rng)
        self.pits = np.zeros((n, m), bool)

    def rng(self, lap):
        return np.random.default_rng([self.seed, lap])

    def copy(self):
        """An exact twin, future included."""
        r = copy.copy(self)
        for k, v in vars(self).items():
            if isinstance(v, np.ndarray):
                setattr(r, k, v.copy())
        r.trace = None if self.trace is None else list(self.trace)
        r.luck = copy.deepcopy(getattr(self, "luck", None))
        return r

    def imagine(self, seed, repeat=1):
        """What a planner may work with: the present as everybody sees it, `repeat` times per race, with new luck.

        Everything nobody can see is drawn again: the rivals' plans, the true wear of the day and the exact pace of each car."""
        r = self.copy()
        for k, v in vars(r).items():
            if isinstance(v, np.ndarray) and v.shape[:1] == (self.n,) and k not in ("beta", "grid", "offset"):
                setattr(r, k, np.repeat(v, repeat, 0))
        r.n, r.seed, r.trace = self.n * repeat, int(seed), None
        rng = np.random.default_rng([r.seed, self.lap, 7])
        r.luck = np.random.default_rng([r.seed, self.lap, 8])
        now = {k: getattr(r, k) for k in ("tyre", "used", "wet_used")}
        r.habits(rng)
        vars(r).update(now)
        r.base = r.base + rng.normal(0, r.p.lap_sd / np.sqrt(max(self.lap - 1, 1)), r.base.shape)
        true = np.exp(rng.normal(0, r.p.wear_sd, (r.n, 1)) - r.p.wear_sd ** 2 / 2)
        r.wear = np.column_stack([np.maximum(self.beta[3:6], 0) * true, np.full((r.n, 2), r.p.wear)])
        return r

    # ------------------------------------------------------------ what rivals plan
    def habits(self, rng):
        """Every draw takes the stop laps of one real race, so the whole field tends to one stop or to two together. The same circuit counts for half where it was seen."""
        p, n, m = self.p, self.n, self.m
        here = np.array([c == self.circuit for c, _ in p.plans])
        w = np.where(here, .5 / max(here.sum(), 1), .5 / max((~here).sum(), 1)) if here.any() and not here.all() else np.ones(len(here))
        donor = rng.choice(len(here), n, p=w / w.sum())
        place = np.argsort(np.argsort(self.grid))
        jitter, lone = rng.integers(-2, 3, (n, m)), rng.uniform(.3, .6, (n, m))
        width = 8
        self.plan = np.full((n, m, width), 10 ** 6)
        table = []
        for _, cars in p.plans:
            t = np.full((max(len(cars), 1), width), np.inf)
            for i, shares in enumerate(cars):
                t[i, :len(shares[:width])] = shares[:width]
            table.append(t)
        for j in np.unique(donor):
            rows, t = donor == j, table[j]
            pick = np.clip(np.round(place * len(t) / m).astype(int) + jitter[rows], 0, len(t) - 1)
            self.plan[rows] = np.where(np.isfinite(t[pick]), np.clip(np.nan_to_num(t[pick], posinf=0) * self.scheduled, 1, max(self.scheduled - 1, 1)).round(), 10 ** 6).astype(int)
        need = max(self.rules.kinds, self.rules.sets) - 1  # nobody may plan fewer stops than the rules ask for
        for j in range(need):
            short = (self.plan < 10 ** 6).sum(2) < need
            free = self.plan.argmax(2)
            lap = np.clip(((lone + j) / need * self.scheduled).round(), 1, max(self.scheduled - 1, 1)).astype(int)
            np.put_along_axis(self.plan, free[..., None], np.where(short, lap, np.take_along_axis(self.plan, free[..., None], 2)[..., 0])[..., None], 2)
        first = rng.choice(3, (n, m), p=(.35, .55, .10))  # ASSUMED shares of soft, medium and hard at the start
        self.tyre = np.where(self.state_of_sky(1) == 0, first, 2 + self.state_of_sky(1))
        self.used = np.where(self.tyre < 3, 1 << np.minimum(self.tyre, 2), 0)
        self.wet_used = self.tyre >= 3

    def state_of_sky(self, lap):
        return 0 if self.weather is None else next((s for k, s in reversed(self.weather) if k <= lap), 0)

    def needed(self):
        """Stops a car still has to make under the tyre rules."""
        kinds = np.where(self.wet_used, 1, self.rules.kinds)
        return np.maximum(np.maximum(kinds - COUNT[self.used], 0) * (self.used > 0), self.rules.sets - self.sets).clip(0) * ~((self.used == 0) & self.wet_used)

    def next_tyre(self):
        """What a rival fits: soft for a short run, otherwise hard, and always something new while the rules ask for it. ASSUMED."""
        left = (self.last - self.lap)[:, None] / self.scheduled
        want = np.where(left < .3, 0, 2)
        missing = COUNT[self.used | (1 << want)] < np.where(self.wet_used, 1, self.rules.kinds)
        want = np.where(missing, 1, want)
        return np.where(self.sky > 0, 2 + self.sky, want)

    # ------------------------------------------------------------ one lap
    def begin(self):
        """Draw what happens on the next lap. Decisions for the end of that lap may use it, as a team would hear it on the radio."""
        if not self.on.any():
            raise RuntimeError("every race is over")
        p, n, m = self.p, self.n, self.m
        self.lap += 1
        k = self.lap
        self.luck = r = self.rng(k)
        change = self.state_of_sky(k)
        wet = p.wet_hazard if change else 1.
        u, v, w, x = r.random(n), r.random(n), r.random(n), r.random((n, m))
        hazard = min((p.retire_first if k == 1 else p.retire) * wet, 1.)
        self.out_now = self.running & (x < hazard) & self.on[:, None]
        # A caution under way may end. A new one needs a clear track.
        was = self.kind.copy()
        ends = (was > 0) & (v < 1 / np.maximum(p.lengths[np.maximum(was, 1) - 1], 1))
        ends |= was == RED  # the red flag itself lasts one lap here, the safety car laps after it follow below
        self.kind = np.where(ends, NONE, was)
        ratio = p.circuit_caution.get(self.circuit, 1.) * wet
        chance = min(p.caution * ratio, .5) + (1 - (1 - p.caution_retired) ** self.out_now.sum(1)) * (k > 1)
        chance = np.where(k == 2, np.maximum(chance, p.first_caution), chance) if k > 1 else np.zeros(n)
        new = (was == NONE) & (u < chance)
        kind = 1 + np.searchsorted(np.cumsum(p.kinds)[:-1], w)
        self.kind = np.where(new, kind, self.kind)
        self.since = np.where(new | (self.kind == 0), 0, self.since + 1)
        self.kind = np.where(was == RED, SC, self.kind)  # it restarts behind the safety car
        self.since = np.where(was == RED, 3, self.since)
        self.fresh_caution = new
        self.cautions += new & self.on
        self.slow_laps += (self.kind > 0) & self.on
        self.sky = change
        # A race may be stopped for good: the order of the lap before counts.
        end = (self.kind == RED) & new & (r.random(n) < p.abandon) & self.on
        if self.stop_after is not None and k > self.stop_after:
            end = self.on.copy()
        if end.any():
            self.close(end, SHORTENED, k - 1)
        self.running &= ~(self.out_now & self.on[:, None])
        self.gone = np.where(self.out_now & self.on[:, None], k, self.gone)
        return self

    def close(self, rows, why, last):
        self.on = self.on & ~rows
        self.last = np.where(rows, last, self.last)
        self.why = np.where(rows, why, self.why)

    def usual(self):
        """What the field does at the end of this lap, [draw, car], -1 for staying out."""
        p, k = self.p, self.lap
        u = self.luck.random((self.n, self.m))
        due = (self.plan == k).any(2)
        slow = ((self.kind == SC) | (self.kind == VSC)) & (self.since < 2)
        share = self.age / self.scheduled
        jump = slow[:, None] & (u < p.react[np.digitize(share, BINS[1:-1])]) & ~due
        # A stop under caution replaces the next planned one. The first version did so only within a quarter of the distance and made too many stops, see docs/SIMULATOR.md.
        ahead = np.where(self.plan > k, self.plan, 10 ** 6)
        i = ahead.argmin(2)
        soon = np.take_along_axis(ahead, i[..., None], 2)[..., 0]
        drop = (jump | (self.kind == RED)[:, None]) & (soon < 10 ** 6) & self.on[:, None]
        planned = np.take_along_axis(self.plan, i[..., None], 2)[..., 0]
        np.put_along_axis(self.plan, i[..., None], np.where(drop, 10 ** 6, planned)[..., None], 2)
        wrong = (CLASS[self.tyre] != self.sky) & (self.weather is not None) & (u < p.react_wet)
        old = self.age + 1 >= (self.rules.max_laps or 10 ** 6)
        must = self.needed() >= (self.last - k)[:, None]
        go = due | jump | wrong | old | must | (self.kind == RED)[:, None]
        return np.where(go, self.next_tyre(), -1)

    def legal(self, car):
        """[draw, stay + 5 compounds] what the rules and the state of the race allow at the end of this lap."""
        left = self.last - self.lap
        ok = np.ones((self.n, 6), bool)
        ok[:, 4:] = self.sky > 0
        needs, kinds = self.needed()[:, car], np.where(self.wet_used[:, car], 1, self.rules.kinds)
        ok[:, 0] = needs < np.maximum(left, 1)
        old = self.age[:, car] + 1 >= (self.rules.max_laps or 10 ** 6)
        ok[:, 0] &= ~(old & (left > 0))
        for c in range(3):  # after this stop the rest of the rules must still fit into the laps left
            kinds_after = np.maximum(kinds - COUNT[self.used[:, car] | 1 << c], 0)
            ok[:, 1 + c] = np.maximum(kinds_after, self.rules.sets - self.sets[:, car] - 1) < np.maximum(left, 1)
        last = left <= 0
        ok[last] = [True] + [False] * 5
        dead = ~(self.running[:, car] & self.on)
        ok[dead] = [True] + [False] * 5
        return ok

    def finish(self, actions=None):
        """Drive the lap and make the stops. `actions` maps a car to -1 or a compound per draw. Everyone else follows the habits of real teams."""
        p, k, r, n, m = self.p, self.lap, self.luck, self.n, self.m
        act = self.usual()
        for car, a in (actions or {}).items():
            act[:, car] = a
        noise, u = r.normal(0, 1, (n, m)), r.random((n, m))
        trouble, extra = r.random((n, m)), r.random((n, m))
        errors = p.pit_errors[r.integers(0, len(p.pit_errors), (n, m))]
        on, run = self.on[:, None], self.running
        slow = self.kind > 0
        tyre_cost = self.offset[self.tyre] + self.wear[np.arange(n)[:, None], self.tyre] * (self.age if self.bend is None else self.bend * (1 - np.exp(-self.age / self.bend)))
        if self.weather is not None:
            tyre_cost = tyre_cost + WRONG[self.sky][CLASS[self.tyre]]
        pace = self.base + tyre_cost
        spread = p.lap_sd * (p.wet_spread if self.sky else 1)
        own = (pace + spread * noise) * self.unit
        order = np.argsort(np.where(run, self.time, OUT * 10), 1, kind="stable")
        if k == 1:
            own = own + self.grid * p.start_step + p.start_sd * noise + np.where(trouble < p.start_trouble, 12 + 25 * extra, 0)
            fresh = self.time + own
            fresh = fresh - np.where(run, fresh, np.inf).min(1, keepdims=True).clip(max=1e5)
            self.held[:] = False
        else:
            fresh, self.held = self.traffic(order, own, pace, u, slow)
        if slow.any():
            fresh = self.bunch(fresh, r)
        box = (act >= 0) & run & on & (k < self.last)[:, None]
        red = self.kind == RED
        cost = np.where(red, 0., np.where(slow, p.pit_slow, self.loss))[:, None] + np.where(red[:, None], 0, errors)
        cost = np.maximum(cost, np.where(red, 0, 5)[:, None])
        self.lost += np.where(run & on, np.where(slow[:, None], 0, tyre_cost * self.unit) + np.where(box, cost, 0), 0)
        time = np.where(box, fresh + cost, fresh)
        new = np.maximum(act, 0)
        self.age = np.where(on, np.where(box, 0, self.age + 1), self.age)
        self.tyre = np.where(box, new, self.tyre)
        self.used = np.where(box & (new < 3), AFTER[self.used, np.minimum(new, 2)], self.used)
        self.wet_used |= box & (new >= 3)
        self.sets += box
        self.stops += box & ~red[:, None]
        self.pits = box
        self.time = np.where(on, np.where(run, time, OUT), self.time)
        lap_time = 100 * self.unit * np.where(slow, p.slow_lap, 1) * (1 + (TRACK[self.sky] + p.trend * (k - self.scheduled / 2)) / 100)
        self.clock += np.where(self.on, lap_time, 0)
        if self.trace is not None:
            place = self.places()
            self.trace.append(dict(pos=place, gap=np.where(run, self.time - self.time.min(1, keepdims=True), np.nan).astype("f4"), pits=box, slow=slow, running=run.copy(), on=self.on.copy(), kind=self.kind.copy()))
        self.on = self.on & (k < self.last)
        if self.limit is not None:  # two hours ran out during this lap, so the next one is the last
            late = self.on & (self.clock >= self.limit) & (self.last > k + 1)
            self.last = np.where(late, k + 1, self.last)
            self.why = np.where(late, TIME, self.why)
        nobody = self.on & ~self.running.any(1)
        if nobody.any():
            self.close(nobody, "no car left", k)
        return self

    def traffic(self, order, own, pace, u, slow):
        """Front to back: a car that reaches the one ahead gets past with the fitted chance or is held behind it."""
        p, n, m = self.p, self.n, self.m
        advance = np.where(slow[:, None], 0, own)
        fresh = np.where(self.running, self.time + advance, OUT)
        take = lambda a: np.take_along_axis(a, order, 1)
        before, after, line, luck, run = take(self.time), take(fresh), take(pace), take(u), take(self.running)
        a, b = p.passing
        a += np.log(p.circuit_passing.get(self.circuit, 1.))
        held_line = np.zeros((n, m), bool)
        front, free, front_pace = after[:, 0].copy(), after[:, 0].copy(), line[:, 0].copy()
        for j in range(1, m):
            mine = after[:, j].copy()
            caught = (mine < front + HOLD) & run[:, j] & ~slow
            if not caught.any():
                lead = mine >= front
                front, free, front_pace = np.where(lead, mine, front), np.where(lead, mine, free), np.where(lead, line[:, j], front_pace)
                continue
            ease = 1 / (1 + np.exp(-(a + b * np.clip(front_pace - line[:, j], -2, 2))))
            by = caught & (mine < free) & (luck[:, j] < ease * np.where(before[:, j] - before[:, j - 1] < 1.5, 1, 2))
            stuck = caught & ~by
            after[:, j] = np.where(stuck, front + HOLD, mine)
            held_line[:, j] = stuck
            lead = after[:, j] >= front
            front, free, front_pace = np.where(lead, after[:, j], front), np.where(lead, mine, free), np.where(lead, line[:, j], front_pace)
        held, out = np.zeros((n, m), bool), np.empty_like(after)
        np.put_along_axis(out, order, after, 1)
        np.put_along_axis(held, order, held_line, 1)
        return out, held

    def bunch(self, fresh, r):
        """Gaps hold for two laps behind the safety car and then collapse. A virtual one keeps them. A red flag closes the field at once."""
        p = self.p
        key = np.where(self.running, fresh, OUT * 10)
        rank = np.argsort(np.argsort(key, 1, kind="stable"), 1)
        lead = key.min(1, keepdims=True).clip(max=OUT)
        gap = fresh - lead
        close = ((self.kind == SC) & (self.since >= 2))[:, None]
        shut = np.minimum(gap, np.maximum(gap * np.sqrt(p.closed), rank * STEP))
        gap = np.where(close, shut, np.where((self.kind == RED)[:, None], np.minimum(gap, rank * STEP), gap))
        return np.where(self.running, lead + gap, OUT)

    # ------------------------------------------------------------ what can be read at any time
    def places(self):
        """[draw, car] from 1. A retired car stands behind the running ones, the last to stop first."""
        score = np.where(self.running, self.time, OUT * 2 - self.gone * 1e3 + self.grid)
        return np.argsort(np.argsort(score, 1, kind="stable"), 1) + 1

    def points(self):
        """Grand Prix points by the share of the distance covered. No sprint and no point for the fastest lap."""
        table = np.zeros((self.n, max(self.m, 10) + 1))
        share = np.where(self.why == SHORTENED, self.last / self.scheduled, 1.)
        for n in range(self.n) if (share < .75).any() else ():
            row = next((v for top, v in SHORT_POINTS if share[n] < top), POINTS) if self.last[n] >= 2 else ()
            table[n, 1:len(row) + 1] = row
        table[share >= .75, 1:11] = POINTS
        return np.where(self.running, np.take_along_axis(table, self.places(), 1), 0)


def run(race, policy=None):
    """Play to the flag. `policy` maps a car to [(lap, compound index), ...] or to a function of the race that returns an action per draw."""
    plans = {car: v if callable(v) else dict(v) for car, v in (policy or {}).items()}
    while race.on.any():
        race.begin()
        race.finish({car: v(race, car) if callable(v) else np.full(race.n, v.get(race.lap, -1)) for car, v in plans.items()} if race.on.any() else None)
    return race


def summary(race):
    """What one race distribution says. Everything in it is simulated."""
    place = race.places()
    top = np.sort(np.where(race.running, race.time, np.inf), 1)[:, :2]
    return dict(win=(place == 1).mean(0), podium=(place <= 3).mean(0), points=race.points().mean(0), place=place.mean(0), low=np.percentile(place, 10, 0), high=np.percentile(place, 90, 0),
                stops=race.stops.mean(1), retired=(~race.running).sum(1), slow=race.slow_laps, margin=top[:, 1] - top[:, 0], laps=race.last, ended={w: float((race.why == w).mean()) for w in set(race.why)})


def described(p):
    """Every scalar with its label, for the documents and the page."""
    out = []
    for name, value in asdict(p).items():
        if name in SOURCE:
            v = value if isinstance(value, float) else [round(float(x), 4) for x in value] if name in ("passing", "kinds", "lengths", "react", "pace") else f"{len(value)} values"
            out.append(dict(name=name, value=v, kind=SOURCE[name][0], source=SOURCE[name][1]))
    return out
