"""One car at one lap: what the team will probably do, and what it should do. The two never share a number."""
import json
from functools import lru_cache
from typing import Annotated

import numpy as np
from fastapi import APIRouter, HTTPException, Path, Query

from . import horizon, planner, strategy, tyres, undercut
from .config import MODELS, REPORTS, InputError, load_model
from .features import FEATURES
from .state import State
from .strategy import DRY

router = APIRouter(prefix="/api/v1/plan", tags=["strategy"])
I = {n: i for i, n in enumerate(FEATURES)}
SLOW = {State.SAFETY_CAR, State.VIRTUAL_SAFETY_CAR}
STOPPED = {State.RED_FLAG, State.SUSPENDED, State.RESTARTING}
WET = ("INTERMEDIATE", "WET")
DRAWS = 300  # simulated races per plan


@lru_cache(maxsize=1)
def models():
    if not (MODELS / "stop_horizon.pkl").exists():
        raise HTTPException(503, "The stop forecast is not fitted. Run: python -m pitwall.strategy_study save")
    return load_model("stop_horizon.pkl"), load_model("first_stop.pkl")


@lru_cache(maxsize=1)
def scores():
    return json.loads((REPORTS / "strategy_v7.json").read_text())


@lru_cache(maxsize=1)
def past_stops():
    return horizon.changes()


@lru_cache(maxsize=1)
def past_lives():
    from .strategy_study import lives
    return lives()


@lru_cache(maxsize=64)
def life_model(season, rd):
    """Sets of earlier races only."""
    old, new = past_lives()
    before = new[(new.season < season) | ((new.season == season) & (new["round"] < rd))]
    return tyres.Life(share=True).fit(before if len(before) >= 200 else old)


def tyre_state(key, number, lap):
    """The set on the car after `lap` laps and the sets before it, from records that start no later than that lap. None without records."""
    from .api import query
    s = query("SELECT stint_number, lap_start, lap_end, compound, tyre_age_at_start FROM stints WHERE session_key = ? AND driver_number = ? AND lap_start <= ? ORDER BY stint_number", key, number, lap)
    if s.empty:
        return None
    now = s.iloc[-1]
    # A later lap_end is a fact of the future. It is used only to skip empty records, which end before they begin.
    return dict(compound=str(now.compound), age=int(now.tyre_age_at_start) + lap - int(now.lap_start) + 1, used=[str(c) for c in s.compound], sets=len(s), laps_on=lap - int(now.lap_start) + 1)


def conditions(key, d, lap):
    """Rain and wet tyres at the cut. Read only up to the cut."""
    from .api import query
    others = query("SELECT count(DISTINCT driver_number) n FROM stints WHERE session_key = ? AND lap_start <= ? AND lap_end >= ? AND compound IN ('INTERMEDIATE', 'WET')", key, lap, lap).n[0]
    w = query("SELECT rainfall FROM weather WHERE session_key = ? AND date <= ? ORDER BY date DESC LIMIT 1", key, (d["start"] + np.timedelta64(int(d["cut"][lap - 1] * 1000), "ms")).to_pydatetime())
    return int(others), bool(len(w) and w.rainfall[0] > 0)


def forecast(d, lap, row, car, tyre, slow, season, rd):
    """What the team will probably do. Learned from 2023 and 2024, without tyre compounds."""
    left = row["laps_to_go"]
    part = horizon.at_distance(d, lap, row["distance"])
    p = models()[0].predict(part)[-1, car]
    open_ = max(left - 1, 0)
    out = dict(kind="predicted", laps_that_allow_a_stop=open_, within=[dict(laps=h, counted=min(h, open_), chance=round(float(v), 4)) for h, v in zip(horizon.HORIZONS, p)], seen_in_training=season <= 2024, next_compound=None, life=None, refused=[])
    if open_ == 0:
        out["refused"].append("One racing lap is left. It ends at the flag, so the chance of a stop is zero by rule and not by the model.")
        return out
    if tyre is None:
        out["refused"].append("There are no tyre records for this race, so the next compound and the life of the set cannot be said.")
        return out
    if tyre["compound"] not in DRY:
        out["refused"].append("The car is on wet-weather tyres. There are too few such stops to say what comes next.")
        return out
    must = len(set(tyre["used"]) & set(DRY)) < 2 and set(tyre["used"]) <= set(DRY)
    try:
        chance, n = horizon.next_compound(past_stops(), season, rd, tyre["compound"], left / row["distance"], must, slow, scores()["compound"]["chosen"])
        out["next_compound"] = dict(chances={k: round(v, 3) for k, v in chance.items()}, stops_learned_from=n, note="If the team stops around now for dry tyres.")
    except InputError as e:
        out["refused"].append(str(e))
    on = tyre["laps_on"]  # laps in this race, as in the study
    life = tyres.remaining(life_model(season, rd), on, row["distance"], left)
    if life["to_the_flag"] == life["to_the_flag"]:
        out["life"] = dict(life, laps_done=on, kind="predicted")
    else:  # no earlier race has shown how long sets last
        out["refused"].append("Too few earlier races have tyre records, so the life of the set cannot be said.")
    return out


def pit_lane(d, lap, car, season, slow):
    """Where the car would come out after a stop at the end of the next lap, from the gaps of now."""
    s = strategy.knowledge()["stops"]
    if not (s.season < season).any():
        return dict(refused="2023 has no earlier season to learn the cost of a stop from.")
    table, overall, caution = strategy.pit_table(s, season)
    loss = caution if slow else float(table.get(d["circuit"], overall))
    past = s[(s.season < season) & (s.caution == slow)]
    miss = (past.loss - (caution if slow else past.circuit.map(table).fillna(overall))).to_numpy()
    X, alive = d["X"][lap - 1], d["alive"][lap - 1].copy()
    alive[car] = False
    gaps = X[alive, I["gap"]]
    place = lambda extra: undercut.rejoin(gaps, X[car, I["gap"]], loss + extra, 1e9)[0]
    low, high = np.percentile(miss, [10, 90])
    return dict(kind="estimated", loss_s=round(loss, 1), low_s=round(float(loss + low), 1), high_s=round(float(loss + high), 1), under_caution=slow, place_now=int(d["order"][lap - 1, car]), place_after=place(0), best=place(low), worst=place(high))


def neighbours(d, lap, car, left, slow):
    """Gain of stopping first against the car just ahead and just behind."""
    if slow:
        return dict(refused="Gains were measured on green laps only. Under caution the field closes up and they do not apply.", pairs=[])
    if left < 4:
        return dict(refused="Too few laps are left for both cars to stop.", pairs=[])
    X, alive, order, out = d["X"][lap - 1], d["alive"][lap - 1], d["order"][lap - 1], []
    line = sorted(np.flatnonzero(alive), key=lambda i: order[i])
    here = line.index(car)
    for side, j in (("ahead", here - 1), ("behind", here + 1)):
        if not 0 <= j < len(line):
            continue
        o = line[j]
        gap = float(abs(X[o, I["gap"]] - X[car, I["gap"]]))
        if gap > undercut.NEAR:
            continue
        # The car behind is the one with something to win by stopping first.
        first, other = (car, o) if side == "ahead" else (o, car)
        age = lambda i: int(X[i, I["since_stop"]])
        e = {str(w): undercut.estimate(models()[1], -gap, w, age(first), age(other)) for w in (1, 3)}
        out.append(dict(rival=d["codes"][o], side=side, gap_s=round(gap, 1), first=d["codes"][first], teammates=d["teams"][o] == d["teams"][car], answer_after={k: {a: round(b, 3) for a, b in v.items()} for k, v in e.items()}))
    return dict(kind="estimated", refused=None if out else f"No car within {undercut.NEAR:.0f} seconds.", pairs=out)


def places(d, lap, car, total, plans, pace):
    """Finishing places of each plan in the race simulator, all with the same luck."""
    from .routes_sim import parameters
    from .sim.race import simulate
    for p in plans:
        finish = simulate(parameters(), d["X"][lap - 1], d["alive"][lap - 1], d["circuit"], pace, DRAWS, seed=lap, policy={car: {s["lap"] for s in p["stops"]}}, total=total, lap=lap)[:, car]
        p["place"], p["place_low"], p["place_high"] = round(float(finish.mean()), 2), int(np.percentile(finish, 10)), int(np.percentile(finish, 90))
        p["finish"] = (np.bincount(finish, minlength=len(d["codes"]) + 1)[1:] / DRAWS).round(3).tolist()


def advice(d, lap, row, car, tyre, slow, season, rd, wet_cars, rain):
    """What the car should do, or the reason why nothing is said."""
    no = lambda why: dict(kind="simulated", refused=why)
    total, left = row["distance"], row["laps_to_go"]
    if tyre is None:
        return no("There are no tyre records for this race. Without the compound and the age of the set, any advice would be a guess.")
    if tyre["compound"] in WET:
        n = scores()["rules"]["wet"]["races"]
        return no(f"The car is on wet-weather tyres. The archive holds {n} races with such tyres, too few to say when to change to slicks.")
    if tyre["compound"] not in DRY:
        return no("The compound on the car is not known.")
    if wet_cars:
        return no(f"{wet_cars} cars are on wet-weather tyres. The track is changing, and the model of tyre wear knows dry laps only.")
    try:
        q = strategy.parameters(season, d["circuit"], rd)
    except InputError as e:
        return no(str(e))
    done = d["X"][:lap, car, I["last_lap"]]
    pace = d["pace_so_far"](lap)
    if not np.isfinite(pace) or not len(done):
        return no("Too early: there is no normal lap time yet.")
    costs, rules = planner.known_costs(q, pace), planner.rules_for(season, d["circuit"], tyre["used"])
    given = dict(lap=lap, total=total, costs=costs, rules=rules, tyre=tyre["compound"], age=tyre["age"], used=tyre["used"], sets=tyre["sets"])
    red = row["state"] in STOPPED
    change = planner.free_change(**given) if red and left > 0 else None
    if change and change["compound"]:  # everything after the restart starts from the free set
        given |= dict(tyre=change["compound"], age=0, used=[*tyre["used"], change["compound"]], sets=tyre["sets"] + 1)
    n = q["races"]
    out = dict(refused=None, **planner.advise(**given, slow=slow, spread=np.maximum(np.minimum(q["se"], [.02, .5, .5, .05, .05, .05]) * np.sqrt(n / (n + planner.WORTH)), [.002, .1, .1, .01, .01, .01])), red_flag=change)
    out["plans"] = out["plans"][:4]
    places(d, lap, car, total, out["plans"], pace)  # the pace so far, never the median of the whole race
    out["rules"] = dict(compounds=rules.kinds, sets=rules.sets, longest_life=rules.max_laps, special=(season, d["circuit"]) in planner.EVENTS)
    out["inputs"] = dict(kind="estimated", pace_s=round(pace, 2), pit_loss_s=round(costs.stop, 1), pit_loss_caution_s=round(costs.stop_slow, 1), caution_per_lap=round(costs.slow_starts, 4), wear_source=q["source"], races_learned_from=q["races"],
                         wear_s_per_lap={c: round(float(w), 3) for c, w in zip(DRY, costs.wear())}, offset_s={c: round(float(w), 2) for c, w in zip(DRY, costs.offset())}, fuel_and_track_s_per_lap=round(costs.beta[0] * pace / 100, 3))
    out["warnings"] = ["Rain was measured at this moment. The advice assumes that the track stays dry."] if rain else []
    return out


def evidence():
    """Scores behind the page, in plain sentences. Bad news included."""
    r = scores()
    q, a, o, c, g = (r["forecast"]["2026"]["quality"], r["advice"], r["optimiser"]["extra_seconds_against_dp_reacting"], r["compound"]["2026"], r["pairs"])
    ch = r["compound"]["chosen"]
    span = lambda v, d=1: f"{v['mean']:+.{d}f} (95% range {v['low']:+.{d}f} to {v['high']:+.{d}f})"
    team, half = a["seconds_against_the_team"]["advice_reacting"], a["advice_against_half_distance"]
    return dict(forecast=[f"Stop within 5 laps, 2026: log loss {q['5']['log_loss']:.3f} against {q['5']['table']:.3f} for a table of tyre age. Precision-recall area {q['5']['pr_auc']:.2f} where guessing gives {q['5']['base_rate']:.2f}.",
                          f"Stop on the next lap, 2026: precision-recall area {q['1']['pr_auc']:.2f} where guessing gives {q['1']['base_rate']:.2f}. The exact lap is mostly unpredictable.",
                          f"Next compound, 2026: right in {c['hit_rate'][ch]:.0%} of {c['stops']} stops, against {c['hit_rate']['other_common']:.0%} for the most common other compound."],
                advice=[f"Costed afterwards on the dry races of 2026, the advice was {span(a['by_season']['2026'])} s against what the teams did. Below zero is quicker. The range just reaches zero. With 2025, which helped to set the wear rates, it was {span(team)} s. Teams also stop for damage and to defend a place, which the costing does not see.",
                        f"Against one stop at half distance it was {span(half)} s. That range includes zero, so the advice is not proven better than this simple habit.",
                        f"The exact planner beats the version 6 search by only {o['v6_search']['mean']:.1f} s in the same simulated races."],
                neighbours=[f"In {g['measured']['all']['pairs']} archived pairs the car that stopped first gained {g['measured']['all']['median_s']:.1f} s in the median, {g['measured']['from behind']['median_s']:.1f} s when it started from behind.",
                            f"A single pair misses the estimate by {g['gain']['2026']['error_s'][g['gain']['chosen']]:.1f} s on average."])


LIMITS = ["The advice compares one car's race time. It does not plan for traffic or for the answers of rivals.",
          "Finishing places come from the race simulator, which knows one kind of tyre and rivals who stop at random. They flatter every plan.",
          "Wear is a straight line in tyre age. Which sets a team still has is not in the data.",
          "A stop at the end of this very lap appears one lap later.",
          "2025 and 2026 were used while building this. The next clean test is 2027."]


@router.get("/report")
def report():
    return scores()


@lru_cache(maxsize=256)
def build(season, rd, lap, code):
    from .api import event, lap_state, query, race_frames
    d = dict(race_frames(season, rd))
    row = lap_state(d, lap)
    if code not in d["codes"] or not d["alive"][lap - 1, d["codes"].index(code)]:
        raise HTTPException(404, "That car was not running on that lap")
    car, key = d["codes"].index(code), int(event(season, rd).session_key)
    d["pace_so_far"] = lambda k: float(query("SELECT median(lap_duration) p FROM laps WHERE session_key = ? AND driver_number = ? AND lap_number BETWEEN 2 AND ? AND NOT coalesce(is_pit_out_lap, false)", key, d["numbers"][car], k).p[0])
    slow = row["state"] in SLOW
    tyre = tyre_state(key, d["numbers"][car], lap)
    wet_cars, rain = conditions(key, d, lap)
    left = row["laps_to_go"]
    return dict(season=season, round=rd, code=code, lap=lap, total=row["distance"], laps_to_go=left, state=row["state"], position=int(d["order"][lap - 1, car]), tyre=tyre and dict(compound=tyre["compound"], age=tyre["age"], used=sorted(set(tyre["used"])), sets=tyre["sets"], kind="measured"),
                forecast=forecast(d, lap, row, car, tyre, slow, season, rd), advice=advice(d, lap, row, car, tyre, slow, season, rd, wet_cars, rain),
                pit=pit_lane(d, lap, car, season, slow) if left > 1 else dict(refused="No stop is possible any more."), neighbours=neighbours(d, lap, car, left, slow), evidence=evidence(), limits=LIMITS)


@router.get("/{season}/{rd}")
def plan(season: Annotated[int, Path(ge=2023, le=2026)], rd: Annotated[int, Path(ge=1, le=40)], lap: int = Query(ge=1), code: str = Query(pattern="^[A-Z]{3}$")):
    """`forecast` is what the team will probably do. `advice` is what it should do. Nothing after the chosen lap is read."""
    return build(season, rd, lap, code)
