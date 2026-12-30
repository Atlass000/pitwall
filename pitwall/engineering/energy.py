"""Hybrid energy model for the 2014-2025 and 2026 power units, coupled to the lap simulation.

Units are J, W, m/s unless a name says otherwise. DC = electrical power at the MGU-K inverter bus,
where the 2026 rules measure power and recharge. SOURCES gives the article and URL for each limit.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..config import InputError
from .vehicle import REG25, REG26, NoAssist, sensitivities, simulate

_FIA = "https://www.fia.com/system/files/"
ISS16 = _FIA + "documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_16_-_2026-02-27.pdf"
ISS17 = _FIA + "documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_17_-_2026-04-28.pdf"
ISS19 = _FIA + "documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_19_-_2026-06-25.pdf"
AUS26 = _FIA + "decision-document/2026_australian_grand_prix_-_power_unit_information.pdf"
AUS26_PRESS = ("https://www.autosport.com/f1/news/"
               "f1-melbourne-fia-cuts-recoverable-energy-in-qualifying-to-stop-extreme-tactics/10802294/")
APRIL = "https://fia.com/news/refinements-2026-fia-formula-1-regulations-agreed-all-stakeholders"
HONDA_K = "https://global.honda/en/tech/motorsports/Formula-1/Powertrain_MGU-H_MGU-K/"
HONDA_ES = "https://global.honda/en/tech/motorsports/Formula-1/Powertrain_ESS/"
MONACO26 = _FIA + "decision-document/2026_monaco_grand_prix_-_power_unit_information.pdf"
MONACO26_PRESS = "https://the-race.com/formula-1/new-f1-engine-mode-to-cap-top-speed-potential-in-monaco/"
LEAFLET = "https://www.fia.com/sites/default/files/news/files/FIA-leaflet-2014-A5-light.pdf"


def _s(era, limit, value, article, status, url, note=""):
    return dict(era=era, limit=limit, value=value, article=article, status=status, url=url[url.index("https"):], note=note)


SOURCES = [
    _s("2026", "ERS-K DC power", "350 kW", "C5.2.7, Issue 21", "verified", REG26),
    _s("2026", "Propulsion taper, normal", "1800-5v below 340; 6900-20v to 345; then 0 (kW, km/h)",
       "C5.2.8 i, Issue 21", "verified", REG26, "350 kW up to 290 km/h follows from the formula"),
    _s("2026", "Propulsion taper, overtake", "7100-20v below 355; then 0 (kW, km/h)", "C5.2.8 ii, Issue 21",
       "verified", REG26),
    _s("2026", "Race/Sprint, FIA-specified sectors", "250 kW below 310; then the normal taper",
       "C5.2.8 iii, in Issue 17, absent in the Issue 16 text read", "verified", ISS17,
       "Not applied by default: the sector list for Melbourne is not known"),
    _s("2026", "Store swing on track", "4 MJ", "C5.2.9, Issue 21", "verified", REG26),
    _s("2026", "Recharge per lap", "8.5 MJ, +0.5 MJ under B7.2", "C5.2.10, Issue 21", "verified", REG26),
    _s("2026", "Recharge where little can be harvested", "8 MJ, changed to 7 MJ", "C5.2.10 i, Issue 16 and Issue 19",
       "verified", ISS19, "8 MJ in Issue 16: " + ISS16 + " ; 7 MJ explained in " + APRIL),
    _s("2026", "Lowest qualifying recharge", "5 MJ in Issue 19; Issues 20 and 21 read as 4 MJ", "C5.2.10 ii",
       "unverified", REG26, "The extracted text prints '5 4MJ', probably 5 struck out. Not used in the model"),
    _s("2026", "Melbourne recharge", "7 qualifying, 8 race, 8.5 practice (MJ)", "FIA PU information, 2026-03-05",
       "verified", AUS26, "The FIA table lists the values; which session is which comes from " + AUS26_PRESS +
       ". Set before the April changes"),
    _s("2026", "Monaco propulsion curve, Rev 1", "350 kW to 200 km/h, 0 at 300; overtake 150 kW at 300, 0 at 310",
       "FIA PU information, document 4, 2026-06-03", "verified (press)", MONACO26, "The FIA document names the curve "
       "and shows it as a picture that could not be read. The corner points come from " + MONACO26_PRESS +
       ". The straight lines between them are assumed"),
    _s("2026", "Monaco recharge", "8.5 once and 9.0 four times (MJ)", "FIA PU information, document 4, 2026-06-03",
       "verified", MONACO26, "The table layout was lost in the text. The model takes 8.5 for the race without "
       "overtake, which matches C5.2.10 and its extra 0.5 MJ. That reading is an inference"),
    _s("2026", "Monaco active aerodynamics", "no activation zone, so corner mode all lap", "press report on the FIA decision",
       "verified (press)", MONACO26_PRESS),
    _s("2026", "Active aerodynamics", "two modes, change within 400 ms, straight mode only in activation zones",
       "C3.10.10, C3.11.6, Issue 21", "verified", REG26, "Drag and downforce of each mode are not regulated"),
    _s("2026", "Minimum mass without fuel", "726 kg qualifying, 724 kg race, each plus the nominal tyre mass", "C4.1, Issue 21",
       "verified", REG26, "C4.7 gives no number for the tyre mass"),
    _s("2026", "MGU-K torque", "500 Nm at crankshaft speed", "C5.2.11, Issue 21", "verified", REG26, "Not simulated: no gears"),
    _s("2026", "MGU-K at the start", "only above 50 km/h, with exceptions", "C5.2.12, Issue 21", "verified", REG26),
    _s("2026", "Brake discs", "34 mm thick; 325-345 mm front, 260-280 mm rear", "C11.3.2-3, Issue 21", "verified", REG26),
    _s("2026", "Race distance", "fewest laps above 305 km, Monaco 260 km", "B2.5.2, Section B Issue 09 (2026-10-01)", "verified",
       _FIA + "documents/fia_2026_f1_regulations_-_section_b_sporting_-_iss_09_-_2026-10-01.pdf"),
    _s("2025", "Minimum mass without fuel", "800 kg", "4.1, Issue 03", "verified", REG25),
    _s("2025", "Fuel flow", "100 kg/h; below 10,500 rpm 0.009 rpm + 5.5", "5.2.3-4, Issue 03", "verified", REG25),
    _s("2025", "MGU-K torque", "200 Nm at crankshaft speed", "5.3.3, Issue 03", "verified", REG25, "Not simulated: no gears"),
    _s("2025", "Energy store mass", "20 to 25 kg", "5.5.3, Issue 03", "verified", REG25),
    _s("2026", "Full-throttle recharge (superclip) power", "250 kW, raised to 350 kW", "FIA news, April 2026",
       "verified", APRIL),
    _s("2026", "DC to shaft correction", "0.97", "C5.2.21, Issue 21", "verified", REG26,
       "A fixed policing factor; the model uses it as the MGU-K efficiency (assumption)"),
    _s("2026", "Fuel energy flow", "3000 MJ/h", "C5.2.3, Issue 21", "verified", REG26, "The race run compares the fuel power of its engine with this"),
    _s("2026", "MGU-H", "none", "F1 / FIA summary", "verified",
       "https://www.formula1.com/en/latest/article/"
       "the-inside-scoop-on-the-2026-power-unit-regulations.68izKQ2tn1voQPWvgLVMXN"),
    _s("2025", "MGU-K power", "120 kW", "5.3.3, Issue 03", "verified", REG25),
    _s("2025", "Power monitoring correction", "0.95", "5.3.2, Issue 03", "verified", REG25,
       "Used as the MGU-K efficiency (assumption)"),
    _s("2025", "Store to MGU-K", "4 MJ per lap", "energy flow diagram referenced by 5.3.2",
       "verified (manufacturer)", HONDA_K, "The FIA diagram is an image that could not be read. FIA's 2014 leaflet "
       "shows 4 and 2 MJ per lap: " + LEAFLET),
    _s("2025", "MGU-K to store", "2 MJ per lap", "energy flow diagram referenced by 5.3.2",
       "verified (manufacturer)", HONDA_ES),
    _s("2025", "Store swing on track", "4 MJ", "energy flow diagram referenced by 5.3.2", "unverified", REG25),
    _s("2025", "MGU-H energy flow", "unlimited", "FIA 2014 leaflet", "verified", LEAFLET,
       "The 60 kW used in the model is assumed"),
]


@dataclass(frozen=True)
class Limits:
    era: str
    recharge_j: float            # MGU-K recovery per lap, DC
    deploy_es_j: float           # store to MGU-K per lap (inf when not limited)
    swing_j: float = 4e6
    k_eff: float = 0.97          # DC <-> shaft
    es_eff: float = 0.97         # store one-way efficiency, ASSUMED
    harvest_dc: float = 350e3    # W, DC, while braking or at part load
    clip_dc: float = 350e3       # W, DC, harvest at full throttle
    mguh_w: float = 0.0          # W, DC at full throttle, ASSUMED
    rear_brake: float = 0.6      # share of braking power the MGU-K can reach, ASSUMED
    mode: str = "normal"

    def deploy_dc(self, v):
        """Allowed DC propulsion power, W, at speed v (m/s)."""
        return deploy_limit_kw(v * 3.6, self.era, self.mode) * 1e3


def deploy_limit_kw(kmh: float, era="2026", mode="normal") -> float:
    """Maximum DC propulsion power of the MGU-K. 2026: Art. C5.2.7-8.

    Mode: normal, overtake, race_sector, and rev1 / rev1_overtake for Monaco 2026.
    """
    if era != "2026":
        return 120. / 0.95                                # 120 kW at the shaft
    if mode == "rev1":                                    # straight line between the published corner points
        return max(0., min(350., 3.5 * (300. - kmh)))
    if mode == "rev1_overtake":
        return max(0., min(350., 750. - 2. * kmh)) if kmh < 300 else max(0., 15. * (310. - kmh))
    if mode == "overtake":
        return max(0., min(350., 7100. - 20. * kmh))
    cap = 250. if mode == "race_sector" else 350.
    return max(0., min(cap, 1800. - 5. * kmh if kmh < 340 else 6900. - 20. * kmh))


ALBERT_PARK_RECHARGE = dict(qualifying=7.0e6, race=8.0e6, practice=8.5e6)


def limits(era="2026", track="", session="qualifying") -> Limits:
    if era == "2026" and track == "monaco":
        return Limits("2026", 8.5e6 if session == "race" else 9.0e6, math.inf, mode="rev1")
    if era == "2026":
        table = ALBERT_PARK_RECHARGE if track == "albert_park" else {}
        return Limits("2026", table.get(session, 8.5e6), math.inf)
    return Limits("2025", 2.0e6, 4.0e6, k_eff=0.95, harvest_dc=120e3 * 0.95, clip_dc=0.0, mguh_w=60e3)


class Ers(NoAssist):
    """Follows a per-segment plan: +1 full deployment, 0 nothing, -1 full superclip."""

    def __init__(self, lim: Limits, ds, plan, soc0=0.0, clamp=False):
        n = len(plan)
        self.lim, self.ds, self.plan, self.clamp = lim, ds, list(plan), clamp
        self.soc, self.recharged, self.drawn = soc0, 0.0, 0.0
        self.trace, self.out, self.brake_in, self.part_in, self.clip_in, self.hot = ([0.0] * n for _ in range(6))

    def offer(self, i, v):
        f, lim = self.plan[i], self.lim
        if f > 0:
            dc = f * lim.deploy_dc(v)
            store = lim.deploy_es_j - self.drawn
            if self.clamp:
                store = min(store, max(self.soc, 0.0) * lim.es_eff)
            return min(dc, lim.mguh_w + max(store, 0.0) * v / self.ds) * lim.k_eff
        if f < 0:
            return -self._room(-f * lim.clip_dc, self.ds / v) / lim.k_eff
        return 0.0

    def _room(self, dc, dt):
        """Cut a DC harvest power to the lap recharge limit and, if clamped, to the store's capacity."""
        left = self.lim.recharge_j - self.recharged
        if self.clamp:
            left = min(left, (self.lim.swing_j - self.soc) / self.lim.es_eff)
        return min(dc, max(left, 0.0) / dt)

    def settle(self, i, dt, v, brake_w, spare_w, drive_w, full):
        lim = self.lim
        self.trace[i] = self.soc
        # MGU-H runs while the engine is at full power; it feeds the MGU-K first, then the store.
        hot = lim.mguh_w * dt if full or drive_w > 0 else 0.0
        if drive_w > 0:
            dc = drive_w * dt / lim.k_eff
            self.out[i] = dc
            net = dc - hot
        else:
            net = -hot
            if drive_w < 0:
                gain = self.clip_in[i] = -drive_w * dt * lim.k_eff
            elif brake_w > 0:
                gain = self.brake_in[i] = dt * self._room(
                    min(brake_w * lim.rear_brake * lim.k_eff, lim.harvest_dc), dt)
            else:
                gain = self.part_in[i] = dt * self._room(min(spare_w * lim.k_eff, lim.harvest_dc), dt)
            self.recharged += gain
            net -= gain
        if self.clamp and net < 0:                        # a full store refuses surplus MGU-H energy
            spill = max(0.0, -net * lim.es_eff - (lim.swing_j - self.soc))
            hot -= spill / lim.es_eff
            net += spill / lim.es_eff
        self.hot[i] = hot
        if net > 0:
            self.drawn += net
            self.soc -= net / lim.es_eff
        else:
            self.soc -= net * lim.es_eff


def _run(track, car, lim, plan, soc0=0.0, clamp=False):
    ers = Ers(lim, track.ds, plan, soc0, clamp)
    r = simulate(track, car, ers)
    r["ers"], r["drift"] = ers, ers.soc - soc0
    return r


def _periodic(track, car, lim, plan, start=None):
    """Repeat a clamped lap until the store ends where it started."""
    soc = lim.swing_j / 2 if start is None else start
    for _ in range(40):
        r = _run(track, car, lim, plan, soc, clamp=True)
        if abs(r["drift"]) < 200:
            break
        soc += r["drift"]
    return r


def _marginal(track, car, lim, r, plan):
    """Seconds saved per joule added at the wheels on each segment, by the adjoint of the lap.

    Extra kinetic energy keeps its value along a straight, decays through drag and the power limit,
    and is worth nothing once an apex or braking point sets the speed.
    """
    n, ds, m = len(track.s), track.ds, car.mass
    v = ds / r["dt"]
    local = ds / (m * v ** 3)
    power = (r["ice_j"] + r["drive_j"]) / r["dt"] * car.driveline
    slope = np.array([(lim.deploy_dc(u + .1) - lim.deploy_dc(u - .1)) / .2 for u in v.tolist()])
    slope *= np.clip(plan, 0, 1) * lim.k_eff * car.driveline
    c = car.rho * (car.cd_a + car.crr * car.cl_a)
    g = 1 + ds * np.where(r["limited"], slope / v - power / v ** 2, 0) / (m * v) - ds * c / m
    g = np.clip(g, 0, 1).tolist()
    loc, held = local.tolist(), r["held"].tolist()
    p, q = [0.0] * n, 0.0
    start = int(np.argmin(r["corner"]))
    for j in reversed(range(n)):
        i = (start + j) % n
        if held[i]:
            q = 0.0
            continue
        p[i] = q + 0.5 * loc[i]
        q = 0.5 * loc[i] * (1 + g[i]) + g[i] * q
    return np.array(p)


def _plan(price, value, r, lim, car):
    """Deploy where a stored joule buys more than `price`, superclip where a lost joule costs less."""
    eff, width = lim.k_eff * lim.es_eff, 0.04
    gain = value * car.driveline
    plan = np.clip(0.5 + (gain * eff / price - 1) / width, 0, 1)
    if lim.clip_dc:
        clip = np.clip(0.5 + (1 - gain / (price * eff)) / width, 0, 1) * r["limited"]
        # Recharge from braking and part load is free, so superclipping only gets what the limit leaves.
        free = sum(r["ers"].brake_in) + sum(r["ers"].part_in)
        order = np.argsort(gain)
        e = clip[order] * lim.clip_dc * r["dt"][order]
        before = np.cumsum(e) - e
        room = np.clip((lim.recharge_j - free - before) / np.maximum(e, 1e-9), 0, 1)
        clip[order] *= room
        plan = np.where(clip > 0, -clip, plan)
    return plan


def _balance(track, car, lim, value, r, price, steps=14, tol=3e3):
    """Bisection on the energy price until the store neither gains nor loses over the lap."""
    lo = hi = None
    best = None
    for _ in range(steps + 10):
        plan = _plan(price, value, r, lim, car)
        trial = _run(track, car, lim, plan)
        trial["plan"], trial["price"] = plan, price
        d = trial["drift"]
        if best is None or abs(d) < abs(best["drift"]):
            best = trial
        if abs(d) < tol:
            break
        if d > 0:
            hi = price
        else:
            lo = price
        if lo is None:
            price /= 1.6
        elif hi is None:
            price *= 1.6
        else:
            if hi / lo < 1 + 1e-5:
                break
            price = math.sqrt(lo * hi)
        if price < 1e-12:                                 # energy is free: deploying everywhere still charges
            break
    return best


def optimise(track, car, lim, sweeps=10) -> dict:
    """Charge-neutral deployment and superclipping by an energy price (co-state).

    Alternates the adjoint marginal value of energy with bisection on its price, and keeps the best
    feasible lap found. It is a local optimality method, not a proof of the global optimum.
    """
    n = len(track.s)
    plan = np.ones(n)
    r = _run(track, car, lim, plan)
    value = _marginal(track, car, lim, r, plan)
    price = float(np.quantile(value[r["limited"]], 0.5)) if r["limited"].any() else 1e-7
    best, history = None, []
    for k in range(sweeps):
        r = _balance(track, car, lim, value, r, price)
        price = r["price"]
        score = r["lap_time"] - price * min(r["drift"], 0)
        history.append(score)
        if best is None or score < best["score"] - 1e-6:
            best = dict(r, score=score, value=value)
        value = 0.5 * value + 0.5 * _marginal(track, car, lim, r, r["plan"])
    best["history"] = history
    return best


def _finish(track, car, lim, r):
    """Set the store level, enforce the 4 MJ window and build the energy ledger."""
    clamped = False
    ers = r["ers"]
    if not ers.clamp:
        soc = np.array(ers.trace)
        if np.ptp(np.append(soc, ers.soc)) > lim.swing_j or r["drift"] < -3e3 or r["drift"] > 3e3:
            r, clamped = _periodic(track, car, lim, r["plan"]), True
            ers = r["ers"]
            soc = np.array(ers.trace)
        else:
            soc = soc - min(soc.min(), ers.soc)
    else:
        soc = np.array(ers.trace)
    a = {k: np.array(getattr(ers, k)) for k in ("out", "brake_in", "part_in", "clip_in", "hot")}
    r.update(soc=soc, clamped=clamped, dc_w=(a["out"] - a["brake_in"] - a["part_in"] - a["clip_in"]) / r["dt"])
    r["flows"] = {k: float(v.sum()) for k, v in a.items()}
    return r


def solve(track, car, strategy="optimal", lim: Limits | None = None) -> dict:
    """One flying lap: 'none' (engine only), 'greedy' (deploy whenever possible) or 'optimal'."""
    lim = lim or limits("2026", track.name)
    n = len(track.s)
    if strategy == "none":
        r = simulate(track, car)
        zero = np.zeros(n)
        r.update(soc=zero, dc_w=zero, clamped=False, drift=0.0,
                 flows=dict.fromkeys(("out", "brake_in", "part_in", "clip_in", "hot"), 0.0))
    elif strategy == "greedy":
        r = _finish(track, car, lim, _periodic(track, car, lim, np.ones(n)))
    elif strategy == "optimal":
        r = _finish(track, car, lim, optimise(track, car, lim))
        fallback = solve(track, car, "greedy", lim)
        r["beats_greedy_by_s"] = fallback["lap_time"] - r["lap_time"]
        if r["beats_greedy_by_s"] < 0:
            r = dict(fallback, beats_greedy_by_s=r["beats_greedy_by_s"], fell_back=True)
    else:
        raise InputError("strategy must be 'optimal', 'greedy' or 'none'")
    r["balance"] = ledger(car, lim, r)
    return r


def ledger(car, lim, r) -> dict:
    """Lap energy totals in MJ with two residuals: work at the wheels and charge in the store."""
    f, mj = r["flows"], 1e-6
    ice = float(r["ice_j"].sum()) + f["part_in"] / lim.k_eff
    k_shaft = f["out"] * lim.k_eff
    shaft_in = (f["part_in"] + f["clip_in"]) / lim.k_eff
    work = (ice + k_shaft - shaft_in) * car.driveline
    lost = sum(float(r[k].sum()) for k in ("drag_j", "roll_j", "brake_j"))
    # Every segment moves the store by eff*(in) or -(out)/eff, net of MGU-H energy used directly.
    recharge = f["brake_in"] + f["part_in"] + f["clip_in"]
    out = dict(engine_shaft=ice * mj, deployed_dc=f["out"] * mj, deployed_shaft=k_shaft * mj,
               recharge_dc=recharge * mj, recharge_braking=f["brake_in"] * mj,
               recharge_part_load=f["part_in"] * mj, recharge_superclip=f["clip_in"] * mj,
               recharge_limit=lim.recharge_j * mj, mguh_dc=f["hot"] * mj,
               drag=float(r["drag_j"].sum()) * mj, rolling=float(r["roll_j"].sum()) * mj,
               braking_total=float(r["brake_j"].sum()) * mj,
               soc_swing=float(np.ptp(r["soc"])) * mj, soc_swing_limit=lim.swing_j * mj,
               wheel_residual=(work - lost) * mj, store_drift=float(r["drift"]) * mj)
    if "ers" in r:
        e, eff = r["ers"], lim.es_eff
        net = np.array(e.out) - e.hot - np.array(e.brake_in) - np.array(e.part_in) - np.array(e.clip_in)
        moved = -np.where(net > 0, net / eff, net * eff).sum()
        out["store_residual"] = float(moved - r["drift"]) * mj
    else:
        out["store_residual"] = 0.0
    return out


def lap_sensitivities(track, car, strategy, lim, solved=None) -> dict:
    """Central differences with the energy balance restored on each perturbed lap.

    For 'optimal' the marginal-value profile is frozen and only the price is re-solved. By the envelope
    theorem the error is second order. Any leftover drift is charged at the price.
    """
    if strategy == "none":
        return sensitivities(track, car)
    if strategy == "greedy":
        return sensitivities(track, car, lambda t, c: _periodic(t, c, lim, np.ones(len(t.s)),
                                                                solved["soc"][int(np.argmin(solved["corner"]))])
                             ["lap_time"])
    base = optimise(track, car, lim) if solved is None or "value" not in solved else solved

    def one(t, c):
        r = _balance(t, c, lim, base["value"], base, base["price"])
        return r["lap_time"] - r["price"] * r["drift"]
    return sensitivities(track, car, one)
