"""A whole race for one car on an empty track: every state is carried from lap to lap. SI units, simulated.

The car is quasi-steady: at each step it uses the grip of a four-wheel car with load transfer
(vehicle.envelope). Fuel, tyre wear, tyre and brake temperatures, battery charge and battery temperature
are integrated along the road. Heat and wear numbers are ASSUMED: no public measurement exists for them.

Order of one step: limits at the speed now, force, new speed, then energies and states. Grip and mass
are refreshed once per lap, at the start of the longest braking-free stretch, where no limit is active,
so the speed trace stays continuous. Heat states use the exact solution of dT/dt = (T_end - T) / tau over
each step, which cannot become unstable.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, fields, replace
from functools import lru_cache

import numpy as np

from ..config import InputError
from . import energy, vehicle
from . import track as _track
from .vehicle import G, par

MAX_LAPS = 200
POINTS = 600
DV, V_TOP = 0.5, 130.0                                    # table of limits against speed, m/s
SIGMA = 5.670374e-8                                       # Stefan-Boltzmann, W/m2/K4
KELVIN = 273.15
OWN = "PITWALL assumption, no measurement exists"
WEAR = ("Set so that a new 2025 car at Monaco loses about as much pace as cars lost on average in 2023 and 2024 "
        "(docs/TYRES.md: 1.36 % after 22 laps, 1.95 % after 40)")
FIA_DISC = ("Assumed from the largest disc allowed in FIA 2026 Section C Issue 21, C11.3 (345 and 280 mm, 34 mm thick), "
            "carbon at 1800 kg/m3, with holes")


@dataclass(frozen=True)
class Body:
    """Everything the race needs beyond the car: tyres, brakes, battery, fuel and air."""
    slip_angle: float = par(math.radians(8.5), "rad", "published", "Slip angle at peak force: 9 and 8 degrees. " + vehicle.OXFORD)
    slip_ratio: float = par(0.105, "-", "published", "Longitudinal slip at peak force: 0.11 and 0.10. " + vehicle.OXFORD)
    tyre_share: float = par(0.5, "-", "assumed", "Share of the friction heat that enters the tyre. " + OWN)
    tyre_c: float = par(15e3, "J/K", "assumed", "Heat capacity of the working rubber and belt of one axle, 10 kg. " + OWN)
    tyre_ha: float = par(270., "W/K", "assumed", "Cooling of one axle to air and road at 50 m/s. " + OWN)
    tyre_rear: float = par(401.3 / 315, "-", "published", "Rear against front tyre: rim width, FIA 2026 Section C Issue 21, C10.7.2. "
                           "Scales heat capacity, cooling and wear")
    tyre_best: float = par(100., "C", "assumed", "Temperature of best grip. " + OWN)
    tyre_band: float = par(40., "K", "assumed", "Distance from the best temperature that costs tyre_cost. " + OWN)
    tyre_cost: float = par(0.03, "-", "assumed", "Grip lost at that distance, growing with its square, at most 15 %. " + OWN)
    tyre_new: float = par(80., "C", "assumed", "Temperature of a fresh set. " + OWN)
    wear_grip: float = par(0.063, "-", "assumed", "Most grip that wear can take. " + WEAR)
    wear_j: float = par(70e6, "J", "assumed", "Sliding work of one axle that brings 63 % of that loss. " + WEAR)
    disc_front: float = par(4.6, "kg", "assumed", "Both front discs. " + FIA_DISC)
    disc_rear: float = par(3.0, "kg", "assumed", "Both rear discs. " + FIA_DISC)
    disc_c: float = par(1400., "J/kg/K", "assumed", "Carbon at several hundred degrees, held constant")
    disc_ha: float = par(150., "W/K", "assumed", "Air cooling of the front discs at 50 m/s, rear in proportion to mass. " + OWN)
    disc_area: float = par(0.25, "m2", "assumed", "Radiating area of the front discs, rear in proportion to mass, emissivity 0.8")
    battery_c: float = par(25e3, "J/K", "assumed", "25 kg (upper limit, FIA 2025 Art. 5.5.3) at 1000 J/kg/K. " + OWN)
    battery_ua: float = par(300., "W/K", "assumed", "Heat path from the cells to the coolant. " + OWN)
    coolant: float = par(35., "C", "assumed", "Battery coolant. " + OWN)
    engine_eff: float = par(0.48, "-", "assumed", "Fuel energy to crank at every load. 2026: 400 kW from 3000 MJ/h is 0.48. "
                            "2025: 555 kW from 100 kg/h is 0.46")
    fuel_mj: float = par(43., "MJ/kg", "assumed", "Lower heating value of petrol. The FIA value (FIA-F1-DOC-058) was not read")
    reserve: float = par(1.0, "kg", "assumed", "Fuel left at the flag")
    air: float = par(25., "C", "assumed", "Air temperature")
    pit_loss: float = par(19., "s", "assumed", "Time added by a stop. The pit lane itself is not simulated")
    pit_speed: float = par(60 / 3.6, "m/s", "assumed", "Speed when the car rejoins")
    straight_cd: float = par(0.61 / 0.945, "-", "assumed", "2026 straight mode: drag against corner mode. 0.61 m2 is FIA's "
                             "-55 % of the 2025 value, " + vehicle.FIA_2024)
    straight_cl: float = par(0.5, "-", "assumed", "2026 straight mode: downforce against corner mode. " + OWN)

    def table(self):
        return [dict(name=f.name, value=getattr(self, f.name), **f.metadata) for f in fields(self)]


BODY = Body()
BODIES = {"2025": replace(BODY, engine_eff=0.46), "2026": BODY}
CARS = {"2025": replace(vehicle.CAR_2025, mass=800.), "2026": replace(vehicle.CAR_2026, mass=770.)}  # empty tank, race rules
CAR_NOTE = "Empty car: 800 kg (2025, Art. 4.1); 724 kg + 46 kg of tyres (2026, C4.1 race, tyre mass is FIA's 2024 estimate)"

LIMITATIONS = [
    "One car on an empty track: no traffic, safety car, driver errors, lift and coast or pace management.",
    "The line is estimated from a public outline and an assumed usable width. That width moves the lap by seconds.",
    "Flat road. The real Monaco climbs and falls, but its heights are not in this project's data.",
    "No gears, so torque limits, shift losses and the engine curve are missing.",
    "Tyre, brake and battery temperatures come from assumed heat capacities and cooling. Trust their direction, not their value.",
    "The car data are from before 2014 (2025 car) or scaled from FIA percentages (2026 car). They describe no team.",
]


def laps_for(circuit: str) -> int:
    """Scheduled laps by the FIA rule: the fewest that pass 305 km, or 260 km at Monaco (2026 Section B, B2.5.2)."""
    metres = _track.outlines()[circuit]["official_m"][-1][1]
    return int((260e3 if circuit == "monaco" else 305e3) // metres) + 1


def temperature_grip(body: Body, celsius: float) -> float:
    return 1 - min(0.15, body.tyre_cost * ((celsius - body.tyre_best) / body.tyre_band) ** 2)


def wear_grip(body: Body, work_j: float) -> float:
    """Grip left after sliding work. It falls fast first, then levels off, as measured lap times do."""
    return 1 - body.wear_grip * (1 - math.exp(-work_j / body.wear_j))


def heat(temp: float, power: float, conductance: float, around: float, capacity: float, dt: float) -> float:
    """Exact step of C dT/dt = P - hA (T - T_around) for constant P and hA."""
    end = around + power / conductance
    return end + (temp - end) * math.exp(-conductance * dt / capacity)


def straight_zones(line, seconds=3.0, speed=60.0) -> np.ndarray:
    """Where 2026 cars may open the wings: straights of at least 3 s. ASSUMED, the FIA zones are not in this project."""
    calm = np.abs(line.kappa) < 1 / 700
    n = len(calm)
    if calm.all() or not calm.any():
        return calm
    out, begin = np.zeros(n, bool), int(np.argmin(calm))
    run = []
    for j in range(n + 1):
        i = (begin + j) % n
        if j < n and calm[i]:
            run.append(i)
        else:
            if len(run) * line.ds >= seconds * speed:
                out[run] = True
            run = []
    return out


class _Limits:
    """vehicle.envelope on a speed table, plus the braking speeds of the lap ahead."""

    def __init__(self, line, car, mass, front, rear):
        self.v = np.arange(0, V_TOP + DV, DV)
        e = vehicle.envelope(replace(car, mass=mass), self.v, front, rear)
        self.mass, k = mass, np.abs(line.kappa)
        lo, hi = np.zeros(len(k)), np.full(len(k), V_TOP)
        for _ in range(45):                               # fastest speed with v^2 |k| inside the lateral limit
            mid = (lo + hi) / 2
            ok = mid * mid * k <= np.interp(mid, self.v, e["lateral"])
            lo, hi = np.where(ok, mid, lo), np.where(ok, hi, mid)
        self.corner = lo
        self.side, self.brake, self.drive, self.back = (e[x].tolist() for x in ("lateral", "brake", "drive", "brake_rear"))


def _bends(line) -> list:
    """Curvature in the middle of each step."""
    k = np.abs(line.kappa)
    return ((k + np.roll(k, -1)) / 2).tolist()


def _brake_speeds(line, car, body, lim):
    """Walk backwards from the slowest corner with full combined braking."""
    n, gain, m = len(line.s), 2 * line.ds, lim.mass
    kap, cap = _bends(line), lim.corner.tolist()
    first = int(np.argmin(lim.corner))
    air, roll = 0.5 * car.rho * (car.cd_a + car.crr * car.cl_a) / m, car.crr * G
    out, v = [0.0] * n, cap[first]
    out[first] = v
    for j in range(1, n):
        i = (first - j) % n
        u0 = u = v * v
        slow = last = 0.0
        for _ in range(5):
            w = math.sqrt(u)
            q = w / DV
            c = min(int(q), len(lim.side) - 2)
            q -= c
            side = u * kap[i] / (lim.side[c] + q * (lim.side[c + 1] - lim.side[c]))
            room = math.sqrt(1 - side * side) if side < 1 else 0.0
            last, slow = slow, room * (lim.brake[c] + q * (lim.brake[c + 1] - lim.brake[c])) + air * u + roll
            slow += u * kap[i] * body.slip_angle * min(side, 1.0)
            u = u0 + 0.5 * gain * slow                    # limits at mid-step
        # Close to full cornering the iteration can swing between two answers. The slower one never asks too much.
        v = min(math.sqrt(u0 + gain * min(slow, last)), cap[i])
        out[i] = v
    return out


LOSSES = ("driveline", "drag", "rolling", "cornering", "tyre_slip", "discs_front", "discs_rear", "mguk_wheel")


def march(line, car, body, lim, laps, fuel_kg, stops=(), plan=None, start="grid", soc_j=None, zones=None, trace_laps=()):
    """Drive `laps` laps. plan(price_factor) gives the electric plan per step. Returns one record per lap.

    start: 'grid' (from rest) or 'rolling' (at the braking-speed limit of the line, for tests).
    """
    n, ds = len(line.s), line.ds
    kap = _bends(line)
    zones = [False] * n if zones is None else list(zones)
    eta, p_ice, h_dt = car.driveline, car.ice_kw * 1e3, math.exp
    share_f, wide = (car.wheelbase - car.a) / car.wheelbase, body.tyre_rear
    c_slip, tan_c = 1.9, math.tan(math.pi / 3.8)
    rear_scale = body.disc_rear / body.disc_front
    c_df, c_dr = body.disc_front * body.disc_c, body.disc_rear * body.disc_c
    burn = 1 / (body.engine_eff * body.fuel_mj * 1e6)
    tf = tr = body.tyre_new
    bf = br = 300.0                                       # discs after the formation lap, assumed
    cell = body.coolant
    soc = lim.swing_j / 2 if soc_j is None else soc_j
    work_f = work_r = 0.0
    fuel, factor = fuel_kg, 1.0

    def refresh():
        g = [temperature_grip(body, t) * wear_grip(body, w) for t, w in ((tf, work_f), (tr, work_r / wide))]
        limits = _Limits(line, car, car.mass + max(fuel, 0.0), *g)
        return limits, _brake_speeds(line, car, body, limits), g

    now, target, g = refresh()
    turn = int(np.argmax(target))                         # refresh point: braking is furthest away here
    v = 0.0 if start == "grid" else min(target[0], 60.0)
    records, traces, finished, why = [], {}, True, None
    mass = now.mass
    for lap in range(1, laps + 1):
        ers = energy.Ers(lim, ds, plan(factor) if plan else [0.0] * n, soc, clamp=True)
        e = dict.fromkeys(LOSSES, 0.0)
        t_lap = ice_j = k_out = k_in = refuse = kinetic_fuel = sliding = 0.0
        ke0, fuel0, soc0 = 0.5 * mass * v * v, fuel, soc
        hot = [tf, tr, bf, br, cell] * 2                  # highest, then lowest
        low_soc = high_soc = soc
        top, grip_use, power_over, side_g, brake_use = 0.0, 0.0, 0.0, 0.0, 0.0
        trace = []
        for i in range(n):
            if i == turn:
                old = mass
                now, target, g = refresh()
                mass = now.mass
                kinetic_fuel += 0.5 * (old - mass) * v * v  # burned fuel takes its kinetic energy along
            u0, bend, wing = v * v, kap[i], zones[i]
            cd = 0.5 * car.rho * car.cd_a * (body.straight_cd if wing else 1.0)
            cl = 0.5 * car.rho * car.cl_a * (body.straight_cl if wing else 1.0)
            vm, slip = max(v, 1.0), 0.0
            electric = lap > 1 or v > 50 / 3.6 or start != "grid"   # 2026 rule C5.2.12, used for both cars
            for _ in range(4):                            # limits and forces at the middle of the step
                um = vm * vm
                q = vm / DV
                c = int(q)
                q -= c
                side = um * bend
                use_y = side / (now.side[c] + q * (now.side[c + 1] - now.side[c]))
                full = mass * (now.drive[c] + q * (now.drive[c + 1] - now.drive[c]))
                most = full * math.sqrt(1 - use_y * use_y) if use_y < 1 else 0.0
                f = (p_ice + (ers.offer(i, vm) if electric else 0.0)) * eta / (vm * (1 + slip))
                push = f if f < most else most
                use_x = push / full
                use = math.sqrt(use_x * use_x + use_y * use_y)
                scale = math.tan(math.asin(min(use, 1.0)) / c_slip) / tan_c / use if use > 0 else 0.0
                slip = body.slip_ratio * scale * use_x
                skew = body.slip_angle * scale * use_y
                resist = cd * um + car.crr * (mass * G + cl * um) + mass * side * skew
                v1 = math.sqrt(max(u0 + 2 * ds / mass * (push - resist), 0.25))
                vm = 0.5 * (v + v1)
            by_power = f < most
            goal = target[(i + 1) % n]
            if v1 > goal:
                v1, by_power = goal, False
                if wing:                                  # the wings close when the driver lifts or brakes
                    cd, cl = 0.5 * car.rho * car.cd_a, 0.5 * car.rho * car.cl_a
                vm = 0.5 * (v + v1)
            um = vm * vm
            q = vm / DV
            c = int(q)
            q -= c
            side = um * bend
            use_y = side / (now.side[c] + q * (now.side[c + 1] - now.side[c]))
            grip_use = max(grip_use, use_y)
            side_g = max(side_g, side)
            use_y = min(use_y, 1.0)
            dt = ds / vm
            pull = mass * side * skew
            base = 0.5 * mass * (v1 * v1 - u0) / ds + cd * um + car.crr * (mass * G + cl * um)
            need = base + pull
            if need < 0:
                hold = mass * (now.brake[c] + q * (now.brake[c + 1] - now.brake[c]))
                for _ in range(3):                        # braking adds slip, and slip adds cornering drag
                    use_x = -need / hold
                    use = math.sqrt(use_x * use_x + use_y * use_y)
                    scale = math.tan(math.asin(min(use, 1.0)) / c_slip) / tan_c / use
                    if base + mass * side * body.slip_angle * scale * use_y >= 0:
                        break
                    pull = mass * side * body.slip_angle * scale * use_y
                    need = base + pull
            front_j = share_f * pull * ds                 # friction work of each axle
            rear_j = (1 - share_f) * pull * ds
            e["drag"] += cd * um * ds
            e["rolling"] += car.crr * (mass * G + cl * um) * ds
            e["cornering"] += pull * ds
            if need >= 0:
                if not by_power:
                    use_x = need / full
                    use = math.sqrt(use_x * use_x + use_y * use_y)
                    slip = body.slip_ratio * use_x * (math.tan(math.asin(min(use, 1.0)) / c_slip) / tan_c / use if use > 0 else 0.0)
                wheel = need * vm * (1 + slip)
                crank = wheel / eta
                if by_power or crank > p_ice:
                    asked = ers.offer(i, vm) if electric else 0.0
                    power_over = max(power_over, crank - p_ice - asked)
                    # The last bit of the speed iteration must not count as charging.
                    ice_w, k_w, spare = (crank, 0.0, 0.0) if crank < p_ice and asked >= 0 else (p_ice, crank - p_ice, 0.0)
                else:
                    ice_w, k_w, spare = crank, 0.0, p_ice - crank
                ers.settle(i, dt, vm, 0.0, spare, k_w, by_power)
                e["driveline"] += (crank - wheel) * dt
                e["tyre_slip"] += need * slip * ds
                rear_j += need * slip * ds
                harvest = (ers.part_in[i] + ers.clip_in[i]) / lim.k_eff
                shaft = ice_w * dt + ers.part_in[i] / lim.k_eff
                ice_j += shaft
                fuel -= shaft * burn
                k_out += ers.out[i] * lim.k_eff
                k_in += harvest
                disc_f = disc_r = 0.0
            else:
                brake = -need
                back = now.back[c] + q * (now.back[c + 1] - now.back[c])
                use_x = brake / hold
                use = math.sqrt(use_x * use_x + use_y * use_y)
                brake_use = max(brake_use, use)
                slip = body.slip_ratio * use_x * (math.tan(math.asin(min(use, 1.0)) / c_slip) / tan_c / use if use > 0 else 0.0)
                lost = brake * slip * ds
                left = brake * ds - lost
                ers.settle(i, dt, vm, left / dt * back / lim.rear_brake, 0.0, 0.0, False)
                k_wheel = ers.brake_in[i] / lim.k_eff
                disc_f, disc_r = left * (1 - back), left * back - k_wheel
                e["tyre_slip"] += lost
                e["discs_front"] += disc_f
                e["discs_rear"] += disc_r
                e["mguk_wheel"] += k_wheel
                front_j += lost * (1 - back)
                rear_j += lost * back
            # Heat. Rolling work is flexing, so all of it stays in the tyre.
            flex = car.crr * (mass * G + cl * um) * ds
            blow = (max(vm, 5.0) / 50) ** 0.8
            wall = body.tyre_ha * blow
            fade = h_dt(-wall * dt / body.tyre_c)
            end = body.air + (body.tyre_share * front_j + share_f * flex) / dt / wall
            tf = end + (tf - end) * fade
            end = body.air + (body.tyre_share * rear_j + (1 - share_f) * flex) / dt / (wall * wide)
            tr = end + (tr - end) * fade
            for axle, (power, scale_c, cap) in enumerate(((disc_f, 1.0, c_df), (disc_r, rear_scale, c_dr))):
                temp = br if axle else bf
                k1, k0 = temp + KELVIN, body.air + KELVIN
                glow = 0.8 * SIGMA * body.disc_area * scale_c * (k1 * k1 + k0 * k0) * (k1 + k0)
                temp = heat(temp, power / dt, body.disc_ha * scale_c * blow + glow, body.air, cap, dt)
                if axle:
                    br = temp
                else:
                    bf = temp
            net = ers.out[i] - ers.hot[i] - ers.brake_in[i] - ers.part_in[i] - ers.clip_in[i]
            waste = net * (1 / lim.es_eff - 1) if net > 0 else -net * (1 - lim.es_eff)
            refuse += waste
            cell = heat(cell, waste / dt, body.battery_ua, body.coolant, body.battery_c, dt)
            work_f += front_j
            work_r += rear_j
            sliding += front_j + rear_j
            t_lap += dt
            if lap in trace_laps:
                trace.append((v, push if need >= 0 else need, soc, bf, tr))
            soc = ers.soc
            low_soc, high_soc = min(low_soc, soc), max(high_soc, soc)
            for k, temp in enumerate((tf, tr, bf, br, cell)):
                if temp > hot[k]:
                    hot[k] = temp
                elif temp < hot[k + 5]:
                    hot[k + 5] = temp
            v = v1
            top = max(top, v)
            if fuel <= 0:
                finished, why = False, f"The fuel ran out on lap {lap}"
                break
        if not finished:
            break
        stopped = pit_j = 0.0
        if lap in stops and lap < laps:
            slow = min(v, body.pit_speed)
            pit_j, v, stopped = 0.5 * mass * (v * v - slow * slow), slow, body.pit_loss
            tf = tr = body.tyre_new
            work_f = work_r = 0.0
            now, target, g = refresh()
            kinetic_fuel += 0.5 * (mass - now.mass) * v * v
            mass = now.mass
        ke1 = 0.5 * mass * v * v
        spent = sum(e.values()) + pit_j + kinetic_fuel + ke1 - ke0
        supplied = ice_j + k_out - k_in
        moved = sum(ers.hot) + sum(ers.brake_in) + sum(ers.part_in) + sum(ers.clip_in) - sum(ers.out) - refuse
        records.append(dict(
            lap=lap, time_s=t_lap + stopped, stop=bool(stopped), fuel_kg=fuel, fuel_used_kg=fuel0 - fuel, mass_kg=car.mass + fuel,
            top_kmh=top * 3.6, side_g=side_g / G, grip_front=g[0], grip_rear=g[1],
            fuel_mj=(fuel0 - fuel) * body.fuel_mj, engine_mj=ice_j / 1e6, deployed_mj=sum(ers.out) / 1e6,
            recharge_mj=ers.recharged / 1e6, mguh_mj=max(sum(ers.hot), 0.0) / 1e6, mguk_brake_mj=e["mguk_wheel"] / 1e6,
            friction_brake_mj=(e["discs_front"] + e["discs_rear"]) / 1e6, **{f"{k}_mj": e[k] / 1e6 for k in LOSSES if k != "mguk_wheel"},
            sliding_mj=sliding / 1e6, soc_end_mj=soc / 1e6, soc_min_mj=low_soc / 1e6, soc_max_mj=high_soc / 1e6,
            battery_loss_mj=refuse / 1e6, **{f"{k}_{w}_c": hot[j + 5 * (w == 'min')] for j, k in enumerate(
                ("tyre_front", "tyre_rear", "disc_front", "disc_rear", "battery")) for w in ("max", "min")},
            residual_j=supplied - spent, store_residual_j=moved - (soc - soc0), grip_use=grip_use, brake_use=brake_use, power_over_w=power_over))
        if trace:
            traces[lap] = np.array(trace)
        # Dearer energy when the store is low, cheaper when it is full. Bounded, or a long full store would wind it up.
        factor = min(20.0, max(0.05, factor * math.exp(0.5 * (0.5 - soc / lim.swing_j))))
    return dict(laps=records, traces=traces, finished=finished, why=why, final=dict(soc=soc, fuel=fuel, mass=mass, v=v))


@lru_cache(maxsize=16)
def _prepared(circuit, era, half_width, n, car, lim):
    """The road, and an electric plan from the point-mass optimiser at half fuel."""
    line = _track.outline(circuit, n, half_width=half_width)
    base = energy.optimise(line, replace(car, mass=car.mass + 50), lim)

    def plan(factor):
        return energy._plan(base["price"] * factor, base["value"], base, lim, car).tolist()
    return line, plan


def run(circuit="monaco", era="2026", laps=None, stops=(), fuel_kg=None, n=POINTS, half_width=3.0, car=None, body=None, trace=True, **changes):
    """Simulate a race. Without fuel_kg the tank holds what the race needs plus the reserve. `changes` edit the body."""
    car, body = car or CARS[era], replace(body or BODIES[era], **changes)
    laps = laps_for(circuit) if laps is None else laps
    if not 1 <= laps <= MAX_LAPS:
        raise InputError(f"laps must be between 1 and {MAX_LAPS}")
    stops = tuple(sorted(set(stops)))
    if any(not 1 <= s < laps for s in stops):
        raise InputError("a stop must come after lap 1 or later and before the last lap")
    lim = energy.limits(era, circuit, "race")
    line, plan = _prepared(circuit, era, half_width, n, car, lim)
    zones = straight_zones(line) if era == "2026" and circuit != "monaco" else None
    go = lambda k, fuel, **kw: march(line, car, body, lim, k, fuel, plan=plan, zones=zones, **kw)
    if fuel_kg is None:                                   # burn per lap at two loads, then a straight line between them
        light, heavy = (go(6, f, start="rolling")["laps"][-1]["fuel_used_kg"] for f in (10., 110.))
        slope = (heavy - light) / 100
        base = light - 10 * slope
        need = body.reserve
        for _ in range(laps):                             # backwards from the flag
            need += base + slope * need
        fuel_kg = need
    out = go(laps, fuel_kg, stops=stops, trace_laps={min(2, laps), laps} if trace else ())
    return dict(out, line=line, car=car, body=body, lim=lim, fuel_start_kg=fuel_kg, planned=laps, stops=stops, zones=zones, circuit=circuit, era=era)


# --------------------------------------------------------------------------- answers

COLUMNS = ("time_s", "fuel_kg", "fuel_used_kg", "mass_kg", "engine_mj", "deployed_mj", "recharge_mj", "mguk_brake_mj",
           "friction_brake_mj", "soc_min_mj", "soc_end_mj", "soc_max_mj", "tyre_front_max_c", "tyre_rear_max_c",
           "disc_front_max_c", "disc_rear_max_c", "battery_max_c", "grip_front", "grip_rear", "top_kmh")


def checks(r) -> dict:
    """Conservation and limit checks of one run. `ok` needs all of them."""
    rows, lim = r["laps"], r["lim"]
    if not rows:
        return dict(ok=False)
    hot = {k: [round(min(x[k + "_min_c"] for x in rows), 1), round(max(x[k + "_max_c"] for x in rows), 1)]
           for k in ("tyre_front", "tyre_rear", "disc_front", "disc_rear", "battery")}
    out = dict(
        lap_residual_j=max(abs(x["residual_j"]) for x in rows), race_residual_j=abs(sum(x["residual_j"] for x in rows)),
        store_residual_j=max(abs(x["store_residual_j"]) for x in rows),
        soc_mj=[min(x["soc_min_mj"] for x in rows), max(x["soc_max_mj"] for x in rows)], soc_limit_mj=[0.0, lim.swing_j / 1e6],
        recharge_mj=max(x["recharge_mj"] for x in rows), recharge_limit_mj=lim.recharge_j / 1e6,
        power_over_w=max(x["power_over_w"] for x in rows), grip_use=max(x["grip_use"] for x in rows), brake_use=max(x["brake_use"] for x in rows), temperatures_c=hot)
    out["ok"] = bool(
        out["lap_residual_j"] < 1 and out["store_residual_j"] < 1 and out["soc_mj"][0] > -1e-3 and out["soc_mj"][1] < lim.swing_j / 1e6 + 1e-3
        and out["recharge_mj"] < out["recharge_limit_mj"] + 1e-3 and out["grip_use"] < 1.03 and out["brake_use"] < 1.03
        and out["power_over_w"] < 3e3
        and all(r["body"].air - 1 <= a and b < 1500 for a, b in hot.values()))
    return out


def report(r) -> dict:
    """JSON answer for the page: one column per quantity, one entry per lap."""
    rows, line = r["laps"], r["line"]
    digits = lambda k: 1 if k.endswith(("_c", "_kmh")) else 3
    pick = range(0, len(line.s), 3)
    return dict(
        kind="simulated", circuit=r["circuit"], era=r["era"], planned=r["planned"], finished=r["finished"], why=r["why"], stops=list(r["stops"]),
        fuel_start_kg=round(r["fuel_start_kg"], 2), total_s=round(sum(x["time_s"] for x in rows), 2),
        fastest_s=round(min((x["time_s"] for x in rows), default=0), 3), lap=[x["lap"] for x in rows],
        columns={k: [round(float(x[k]), digits(k)) for x in rows] for k in COLUMNS},
        shares_mj={k: round(sum(x[k + "_mj"] for x in rows), 2) for k in LOSSES if k != "mguk_wheel"} | {"mguk_wheel": round(sum(x["mguk_brake_mj"] for x in rows), 2)},
        speed={str(k): [round(float(t[i, 0]) * 3.6, 1) for i in pick if i < len(t)] for k, t in r["traces"].items()},
        distance=[round(float(line.s[i])) for i in pick], checks=checks(r),
        limits=dict(soc_mj=r["lim"].swing_j / 1e6, recharge_mj=r["lim"].recharge_j / 1e6, mguk_kw=350 if r["era"] == "2026" else 120,
                    curve=r["lim"].mode, active_aero=bool(r["zones"] is not None and np.any(r["zones"]))),
        line=dict(line.provenance, length_m=round(line.length, 1)), car=r["car"].table(), car_note=CAR_NOTE, body=r["body"].table(), limitations=LIMITATIONS)
