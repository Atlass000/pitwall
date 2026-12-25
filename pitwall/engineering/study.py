"""Checks of the full-race model, saved as reports/engineering_v7.json. python -m pitwall.engineering.study [part ...]

Runs of 44 to 150 laps, step halving, a drift control, sensitivities and a comparison with public or archived facts.
Takes about ten minutes on one core. The comparison needs the private race store and is skipped without it.
"""
import json
import platform
import resource
import sys
import time
from dataclasses import fields

import numpy as np

from ..config import REPORTS, STORE
from . import energy, race, track, vehicle

FILE = REPORTS / "engineering_v7.json"
LAPS = (44, 78, 90, 100, 150)


def total(r):
    return sum(x["time_s"] for x in r["laps"])


def lengths():
    out = []
    for era in ("2025", "2026"):
        for laps in LAPS:
            race.run("monaco", era, 2)                    # the road and the plan are prepared outside the clock
            start = time.process_time()
            r = race.run("monaco", era, laps, stops=(laps // 2,))
            spent = time.process_time() - start
            rows, late = r["laps"], r["laps"][-20:]
            slope = lambda k: float(np.polyfit([x["lap"] for x in late], [x[k] for x in late], 1)[0])
            out.append(dict(
                era=era, laps=laps, finished=r["finished"], total_s=round(total(r), 2), stop_after=laps // 2,
                fastest_s=round(min(x["time_s"] for x in rows), 3), first_s=round(rows[0]["time_s"], 3), last_s=round(rows[-1]["time_s"], 3),
                fuel_start_kg=round(r["fuel_start_kg"], 2), fuel_end_kg=round(rows[-1]["fuel_kg"], 2), checks=race.checks(r),
                per_lap_last_20={k: float(f"{slope(k):.3g}") for k in ("time_s", "soc_end_mj", "tyre_rear_max_c", "disc_front_max_c", "battery_max_c")},
                cpu_s=round(spent, 2), peak_memory_mb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)))
            print(era, laps, out[-1]["total_s"], out[-1]["checks"]["ok"], out[-1]["cpu_s"], flush=True)
    return out


def drift():
    """Fuel that weighs nothing and tyres that never wear: every lap after the warm-up must be the same."""
    r = race.run("monaco", "2026", 150, fuel_kg=20., fuel_mj=1e9, wear_grip=0.0)
    t = [x["time_s"] for x in r["laps"]]
    return dict(laps=150, lap_50_s=t[49], lap_150_s=t[149], difference_s=t[149] - t[49], spread_s=float(np.ptp(t[49:])))


def convergence():
    out = {}
    for era in ("2025", "2026"):
        rows = []
        for n in (600, 1200, 2400):
            r = race.run("monaco", era, 78, n=n, trace=False, fuel_kg=95.)
            if not r["finished"]:
                raise RuntimeError(r["why"])               # a short race would look like a fast one
            x = r["laps"][-1]
            rows.append(dict(points=n, step_m=round(r["line"].ds, 3), race_s=total(r), fuel_kg=95. - x["fuel_kg"],
                             tyre_rear_c=x["tyre_rear_max_c"], disc_front_c=x["disc_front_max_c"]))
            print(era, rows[-1], flush=True)
        a, b, c = rows
        order = {k: float(np.log2(abs((a[k] - b[k]) / (b[k] - c[k])))) for k in ("race_s", "fuel_kg", "tyre_rear_c", "disc_front_c")}
        out[era] = dict(rows=rows, order=order, change_600_to_2400_s=c["race_s"] - a["race_s"], change_pct=100 * (c["race_s"] / a["race_s"] - 1))
    # One flying lap with full deployment on ever finer steps. The electric plan of a race is solved again on each grid,
    # which hides the order of the race time. Here nothing but the step changes.
    lim, laps = energy.limits("2025", "monaco", "race"), []
    for n in (600, 1200, 2400, 4800):
        r = race.march(track.outline("monaco", n), race.CARS["2025"], race.BODIES["2025"], lim, 3, 20., plan=lambda f, n=n: [1.0] * n)
        laps.append(dict(points=n, lap_s=r["laps"][2]["time_s"]))
    t = [x["lap_s"] for x in laps]
    # The order is only defined while the steps shrink in one direction. Which limit is active changes with the grid, so it may not be.
    steps = np.diff(t)
    order = [float(np.log2(x / y)) if x * y > 0 else None for x, y in zip(steps, steps[1:])]
    out["lap"] = dict(rows=laps, order=order, change_600_to_4800_s=t[-1] - t[0])
    # The integrator alone, on a smooth road without corners or limits: constant power against drag, solved in closed form.
    car, m = vehicle.CAR_2025, 800.
    k = .5 * car.rho * car.cd_a
    vt = (car.ice_kw * 1e3 / k) ** (1 / 3)
    exact = (vt ** 3 - (vt ** 3 - 40. ** 3) * np.exp(-3 * k * 800 / m)) ** (1 / 3)
    errors = []
    for n in (50, 100, 200):
        ds, v = 800 / n, 40.
        for _ in range(n):
            vm = v
            for _ in range(4):
                vm = .5 * (v + np.sqrt(v * v + 2 * ds / m * (car.ice_kw * 1e3 / vm - k * vm * vm)))
            v = 2 * vm - v
        errors.append(float(v - exact))
    out["straight"] = dict(points=[50, 100, 200], error_m_s=errors, order=[float(np.log2(abs(a / b))) for a, b in zip(errors, errors[1:])])
    return out


def sensitivity(era="2026", laps=30):
    """Each number up and down by 10 %, one at a time, over 30 laps with a fixed fuel load."""
    base = race.run("monaco", era, laps, fuel_kg=40., trace=False)
    line, plan = race._prepared("monaco", era, 3.0, race.POINTS, base["car"], base["lim"])

    def go(car=base["car"], body=base["body"], lim=base["lim"], road=line):
        r = race.march(road, car, body, lim, laps, 40., plan=plan)
        x = r["laps"][-1]
        return np.array([total(r) / len(r["laps"]), (40. - x["fuel_kg"]) / len(r["laps"]), x["tyre_rear_max_c"], x["disc_front_max_c"], x["battery_max_c"]])
    from dataclasses import replace
    rows = []
    for kind, thing in (("car", base["car"]), ("body", base["body"])):
        for f in fields(thing):
            value = getattr(thing, f.name)
            if f.name in ("reserve", "pit_loss", "pit_speed", "straight_cd", "straight_cl", "tyre_new"):
                continue                                  # not used in this run, or gone after the first laps
            hi, lo = (go(**{kind: replace(thing, **{f.name: value * s})}) for s in (1.1, .9))
            rows.append(dict(name=f.name, value=value, kind=f.metadata["kind"], change="10 %", lap_s=round(float(hi[0] - lo[0]) / 2, 4),
                             fuel_kg_lap=round(float(hi[1] - lo[1]) / 2, 5), tyre_rear_c=round(float(hi[2] - lo[2]) / 2, 2),
                             disc_front_c=round(float(hi[3] - lo[3]) / 2, 2), battery_c=round(float(hi[4] - lo[4]) / 2, 2)))
    hi, lo = (go(lim=replace(base["lim"], es_eff=e)) for e in (.99, .95))
    rows.append(dict(name="store_efficiency", value=.97, kind="assumed", change="0.02", lap_s=round(float(hi[0] - lo[0]) / 2, 4), fuel_kg_lap=round(float(hi[1] - lo[1]) / 2, 5),
                     tyre_rear_c=round(float(hi[2] - lo[2]) / 2, 2), disc_front_c=round(float(hi[3] - lo[3]) / 2, 2), battery_c=round(float(hi[4] - lo[4]) / 2, 2)))
    widths = [dict(half_width_m=w, smoothing_m=s, lap_s=round(float(go(road=track.outline("monaco", race.POINTS, s, w))[0]), 3))
              for w, s in ((0., 8.), (1.5, 8.), (3., 8.), (4., 8.), (5., 8.), (3., 4.), (3., 12.))]
    return dict(era=era, laps=laps, lap_s=round(total(base) / laps, 3), rows=sorted(rows, key=lambda r: -abs(r["lap_s"])), line=widths)


def measured(store):
    """Model against the archive. Only aggregates leave the store."""
    import duckdb
    c = duckdb.connect(str(store), read_only=True)
    out = dict(note="2025 and 2026 are used test seasons. No parameter was set from this table.", laps=[])
    for circuit, season in (("monaco", 2023), ("monaco", 2024), ("monaco", 2025), ("monaco", 2026), ("albert_park", 2024), ("albert_park", 2026)):
        q = c.execute("""SELECT min(lap_duration), quantile_cont(lap_duration, .5), max(st_speed), quantile_cont(st_speed, .5) FROM laps JOIN races USING (session_key)
                         WHERE circuit = ? AND season = ?""", [circuit, season]).fetchone()
        r = race.run(circuit, "2026" if season == 2026 else "2025")
        fast, middle = min(x["time_s"] for x in r["laps"]), float(np.median([x["time_s"] for x in r["laps"]]))
        out["laps"].append(dict(circuit=circuit, season=season, fastest_s=q[0], median_s=round(q[1], 3), trap_max_kmh=q[2], trap_median_kmh=q[3],
                                model_fastest_s=round(fast, 3), model_median_s=round(middle, 3), model_top_kmh=round(max(x["top_kmh"] for x in r["laps"]), 1),
                                fastest_error_pct=round(100 * (fast / q[0] - 1), 1), median_error_pct=round(100 * (middle / q[1] - 1), 1)))
    out["melbourne_sample"] = melbourne(c)
    return out


def melbourne(c, key=9693):
    """Sideways acceleration = speed squared times curvature, for five minutes on a drying track with intermediate tyres."""
    from scipy.spatial import cKDTree
    line = track.load("albert_park")
    tree = cKDTree(np.c_[line.x, line.y])
    side, speeds = [], []
    for (car,) in c.execute("SELECT DISTINCT driver_number FROM location WHERE session_key = ?", [key]).fetchall():
        g = c.execute("SELECT epoch(date) t, x, y FROM location WHERE session_key = ? AND driver_number = ? ORDER BY 1", [key, car]).df()
        s = c.execute("SELECT epoch(date) t, speed FROM car_data WHERE session_key = ? AND driver_number = ? ORDER BY 1", [key, car]).df()
        away, i = tree.query(np.c_[g.x, g.y] / 10)
        inside = (g.t >= s.t.min()) & (g.t <= s.t.max()) & (away < 10)
        v = np.interp(g.t[inside], s.t, s.speed) / 3.6
        side.append(v ** 2 * np.abs(line.kappa[i[inside]]) / vehicle.G)
        speeds.append(v * 3.6)
    side, speeds = np.concatenate(side), np.concatenate(speeds)
    out = dict(session=key, samples=len(side), conditions="drying track, intermediate tyres, OpenF1 car speed at the nearest GPS point",
               side_g_99=round(float(np.percentile(side, 99)), 2), side_g_999=round(float(np.percentile(side, 99.9)), 2), top_kmh=round(float(speeds.max()), 1), low_kmh=round(float(speeds.min()), 1))
    r = race.march(line, race.CARS["2025"], race.BODIES["2025"], energy.limits("2025"), 3, 50., plan=lambda f: [1.0] * len(line.s), trace_laps={3})
    v, k = r["traces"][3][:, 0], np.abs(line.kappa)
    model = v ** 2 * k / vehicle.G
    return out | dict(model_side_g_99=round(float(np.percentile(model, 99)), 2), model_side_g_max=round(float(model.max()), 2), model_top_kmh=round(float(v.max() * 3.6), 1),
                      model_low_kmh=round(float(v.min() * 3.6), 1), model="2025 car, dry tyres, same GPS line, same place-by-place curvature")


def comparison():
    path = STORE / "pitwall.duckdb"
    return measured(path) if path.exists() else None


JOBS = dict(lengths=lengths, drift=drift, convergence=convergence, sensitivity=sensitivity, measured=comparison)


def main(names):
    """Run all parts, or only the named ones and keep the rest of the stored report."""
    out = json.loads(FILE.read_text(encoding="utf8")) if names and FILE.exists() else {}
    out |= dict(kind="simulated", line="estimated from a public outline", python=platform.python_version(), numpy=np.__version__)
    for name in names or JOBS:
        out[name] = JOBS[name]()
        print(name, "done", flush=True)
    FILE.write_text(json.dumps(out, indent=1, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main(sys.argv[1:])
