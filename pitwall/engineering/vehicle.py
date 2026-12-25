"""Quasi-steady-state point-mass lap simulation, tyre force, four-wheel limits and bicycle helpers. SI units.

Every parameter carries `kind`: 'regulation', 'published' or 'assumed', plus its source.
Nothing here was tuned to match a measured lap time.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, fields, replace

import numpy as np

from ..config import InputError

G = 9.81
V_MAX = 130.0  # numerical ceiling only, m/s

OXFORD = ("Perantoni & Limebeer, Optimal control for a Formula One car with variable parameters, "
          "vehicle and tyre data appendix: https://scispace.com/pdf/"
          "optimal-control-for-a-formula-one-car-with-variable-1apsj33a09.pdf")
F1_PU = ("https://www.formula1.com/en/latest/article/"
         "the-inside-scoop-on-the-2026-power-unit-regulations.68izKQ2tn1voQPWvgLVMXN")
REG25 = ("FIA 2025 F1 Technical Regulations, Issue 03 (2025-04-07): https://www.fia.com/sites/default/files/"
         "documents/fia_2025_formula_1_technical_regulations_-_issue_03_-_2025-04-07.pdf")
REG26 = ("FIA 2026 F1 Regulations Section C, Issue 21 (2026-10-19): https://www.fia.com/system/files/documents/"
         "fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf")
FIA_2024 = "https://fia.com/node/51855"


def par(value, unit, kind, source):
    return field(default=value, metadata=dict(unit=unit, kind=kind, source=source))


@dataclass(frozen=True)
class Car:
    mass: float = par(805., "kg", "assumed", "800 kg minimum without fuel (regulation, Art. 4.1, " + REG25 +
                      ") + 5 kg fuel (assumed)")
    cd_a: float = par(1.35, "m2", "published", "Cd 0.9 x A 1.5 m2, a pre-2014 car. " + OXFORD)
    cl_a: float = par(4.5, "m2", "published", "Cl 3.0 x A 1.5 m2, a pre-2014 car. " + OXFORD)
    mu: float = par(1.625, "-", "published", "Peak lateral friction at 4000 N per wheel: midpoint of 1.80 at "
                    "2000 N and 1.45 at 6000 N. " + OXFORD)
    mu_load: float = par(0.35 / 4000 / 1.625, "1/N", "published",
                         "Relative friction loss per newton of wheel load, same two points. " + OXFORD)
    mu_long: float = par(1.575 / 1.625, "-", "published",
                         "Longitudinal/lateral friction ratio (1.75 at 2000 N, 1.40 at 6000 N). " + OXFORD)
    ice_kw: float = par(555., "kW", "published", "Midpoint of about 550-560 kW. " + F1_PU)
    driveline: float = par(0.97, "-", "assumed", "Crank/MGU-K to wheel efficiency")
    crr: float = par(0.015, "-", "assumed", "Rolling resistance / vertical load")
    rho: float = par(1.2, "kg/m3", "published", OXFORD)
    wheelbase: float = par(3.4, "m", "published", OXFORD)
    a: float = par(1.8, "m", "published", "Centre of mass to front axle. Limebeer, Perantoni & Rao: "
                   "https://ora.ox.ac.uk/objects/uuid:db0437cc-0b4f-495d-96d5-524ea4bfda5e/files/"
                   "m0745125c68504d40553beb40568db35a")
    h: float = par(0.3, "m", "published", "Centre of mass height. " + OXFORD)
    track_width: float = par(1.46, "m", "published", "2 x 0.73 m wheel to centreline. " + OXFORD)
    aero_rear: float = par(0.55, "-", "assumed", "Share of downforce on the rear axle")
    roll_front: float = par(0.55, "-", "assumed", "Front share of lateral load transfer (bicycle helper only)")

    def table(self) -> list[dict]:
        """Every parameter with value, unit, kind and source (a changed value is a user input)."""
        return [dict(name=f.name, value=getattr(self, f.name), **(
            dict(f.metadata) if getattr(self, f.name) == f.default else
            dict(unit=f.metadata["unit"], kind="assumed", source="set by the caller")))
            for f in fields(self)]


CAR_2025 = Car()


@dataclass(frozen=True)
class Car2026(Car):
    mass: float = par(777., "kg", "assumed", "726 kg + nominal tyre mass (regulation, C4.1 qualifying, " + REG26 +
                      ") with 46 kg tyres (FIA 2024 estimate, " + FIA_2024 + ") + 5 kg fuel (assumed)")
    cd_a: float = par(0.945, "m2", "assumed", "2025 default x 0.70. FIA states drag -55 % (" + FIA_2024 +
                      ") but not at which wing mode; no active-aero switching is modelled")
    cl_a: float = par(3.15, "m2", "assumed", "2025 default x 0.70, FIA's stated -30 % downforce (" + FIA_2024 + ")")
    ice_kw: float = par(400., "kW", "published", F1_PU)


CAR_2026 = Car2026()


# --------------------------------------------------------------------------- tyre

def friction(car: Car, wheel_load):
    """Load-sensitive peak lateral friction coefficient at one wheel."""
    return np.maximum(car.mu * (1 - car.mu_load * (np.asarray(wheel_load) - 4000.)), 0.3 * car.mu)


def pacejka_fy(alpha, fz, mu, c=1.9, alpha_peak=math.radians(8.5), e=0.0):
    """Magic formula lateral force F = D sin(C atan(Bx - E(Bx - atan Bx))), D = mu*fz.

    C 1.9 and an 8-9 degree peak are published (Limebeer et al., Table 3). B follows from the peak
    when E = 0, which is assumed.
    """
    b = math.tan(math.pi / (2 * c)) / alpha_peak
    x = b * np.asarray(alpha, float)
    return mu * np.asarray(fz) * np.sin(c * np.arctan(x - e * (x - np.arctan(x))))


def slip_norm(use, c=1.9):
    """Slip as a share of the slip at peak force, for a share `use` of the peak force: the magic formula inverted (E = 0)."""
    return math.tan(math.asin(min(use, 1.0)) / c) / math.tan(math.pi / (2 * c))


def axle_grip(car: Car, load, transfer=0.0):
    """Peak lateral force of one axle, N. `transfer` moves from the inner to the outer wheel.

    Both wheels follow friction(). Adding mu(Fz) Fz over load/2 -+ transfer gives this closed form, so
    any transfer costs grip as soon as friction falls with load.
    """
    return car.mu * ((1 + 4000 * car.mu_load) * load - car.mu_load * (load ** 2 / 2 + 2 * transfer ** 2))


def envelope(car: Car, v, front=1.0, rear=1.0) -> dict:
    """Limits of the four-wheel car at speeds v, m/s2, with grip factors for each axle (wear, temperature).

    lateral: both axles in balance, with lateral load transfer; the weaker axle decides. brake: all four
    wheels at their limit with load moving forward. drive: rear axle with load moving back. brake_rear is
    the rear share of that ideal braking force.
    """
    v = np.asarray(v, float)
    down, m, wb = 0.5 * car.rho * car.cl_a * v * v, car.mass, car.wheelbase
    share_f = (wb - car.a) / wb
    nf = m * G * share_f + (1 - car.aero_rear) * down
    nr = m * G * (1 - share_f) + car.aero_rear * down
    grip = [replace(car, mu=car.mu * g) for g in (front, rear)]
    ay = []
    for c, load, share, roll in ((grip[0], nf, share_f, car.roll_front), (grip[1], nr, 1 - share_f, 1 - car.roll_front)):
        # m ay share = axle_grip(load, roll m ay h / track): a quadratic in ay
        qa = 2 * c.mu * car.mu_load * (roll * m * car.h / car.track_width) ** 2
        qb, qc = m * share, axle_grip(c, load)
        ay.append(2 * qc / (qb + np.sqrt(qb * qb + 4 * qa * qc)))   # this form also holds without transfer
    drag = 0.5 * car.rho * car.cd_a * v * v + car.crr * (m * G + down)
    brake, drive = np.zeros_like(v), np.zeros_like(v)
    for _ in range(30):                                   # load transfer depends on the force it allows
        t = (brake + drag) * car.h / wb
        parts = car.mu_long * axle_grip(grip[0], nf + t), car.mu_long * axle_grip(grip[1], np.maximum(nr - t, 0))
        brake = parts[0] + parts[1]
        drive = car.mu_long * axle_grip(grip[1], nr + np.maximum(drive - drag, 0) * car.h / wb)
    return dict(lateral=np.minimum(*ay), front_limited=ay[0] < ay[1], brake=brake / m, brake_rear=parts[1] / brake,
                drive=drive / m, front_n=nf, rear_n=nr)


def bicycle(car: Car, speed: float, ay: float) -> dict:
    """Steady-state cornering at lateral acceleration ay: wheel loads, slip angles, steer, balance.

    Load transfer uses the CoG height and a fixed front roll share. No banking, camber or compliance.
    """
    from scipy.optimize import brentq
    down = 0.5 * car.rho * car.cl_a * speed ** 2
    b = car.wheelbase - car.a
    axles = {}
    transfer = car.mass * abs(ay) * car.h / car.track_width
    for name, lever, aero, roll in (("front", b, 1 - car.aero_rear, car.roll_front),
                                    ("rear", car.a, car.aero_rear, 1 - car.roll_front)):
        load = car.mass * G * lever / car.wheelbase + aero * down
        inner, outer = load / 2 - roll * transfer, load / 2 + roll * transfer
        if inner < 0:
            raise InputError(f"{name} inside wheel lifts at ay={ay:.2f} m/s2")
        need = car.mass * abs(ay) * lever / car.wheelbase
        fy = lambda al: sum(float(pacejka_fy(al, w, float(friction(car, w)))) for w in (inner, outer))
        peak = math.radians(8.5)
        if need > fy(peak):
            raise InputError(f"{name} axle cannot supply ay={ay:.2f} m/s2 at {speed:.1f} m/s")
        axles[name] = dict(load_n=load, inner_n=inner, outer_n=outer, fy_n=need, fy_max_n=fy(peak),
                           slip_rad=brentq(lambda al: fy(al) - need, 0, peak) if need else 0.0)
    slip = axles["front"]["slip_rad"] - axles["rear"]["slip_rad"]
    return dict(**axles, lateral_transfer_n=transfer, understeer_rad=slip,
                steer_rad=car.wheelbase * abs(ay) / speed ** 2 + slip)


# --------------------------------------------------------------------------- lap

def corner_speed(car: Car, kappa) -> np.ndarray:
    """Highest speed where m v^2 |k| = mu(Fz) Fz. Closed form: a quadratic in v^2."""
    k = np.abs(np.asarray(kappa, float))
    w, c = car.mass * G, 0.5 * car.rho * car.cl_a
    alpha = car.mu * (1 + 4000 * car.mu_load)
    beta = car.mu * car.mu_load / 4                       # mu = alpha - beta * total load
    qa, qb, qc = beta * c * c, car.mass * k - alpha * c + 2 * beta * w * c, -(alpha * w - beta * w * w)
    if qa < 1e-15:
        u = np.where(qb > 1e-12, -qc / np.maximum(qb, 1e-12), np.inf)
    else:
        u = (-qb + np.sqrt(qb * qb - 4 * qa * qc)) / (2 * qa)
    return np.minimum(np.sqrt(u), V_MAX)


def top_speed(car: Car, power_kw: float | None = None) -> float:
    """Straight-line speed where wheel power equals drag plus rolling losses."""
    from scipy.optimize import brentq
    p = (car.ice_kw if power_kw is None else power_kw) * 1e3 * car.driveline
    f = lambda v: p - v * (0.5 * car.rho * (car.cd_a + car.crr * car.cl_a) * v * v + car.crr * car.mass * G)
    return brentq(f, 1, 400)


class NoAssist:
    """Combustion engine only. Energy models subclass this interface."""
    def offer(self, i, v):
        """Extra crank power (W) at full throttle on segment i; negative charges the store."""
        return 0.0

    def settle(self, i, dt, v, brake_w, spare_w, drive_w, full):
        """Told what segment i used. brake/spare/drive are powers at crank level except brake (wheel)."""


def simulate(track, car: Car = CAR_2025, assist=None) -> dict:
    """Backward (braking) and forward (traction) pass on a periodic lap.

    Both passes start at the slowest corner apex, where the speed is known, so the lap closes exactly.
    Arrays are per segment [i, i+1); `v` is at the nodes.
    """
    assist = assist or NoAssist()
    n, ds, m = len(track.s), track.ds, car.mass
    vc = corner_speed(car, track.kappa)
    first = int(np.argmin(vc))
    order = [(first + j) % n for j in range(n)]
    kap = np.abs(track.kappa).tolist()
    vcl = vc.tolist()
    w = m * G
    cl, cd = 0.5 * car.rho * car.cl_a, 0.5 * car.rho * car.cd_a
    alpha = car.mu * (1 + 4000 * car.mu_load)
    beta = car.mu * car.mu_load
    mlong, crr, sqrt = car.mu_long, car.crr, math.sqrt
    gain = 2 * ds / m                                    # force -> change of v^2 over one segment

    # Braking: walk backwards from the slowest apex.
    vb = [0.0] * n
    vb[first] = v = vcl[first]
    for i in reversed(order[1:]):
        u = v * v
        k = kap[i]
        for _ in range(2):
            fz = w + cl * u
            mu = alpha - beta * fz / 4
            e = 1 - (m * u * k / (mu * fz)) ** 2
            force = cd * u + crr * fz + (mlong * mu * fz * sqrt(e) if e > 0 else 0.0)
            u = v * v + 0.5 * gain * force                # load and drag at mid-segment
        v = min(sqrt(v * v + gain * force), vcl[i])
        vb[i] = v

    # Traction: walk forwards, splitting engine, electric and brake work on each segment.
    p_ice = car.ice_kw * 1e3
    eta = car.driveline
    rear = w * car.a / car.wheelbase
    lift = car.h / car.wheelbase
    vs, ice, drive, brake, drag, roll, dts = ([0.0] * n for _ in range(7))
    limited = [False] * n                                # power (not grip or brakes) sets the speed
    held = [False] * n                                   # the next apex or braking point sets the speed
    offer, settle = assist.offer, assist.settle
    v = vcl[first]
    for j, i in enumerate(order):
        vs[i] = v
        u0 = v * v
        k = kap[i]
        # Traction force at the driven axle, with longitudinal load transfer.
        fz = w + cl * u0
        mu = alpha - beta * fz / 4
        e = 1 - (m * u0 * k / (mu * fz)) ** 2
        if e > 0:
            nr = rear + car.aero_rear * cl * u0
            mr = mlong * (alpha - beta * nr / 2) * sqrt(e)
            grip = mr * (nr - (cd * u0) * lift) / (1 - mr * lift)
        else:
            grip = 0.0
        vm = v
        for _ in range(3):
            um = vm * vm
            f = (p_ice + offer(i, vm)) * eta / vm        # offer() is speed dependent (deployment taper)
            loss = cd * um + crr * (w + cl * um)
            net = (f if f < grip else grip) - loss
            v1 = sqrt(max(u0 + gain * net, 1.0))
            vm = 0.5 * (v + v1)
        target = vb[order[j + 1]] if j + 1 < n else vcl[first]
        by_power = f < grip
        if v1 > target:
            v1, by_power, held[i] = target, False, True
        vm = 0.5 * (v + v1)
        um = vm * vm
        dt = ds / vm
        fd, fr = cd * um, crr * (w + cl * um)
        need = 0.5 * m * (v1 * v1 - u0) / ds + fd + fr
        if need >= 0:
            crank = need * vm / eta
            if by_power:                                  # full throttle: engine at maximum
                ice_w, k_w, spare = p_ice, crank - p_ice, 0.0
            elif crank > p_ice:                           # engine first, electric tops up
                ice_w, k_w, spare = p_ice, crank - p_ice, 0.0
            else:
                ice_w, k_w, spare = crank, 0.0, p_ice - crank
            settle(i, dt, vm, 0.0, spare, k_w, by_power)
            ice[i], drive[i] = ice_w * dt, k_w * dt
        else:
            brake[i] = -need * ds
            settle(i, dt, vm, -need * vm, 0.0, 0.0, False)
        drag[i], roll[i], dts[i], limited[i] = fd * ds, fr * ds, dt, by_power
        v = v1
    return dict(v=np.array(vs), dt=np.array(dts), lap_time=sum(dts), ice_j=np.array(ice),
                drive_j=np.array(drive), brake_j=np.array(brake), drag_j=np.array(drag),
                roll_j=np.array(roll), limited=np.array(limited), held=np.array(held), corner=vc, close=v - vcl[first])


def lap_time(track, car=CAR_2025) -> float:
    return simulate(track, car)["lap_time"]


STEPS = dict(mass=5.0, cd_a=0.02, cl_a=0.05, mu=0.02, ice_kw=5.0)
UNITS = dict(mass="s/kg", cd_a="s/m2", cl_a="s/m2", mu="s per unit mu", ice_kw="s/kW")


def sensitivities(track, car=CAR_2025, solve=lap_time) -> dict:
    """Central finite differences of lap time. `solve(track, car)` may include an energy model."""
    out = {}
    for name, step in STEPS.items():
        hi, lo = (solve(track, replace(car, **{name: getattr(car, name) + d})) for d in (step, -step))
        out[name] = dict(value=(hi - lo) / (2 * step), unit=UNITS[name], step=step)
    return out
