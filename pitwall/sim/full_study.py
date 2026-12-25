"""Score the whole-race simulator as docs/SIMULATOR.md announced it. python -m pitwall.sim.full_study [choose|score|sensitivity|speed|lengths|title|save]

Every race is simulated from its grid with parameters of earlier races only. Results: reports/twin_v7.json.
"""
import json
import resource
import sys
import time
import warnings
from dataclasses import replace
from functools import lru_cache

import numpy as np

from .. import planner, strategy
from ..config import REPORTS, InputError, save_model
from ..predict import fill_to, paired, softmax
from ..season import entries, fit_order, strength
from . import facts, full, title

FILE = REPORTS / "twin_v7.json"
FIRST, DEV = 12, 46         # races 13 to 46 choose, the rest are used seasons
DRAWS, TRACED = 2000, 100
FLOOR = .00075              # smallest chance, .3 wins in 400 draws as in study.py
SPREADS, EASES = (1., 1.5, 2.), (.5, 1., 2.)
COUNTS = ("stops", "retired", "slow", "overtakes", "margin")


def note(**new):
    out = json.loads(FILE.read_text()) if FILE.exists() else dict(kind="simulated")
    out.update(new)
    FILE.write_text(json.dumps(out, indent=1) + "\n")


def tyre_beta(f):
    """Tyre costs known before the race. None before any tyre record."""
    try:
        q = strategy.parameters(f["season"], f["circuit"], f["round"])
    except InputError:
        return None
    return planner.known_costs(q, f["typical"]).beta


def setup(f, p, draws=DRAWS, seed=None, **kw):
    """The race of one record, from its grid. Reads the grid, the form before the race, the scheduled distance and earlier races."""
    args = dict(laps=f["scheduled"], circuit=f["circuit"], draws=draws, seed=f["season"] * 100 + f["round"] if seed is None else seed, beta=tyre_beta(f), rules=planner.rules_for(f["season"], f["circuit"], ()))
    return full.Race(p, f["grid"], f["form"], **{**args, **kw})


@lru_cache(maxsize=128)
def fitted(i, spread=1., ease=1.):
    """Parameters for race i of the archive, from the races before it."""
    return full.fit(facts.archive()[:i], spread, ease)


def simulated(i, spread=1., ease=1., p=None, extra=True):
    f = facts.archive()[i]
    p = p or fitted(i, spread, ease)
    r = full.run(setup(f, p))
    s = full.summary(r)
    out = dict(win=(s["win"] + FLOOR) / (1 + FLOOR * f["cars"]), podium=np.clip(s["podium"], FLOOR, 1 - FLOOR), place=s["place"], low=s["low"], high=s["high"])
    if extra:
        t = full.run(setup(f, p, TRACED, trace=True)).trace
        pos, pits, slow, running, on = (np.stack([x[k] for x in t]) for k in ("pos", "pits", "slow", "running", "on"))
        moves = [facts.overtakes(np.where(running[:, n], pos[:, n], 99), facts.crowd(pits[:, n], running[:, n]), slow[:, n], running[:, n]) for n in range(TRACED)]
        out["counts"] = dict(stops=s["stops"], retired=s["retired"], slow=s["slow"], overtakes=np.array(moves), margin=s["margin"][np.isfinite(s["margin"])])
    return out


def seen(f):
    return dict(stops=float(f["stops"].mean()), retired=len(f["retired"]), slow=int(f["slow"].sum()), overtakes=f["overtakes"], margin=f["margin"])


def losses(f, q):
    """(win, podium, order) errors of one race."""
    win, podium, place = f["final"] == 1, f["final"] <= 3, q["place"]
    p = np.clip(q["podium"], 1e-6, 1 - 1e-6)
    return float(-np.log(q["win"][win][0])), float(-np.where(podium, np.log(p), np.log(1 - p)).mean()), float(np.abs(place - f["final"]).mean())


def baselines(i):
    """Grid only and grid with form, from earlier races."""
    F = facts.archive()
    f, past = F[i], F[:i]
    m = f["cars"]
    win, podium, n = np.full(30, .3), np.full(30, .5), np.full(30, 1.5)
    for q in past:
        g = q["grid"].astype(int)
        win[g] += q["final"] == 1
        podium[g] += q["final"] <= 3
        n[g] += 1
    g = f["grid"].astype(int)
    out = {"Grid only": dict(win=win[g] / win[g].sum(), podium=fill_to((podium / n)[g][None], np.ones((1, m), bool), 3)[0], place=g + 1.)}
    e = events()
    now = f["season"] * 100 + f["round"]
    model = fit_order([d for k, d in e.items() if 202306 <= k < now], True)
    d = e[now].sort_values("driver_number")
    s = strength(model, d)
    noise = np.random.default_rng(7).gumbel(size=(4000, m))
    rank = np.argsort(np.argsort(-(s + noise), 1), 1)
    out["Grid and form"] = dict(win=softmax(s), podium=np.clip((rank < 3).mean(0), 1e-3, 1 - 1e-3), place=rank.mean(0) + 1)
    return out


@lru_cache(maxsize=1)
def events():
    return dict(tuple(entries().groupby("order")))


def choose():
    """The two settings of the plan on races 13 to 46."""
    F, rows = facts.archive(), {}
    for spread in SPREADS:
        for ease in EASES:
            e = np.array([losses(F[i], simulated(i, spread, ease, extra=False)) for i in range(FIRST, DEV)])
            rows[f"{spread:g} {ease:g}"] = dict(spread=spread, ease=ease, win=float(e[:, 0].mean()), podium=float(e[:, 1].mean()), order=float(e[:, 2].mean()), rule=float(e[:, :2].mean()))
            print(rows[f"{spread:g} {ease:g}"], flush=True)
    best = min(rows.values(), key=lambda r: r["rule"])
    note(chosen=dict(spread=best["spread"], ease=best["ease"], races=DEV - FIRST, tried=list(rows.values())))


def settings():
    c = json.loads(FILE.read_text())["chosen"]
    return c["spread"], c["ease"]


def score():
    F, (spread, ease) = facts.archive(), settings()
    blocks = {"2023 and 2024, used to choose": range(FIRST, DEV), "2025, development": [i for i in range(DEV, len(F)) if F[i]["season"] == 2025], "2026, development": [i for i in range(DEV, len(F)) if F[i]["season"] == 2026]}
    out, rows = {}, []
    for name, races in blocks.items():
        err, miss, cover, cars = {}, {k: [] for k in COUNTS}, {k: [] for k in COUNTS}, []
        for i in races:
            f, q, truth = F[i], simulated(i, spread, ease), seen(F[i])
            for model, x in {"Simulator": q, **baselines(i)}.items():
                err.setdefault(model, []).append(losses(f, x))
            row = dict(season=f["season"], round=f["round"], circuit=f["circuit"], win=err["Simulator"][-1][0], win_grid=err["Grid only"][-1][0], order=err["Simulator"][-1][2], order_grid=err["Grid only"][-1][2])
            for k in COUNTS:
                v = q["counts"][k]
                a, b = np.percentile(v, [10, 90])
                centre = float(np.median(v) if k == "margin" else np.mean(v))
                miss[k].append(centre - truth[k])
                cover[k].append(bool(a <= truth[k] <= b))
                row[k] = [round(float(truth[k]), 2), round(centre, 2), round(float(a), 2), round(float(b), 2)]
            cars.append(float(((q["low"] <= f["final"]) & (f["final"] <= q["high"])).mean()))
            rows.append(row)
        E = {k: np.array(v) for k, v in err.items()}
        block = dict(races=len(races), models={m: dict(win=float(v[:, 0].mean()), podium=float(v[:, 1].mean()), order=float(v[:, 2].mean()), vs_grid={k: paired(v[:, j], E["Grid only"][:, j]) for j, k in enumerate(("win", "podium", "order"))},
                                                       vs_grid_form={k: paired(v[:, j], E["Grid and form"][:, j]) for j, k in enumerate(("win", "podium", "order"))}) for m, v in E.items()},
                     counts={k: dict(seen=float(np.mean([r[k][0] for r in rows[-len(races):]])), simulated=float(np.mean([r[k][1] for r in rows[-len(races):]])), miss=paired(miss[k], np.zeros(len(races))), covered=float(np.mean(cover[k]))) for k in COUNTS}, places_covered=float(np.mean(cars)))
        out[name] = block
        print(name, json.dumps(block, indent=None)[:3000], flush=True)
    note(scores=out, races=rows, intervals="95%, races resampled. Coverage is of 80% intervals")


def sensitivity():
    """What moves when one parameter moves, average over seven races of 2024, the same luck. No real race is scored here."""
    F, p = facts.archive(), full.fit(facts.archive()[:DEV], *settings())
    pick = [i for i in range(DEV) if F[i]["season"] == 2024 and F[i]["cars"] == 20][::3]
    changes = {"as fitted": {}, "pace error doubled": dict(pace_sd=p.pace_sd * 2), "pace error halved": dict(pace_sd=p.pace_sd / 2), "lap noise doubled": dict(lap_sd=p.lap_sd * 2), "wear doubled": dict(wear=p.wear * 2), "passing odds doubled": dict(passing=(p.passing[0] + np.log(2), p.passing[1])),
               "passing odds halved": dict(passing=(p.passing[0] - np.log(2), p.passing[1])), "stop 5 s dearer": dict(pit={k: v + 5 for k, v in p.pit.items()}, pit_mean=p.pit_mean + 5), "no cautions": dict(caution=0., caution_retired=0., first_caution=0.), "cautions doubled": dict(caution=p.caution * 2, caution_retired=min(p.caution_retired * 2, 1), first_caution=p.first_caution * 2),
               "retirements doubled": dict(retire=p.retire * 2, retire_first=p.retire_first * 2), "calm start": dict(start_sd=.1, start_trouble=0.)}
    out = {}
    for name, c in changes.items():
        rows = []
        for i in pick:
            f = F[i]
            r = full.run(setup(f, replace(p, **c), 1000, beta=None))
            t = full.run(setup(f, replace(p, **c), 50, beta=None, trace=True)).trace
            pos, pits, slow, run = (np.stack([x[k] for x in t]) for k in ("pos", "pits", "slow", "running"))
            s, pole = full.summary(r), int(np.argmin(f["grid"]))
            rows.append((s["win"][pole], np.abs(s["place"] - f["grid"] - 1).mean(), np.median(s["margin"][np.isfinite(s["margin"])]), s["stops"].mean(), np.mean([facts.overtakes(pos[:, n], pits[:, n], slow[:, n], run[:, n]) for n in range(50)])))
        out[name] = dict(zip(("pole_wins", "places_from_grid", "margin_s", "stops", "overtakes"), np.round(np.mean(rows, 0), 3).tolist()))
        print(name, out[name], flush=True)
    note(sensitivity=dict(races=len(pick), draws=1000, results=out))


def field_of(cars):
    """A made-up field for speed and length tests: grid order, form falling evenly from front to back."""
    return np.arange(cars), np.linspace(.9, .1, cars)[:, None].repeat(4, 1)


def speed():
    p, out = full.fit(facts.archive()[:DEV], *settings()), []
    for n in (100, 1000, 10000):
        t = time.perf_counter()
        full.run(full.Race(p, *field_of(22), 78, "monaco", n, 1))
        out.append(dict(races=n, laps=78, cars=22, seconds=round(time.perf_counter() - t, 2), peak_mb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)))
        print(out[-1], flush=True)
    note(speed=dict(kind="measured", note="One core. Peak memory of the whole process, archive included", runs=out))


def lengths():
    """No run may end early, and a shortened one must end where it should."""
    p, out = full.fit(facts.archive()[:DEV], *settings()), []
    calm = replace(p, abandon=0.)
    for laps in (44, 50, 58, 60, 70, 71, 72, 78, 90, 100, 150):
        r = full.run(full.Race(calm, *field_of(20 if laps < 90 else 22), laps, None, 1000, laps, limit=None))
        out.append(dict(laps=laps, races=1000, shortest=int(r.last.min()), longest=int(r.last.max()), laps_driven=r.lap))
    cut = full.run(full.Race(calm, *field_of(20), 78, "monaco", 1000, 5, stop_after=51))
    late = full.run(full.Race(calm, *field_of(20), 78, None, 1000, 5, lap_time=100.))
    open_ = full.run(full.Race(p, *field_of(20), 78, "monaco", 10000, 6))
    note(lengths=dict(no_limit=out, stopped_after_51=dict(shortest=int(cut.last.min()), longest=int(cut.last.max()), points_for_first=float(cut.points().max())),
                      two_hours_at_100_s=dict(shortest=int(late.last.min()), longest=int(late.last.max()), ended=full.summary(late)["ended"]), monaco_all_rules=full.summary(open_)["ended"]))
    print(json.dumps(json.loads(FILE.read_text())["lengths"]))


def titles():
    """One example per season, before the last third of the season."""
    F, out = facts.archive(), []
    for season, rd in ((2025, 18), (2026, 18)):
        i = next(j for j, f in enumerate(F) if (f["season"], f["round"]) == (season, rd))
        r = full.run(setup(F[i], fitted(i, *settings()), 4000))
        out.append(title.consequences(season, rd, r, F[i]["codes"]))
        print(json.dumps(out[-1]), flush=True)
    note(title=out)


def save():
    F, (spread, ease) = facts.archive(), settings()
    p = full.fit(F[:DEV], spread, ease)
    save_model("full_race.pkl", p, data="2023 and 2024 races", note="Whole-race simulator of version 7. Simulated output only", scores=json.loads(FILE.read_text()).get("scores") and {k: v["models"]["Simulator"]["win"] for k, v in json.loads(FILE.read_text())["scores"].items()})
    note(parameters=full.described(p))


STEPS = dict(choose=choose, score=score, sensitivity=sensitivity, speed=speed, lengths=lengths, title=titles, save=save)

if __name__ == "__main__":
    warnings.filterwarnings("ignore")
    for step in sys.argv[1:] or STEPS:
        STEPS[step]()
