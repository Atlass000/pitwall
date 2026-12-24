"""Independent recomputation of the published V6 numbers. It reads files and prints; it writes nothing.

python scripts/audit_v6.py                 every section except the slow ones, about 3 minutes
python scripts/audit_v6.py --slow          adds the pit model refit, simulator and agent, about 5 more minutes
python scripts/audit_v6.py winner cfd      only the named sections

Set PITWALL_LOCAL to the folder that holds `store/` and `f1db/`. Sections whose data is missing say so and are skipped.
Scoring, bootstrap, baselines and pressure integration are written here again and do not call the project's own versions.
Feature building, saved models and the simulator come from the project, because they are what is being tested.
"""
import json
import pickle
import sys
import warnings
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
from pitwall.config import MODELS, REPORTS, STORE  # noqa: E402
from pitwall.history import ZIP  # noqa: E402

BLOCKS = {"development 2004-2013": (2004, 2013), "test 2014-2022": (2014, 2022), "seen 2023-2026": (2023, 2026)}
OUT = ("DNS", "DNQ", "DNPQ", "DNP", "EX", "WD")


def raw(name):
    with zipfile.ZipFile(ZIP) as z, z.open(f"f1db-{name}.csv") as f:
        return pd.read_csv(f, low_memory=False)


def interval(diff, draws=20000, seed=2026):
    """Mean and percentile interval. One value per race, races drawn with replacement."""
    x = np.asarray(diff, float)
    rng = np.random.default_rng(seed)
    low, high = np.percentile([x[rng.integers(0, len(x), len(x))].mean() for _ in range(draws)], [2.5, 97.5])
    return f"{x.mean():+.4f} ({low:+.4f} to {high:+.4f}), better in {(x < 0).sum()} of {len(x)}"


def title(text):
    print(f"\n== {text}")


# ------------------------------------------------------------ before the race
def conditional_logit(races, columns, l2=1e-3):
    X = [r[columns].to_numpy(float) for r in races]
    scale = np.concatenate(X).std(0)
    X = [x / scale for x in X]

    def loss(w):
        value, grad = l2 * w @ w, 2 * l2 * w
        for x in X:
            p = np.exp(x @ w - (x @ w).max())
            p /= p.sum()
            value -= np.log(p[0])  # the winner is the first row
            grad = grad - (x[0] - p @ x)
        return value, grad
    return minimize(loss, np.zeros(len(columns)), jac=True).x / scale


def winner():
    title("Winner before the race: saved forecasts against raw F1DB results")
    from pitwall.history import prerace
    saved = pd.read_parquet(REPORTS / "prerace_v6.parquet")
    results = raw("races-race-results")
    won = results[results.positionNumber == 1][["raceId", "year", "driverId"]].set_axis(["race_id", "year", "driver_id"], axis=1)
    m = won[won.year >= 2004].merge(saved, on=["race_id", "driver_id"], how="left")
    print("races", len(m), "winners without a forecast", int(m.win.isna().sum()))
    m["blend"], m["grid_loss"] = -np.log(m.win.clip(1e-4)), -np.log(m.grid_only.clip(1e-4))
    d = prerace(1994).assign(driver_id=lambda t: t.driver_id.astype(str))
    d["lg"] = np.log(d.grid)
    extra = []
    for y in range(2004, 2027):
        past = [g for _, g in d[(d.year < y) & (d.year >= y - 8)].groupby("race_id")]
        older = [g for _, g in d[d.year < y].groupby("race_id")]
        starts, wins, all_starts, all_wins = (np.zeros(40) for _ in range(4))
        for races, n, w in ((past, starts, wins), (older, all_starts, all_wins)):
            for g in races:
                np.add.at(n, g.grid.astype(int).to_numpy(), 1)
                w[int(g.grid.iloc[0])] += 1
        tables = {"grid table, mild smoothing": (wins + .5) / (starts + 10), "grid table, all seasons since 1994": (all_wins + .02) / (all_starts + 1)}
        fits = {"logit on log grid": ["lg"], "logit on grid, qualifying gap, points share, team form": ["lg", "q_gap", "points_share", "team_form"]}
        weights = {k: conditional_logit(past, c) for k, c in fits.items()}
        for race, g in d[d.year == y].groupby("race_id"):
            row = dict(race_id=race, start=g.grid.iloc[0])
            slot = g.grid.astype(int).to_numpy()
            for k, t in tables.items():
                row[k] = -np.log(t[slot[0]] / t[slot].sum())
            for k, c in fits.items():
                s = g[c].to_numpy(float) @ weights[k]
                row[k] = -(s[0] - s.max() - np.log(np.exp(s - s.max()).sum()))
            extra.append(row)
    m = m.merge(pd.DataFrame(extra), on="race_id")
    for name, (a, b) in BLOCKS.items():
        s = m[m.year.between(a, b)]
        print(f"{name}: {len(s)} races, blend {s.blend.mean():.4f}, published grid baseline {s.grid_loss.mean():.4f}, difference {interval(s.blend - s.grid_loss)}")
        for k in (*tables, *fits):
            print(f"   post hoc baseline, {k}: {s[k].mean():.4f}, blend minus it {interval(s.blend - s[k])}")
        gain = s.blend - s.grid_loss
        far = s.start >= 6
        print(f"   winners from grid 6 or lower: {far.sum()} races give {gain[far].sum() / gain.sum():.0%} of the total gain. Winners from the front row: {interval(gain[s.start <= 2])}")


def retirement():
    title("Retirement before the race")
    from pitwall.history import retirement_kind
    saved = pd.read_parquet(REPORTS / "prerace_v6.parquet")
    r = raw("races-race-results")
    r = r[~r.positionText.isin(OUT)].drop_duplicates(["raceId", "driverId"])
    r["out"] = r.reasonRetired.map(retirement_kind).isin(["accident", "mechanical"]).astype(float)
    share = r[r.year >= 1994].groupby("raceId").out.mean()
    field = share.shift().rolling(20, min_periods=1).mean()  # the 20 races before, never this one
    m = saved.merge(r[["raceId", "driverId", "year", "out"]], left_on=["race_id", "driver_id"], right_on=["raceId", "driverId"])
    m["base"] = m.race_id.map(field).clip(.005, .95)
    for c in ("retire", "base"):
        m["loss_" + c] = -np.where(m.out == 1, np.log(m[c]), np.log(1 - m[c]))
    per = m.groupby(["year", "race_id"])[["loss_retire", "loss_base"]].mean().reset_index()
    for name, (a, b) in BLOCKS.items():
        s = per[per.year.between(a, b)]
        print(f"{name}: logistic {s.loss_retire.mean():.4f}, field rate {s.loss_base.mean():.4f}, {interval(s.loss_retire - s.loss_base)}")


def title_forecast():
    title("Title after every round, Brier score. Leader and Gap rebuilt from raw points")
    from pitwall import forecast
    results, sprint, races, table = raw("races-race-results"), raw("races-sprint-race-results"), raw("races"), raw("seasons-driver-standings")

    def gap_rule(points, available):
        z = 25 * (points - points.max()) / max(available, 1)
        return np.exp(z) / np.exp(z).sum()

    def available(y, after, calendar):
        left = calendar[calendar["round"] > after]
        win = 10 if y < 2010 else 25
        return win * len(left) + (win if y == 2014 and len(left) else 0) + (len(left) if 2019 <= y <= 2024 else 0) + int(left.sprintRaceDate.notna().sum()) * (3 if y == 2021 else 8)

    rows = []
    for y in range(2004, 2027):
        calendar = races[races.year == y].sort_values("round")
        champion = table[(table.year == y) & (table.positionNumber == 1)].driverId.iloc[0]
        for after in range(1, calendar["round"].max()):
            ids = calendar[calendar["round"] <= after].id
            p = pd.concat([t[t.raceId.isin(ids)][["driverId", "points"]] for t in (results, sprint)]).fillna({"points": 0}).groupby("driverId").points.sum()
            true = (p.index == champion) * 1.
            lead = (p == p.max()) / (p == p.max()).sum()
            gap = gap_rule(p, available(y, after, calendar))
            miss = 0 if true.any() else 1
            rows.append(dict(y=y, after=after, leader=((lead - true) ** 2).sum() + miss, gap=((gap - true) ** 2).sum() + miss, top=gap.max(), left=len(calendar) - after))
    t = pd.DataFrame(rows).groupby("y")[["leader", "gap"]].mean()
    sim = forecast.title_scores(range(2014, 2023), **forecast.SETTINGS)
    sim = sim[sim.model == "Simulation"].groupby("year").brier.mean()
    for name, (a, b) in BLOCKS.items():
        print(f"{name}: leader {t.loc[a:b].leader.mean():.4f}, gap {t.loc[a:b].gap.mean():.4f}")
    s = t.loc[2014:2022]
    print(f"test: simulation {sim.mean():.4f}. Simulation minus gap {interval(sim - s.gap)}. Gap minus leader {interval(s.gap - s.leader)}")
    print("Look-ahead: races left come from the calendar as it was finally run. 2020 had 8 confirmed races at round 1 (F1 and FIA announcements) and 17 in the end.")
    c = races[races.year == 2020]
    p = results[results.raceId.isin(c[c["round"] == 1].id)].groupby("driverId").points.sum()
    for n in (17, 8):
        print(f"   2020 after round 1 with {n} races: points-gap rule gives the leader {gap_rule(p, available(2020, 1, c[c['round'] <= n])).max():.3f}")
    if (STORE / "tables" / "sessions.parquet").exists():
        x = pd.read_parquet(STORE / "tables" / "sessions.parquet")
        x = x[x.is_cancelled.fillna(False).astype(bool) & (x.session_name == "Race")]
        print("   races listed as cancelled in OpenF1, absent from the calendar the code reads:", [f"{r.location} {str(r.date_start)[:10]}" for r in x.itertuples()])


def leakage():
    title("Leakage: scramble every later value and this race's own outcome, then rebuild the features")
    from pitwall import history
    keep, real = history.prerace(1996), history.table
    races = raw("races")
    outcome = ["position_display_order", "position_number", "position_text", "laps", "time", "points", "reason_retired", "kind", "classified", "positions_gained", "pit_stops", "fastest_lap"]
    for y, n in ((2005, 9), (2014, 3), (2017, 14), (2021, 12), (2022, 5), (2025, 20)):
        race = races[(races.year == y) & (races["round"] == n)].id.iloc[0]

        def bad(name, race=race):
            t = real(name)
            if "race_id" in t:
                later = t.race_id > race
                for c in t.columns.difference(["race_id", "year", "round"]):
                    t.loc[later, c] = t.loc[later, c].sample(frac=1, random_state=3).to_numpy()
                if name == "results":
                    here = t.index[(t.race_id == race) & t.started]
                    t.loc[here, outcome] = t.loc[np.random.default_rng(y).permutation(here), outcome].to_numpy()
            return t
        history.table = bad
        try:
            again = history.prerace(1996)
        finally:
            history.table = real
        a, b = (f[f.race_id <= race].set_index(["race_id", "driver_id"])[history.FEATURES].sort_index().astype(float) for f in (keep, again))
        print(f"pre-race features up to {y} round {n} unchanged: {a.shape == b.shape and np.allclose(a, b)}")


# ------------------------------------------------------------ during the race
_data = []


def snapshots():
    if not _data:
        from pitwall.features import dataset
        _data.extend(dataset())
    return _data


def race_model():
    title("Race model: saved models, own scoring, winner read from the classification")
    from pitwall.etl import load
    box = pickle.loads((MODELS / "race_frozen.pkl").read_bytes())
    results = load("results")
    for season in (2025, 2026):
        loss = {m: [] for m in ("GRU", "RankGap", "CLogit", "GBM")}
        for d in (d for d in snapshots() if d["season"] == season):
            r = results[(results.season == season) & (results["round"] == d["round"]) & (results.position == 1)]
            car = d["numbers"].index(int(r.driver_number.iloc[0]))
            for m in loss:
                q = np.where(d["alive"], np.clip(box["models"][m].predict(d)["win"], 1e-9, 1) ** (1 / box["temperature"][m]), 0)
                loss[m].append(-np.log(np.maximum(q[:, car] / q.sum(1), 1e-4)).mean())
        v = {m: np.array(x) for m, x in loss.items()}
        print(season, {m: round(float(x.mean()), 4) for m, x in v.items()}, "| GRU minus RankGap", interval(v["GRU"] - v["RankGap"]), "| GRU minus CLogit", interval(v["GRU"] - v["CLogit"]))


def race_leakage():
    title("Race snapshots on real laps: change everything not finished by the cut")
    from pitwall import features
    from pitwall.etl import load
    laps, results = load("laps"), load("results")
    rng = np.random.default_rng(0)
    skip = ["Did not start", "Withdrew"]
    for keep_flag in (False, True):
        changed, pace_only, picks = 0, True, rng.choice(len(snapshots()), 20, replace=False)
        for i in picks:
            d = snapshots()[i]
            L = laps[laps.session_key == d["session_key"]].sort_values(["driver_number", "lap_number"]).copy()
            k = int(rng.integers(3, len(d["X"]) - 3))
            cut = L[L.driver_number.isin(d["numbers"])].date_start.min() + pd.to_timedelta(float(d["cut"][k]), unit="s")
            car = L.groupby("driver_number")
            end = car.date_start.shift(-1).where(car.lap_number.shift(-1) == L.lap_number + 1).fillna(L.date_start + pd.to_timedelta(L.lap_duration, unit="s"))
            later, begun = (end > cut) | (L.date_start > cut), L.date_start <= cut
            L.loc[later, "lap_duration"] = rng.uniform(60, 2000, later.sum())
            flags = later & ~begun if keep_flag else later
            L.loc[flags, "is_pit_out_lap"] = rng.random(flags.sum()) < .5
            L.loc[~begun, "date_start"] += pd.to_timedelta(1, unit="h")
            R, now = results.copy(), d["season"] * 100 + d["round"]
            order = R.season * 100 + R["round"]
            m = (order > now) | ((order == now) & ~R.status.isin(skip))
            for c in ("position", "points", "laps"):
                R.loc[m, c] = R.loc[m, c].sample(frac=1, random_state=1).to_numpy()
            form = features.form_table(R)
            g = features.frames(R[(order == now) & ~R.status.isin(skip)], L, d["circuit"], form[form.order == now], upto=float(d["cut"][k]) + 1e-6)
            off = ~np.isclose(d["X"][:k + 1], g["X"][:k + 1], atol=1e-3)
            changed += bool(off.any())
            pace_only &= {features.FEATURES[j] for j in np.flatnonzero(off.any((0, 1)))} <= {"pace3", "pace10"}
        print(f"pit-out flag of the lap in progress {'kept' if keep_flag else 'scrambled too'}: {changed} of {len(picks)} races change" + (", only in pace3 and pace10" if changed and pace_only else ""))


def pits():
    title("Next-lap pit model, refitted (slow)")
    from pitwall.pits import PitModel, PitTable
    from pitwall.predict import FOLDS
    dev = [d for d in snapshots() if d["season"] <= 2024]

    def loss(p, d):
        m = np.isfinite(d["pit_next"]) & d["alive"]
        q = np.clip(p[m], 1e-4, .999)
        return -np.where(d["pit_next"][m] == 1, np.log(q), np.log1p(-q)).mean()
    for name, parts in {"2024 folds": [(dev[:a], dev[a:b]) for a, b in FOLDS], **{str(y): [(dev, [d for d in snapshots() if d["season"] == y])] for y in (2025, 2026)}}.items():
        a, b = [], []
        for past, held in parts:
            table, model = PitTable().fit(past), PitModel().fit(past)
            a += [loss(table.predict(d), d) for d in held]
            b += [loss(model.predict(d), d) for d in held]
        print(f"{name}: table {np.mean(a):.4f}, model {np.mean(b):.4f}, {interval(np.array(b) - a)}")


def simulator():
    title("Simulator and agent, own random seeds (slow)")
    from pitwall.features import NOMINAL
    from pitwall.predict import FACTORY
    from pitwall.sim import agent, race, study
    dev = [d for d in snapshots() if d["season"] <= 2024]
    base = FACTORY["RankGap"]().fit(dev)
    for y in (2025, 2026):
        p, a, b = race.fit(dev, pit_loss=study.losses(y)), [], []
        for d in (d for d in snapshots() if d["season"] == y):
            rows, w, one = np.arange(1, len(d["X"]), 8), d["win"], []
            for k in rows:
                f = race.simulate(p, d["X"][k], d["alive"][k], d["circuit"], draws=300, seed=9000 + int(k))
                one.append(-np.log(max(((f[:, w] == 1).sum() + .3 * d["alive"][k][w]) / (300 + .3 * d["alive"][k].sum()), 1e-4)))
            a.append(np.mean(one))
            b.append(-np.log(np.maximum(base.predict(dict(d, X=d["X"][rows], alive=d["alive"][rows]))["win"][:, w], 1e-4)).mean())
        print(f"{y}, every eighth lap: simulator {np.mean(a):.3f}, baseline {np.mean(b):.3f}, {interval(np.array(a) - b)}")
    p, trained = (pickle.loads((MODELS / f"{n}.pkl").read_bytes()) for n in ("simulator", "pit_agent"))
    print("circuits of the 14 test races that were also in the agent's training races:", len({d["circuit"] for d in dev[32:]} & {d["circuit"] for d in dev[:32]}))
    place = []
    for n, s in enumerate(agent.starts(dev[32:], 42, 2)):
        plans = (None, {s["car"]: {NOMINAL[s["circuit"]] // 2}}, {s["car"]: trained.act})
        place.append([race.simulate(p, s["X"], s["alive"], s["circuit"], 90., 400, seed=770000 + n, policy=q)[:, s["car"]].mean() for q in plans])
    place = np.array(place)
    print("average place, habits, mid-race stop, agent:", place.mean(0).round(2))
    diff = place[:, 2] - place[:, 1]
    print("agent minus mid-race stop, by race:", interval([diff[i::14].mean() for i in range(14)]))


# ------------------------------------------------------------ engineering and statistics
def cfd():
    title("CFD: convergence rule, NASA ranges and forces from the stored pressures")
    folder = ROOT / "engineering" / "cfd"
    r = json.loads((folder / "results.json").read_text())
    ok = [c["residual_drop_orders"] >= 4 and max(c["drift"].values()) <= 1e-3 and c["iterations"] > 200 for c in r["cases"]]
    print(f"{sum(ok)} of {len(ok)} runs meet the rule. Weakest residual drop {min(c['residual_drop_orders'] for c in r['cases']):.2f} orders. Solver hours {sum(c['wall_time_s'] for c in r['cases']) / 3600:.2f}")
    for c in (c for c in r["cases"] if c["kind"] == "validation" and c["level"] == 3):
        n = r["nasa"][str(c["alpha"])]
        print(f"   {c['alpha']} deg finest grid: lift {c['cl']:.4f} in {n['cl']}, drag {c['cd']:.5f}, {c['cd'] / n['cd'][1] - 1:+.1%} from the top of the range")
    wing, worst = {}, 0
    for c in (c for c in r["cases"] if c["kind"] == "ground"):
        z = np.load(folder / f"{c['id']}.npz")
        p = np.column_stack([z["x"], z["y"]]).astype(float)
        left, path = set(range(1, len(p))), [0]
        while left:
            rest = np.fromiter(left, int)
            path.append(int(rest[np.argmin(((p[rest] - p[path[-1]]) ** 2).sum(1))]))
            left.remove(path[-1])
        q, cp = p[[*path, 0]], z["cp"].astype(float)[[*path, 0]]
        step, mid = np.diff(q, axis=0), (cp[1:] + cp[:-1]) / 2
        turn = np.sign(np.sum(q[:-1, 0] * q[1:, 1] - q[1:, 0] * q[:-1, 1]))
        lift = turn * np.sum(mid * step[:, 0])
        worst = max(worst, abs(lift / c["cl"] - 1))
        wing[c["height"], c["scale"]] = c["cl"]
    heights = sorted(h for h, s in wing if s == 1 and h)
    print(f"   lift integrated from pressure differs from the solver by at most {worst:.2%}")
    print("   fine against coarse mesh:", {h: f"{wing[h, 1.0] / wing[h, 1.4] - 1:+.1%}" for h in heights})
    print("   peak height, fine and coarse mesh:", [min(heights, key=lambda h: wing[h, s]) for s in (1.0, 1.4)], f"gain over free air {wing[.2, 1.0] / wing[None, 1.0] - 1:.0%}")


def lap():
    title("Lap simulation: energy balance and limits")
    from pitwall.engineering import lap as solve
    for era, session in (("2025", "qualifying"), ("2026", "qualifying"), ("2026", "race")):
        o = solve(dict(era=era, session=session, points=600))
        e, soc = o["energy_mj"], np.array(o["soc_mj"])
        burnt = (e["engine_shaft"] + e["deployed_shaft"]) * .97
        spent = e["drag"] + e["rolling"] + e["braking_total"] + (e["recharge_part_load"] + e["recharge_superclip"]) * .97 / (.97 if era == "2026" else .95)
        cap = np.array([min(350, max(0, 1800 - 5 * v if v < 340 else 6900 - 20 * v)) if era == "2026" else 120 / .95 for v in o["speed_kmh"]])
        print(f"{era} {session}: {o['lap_time_s']} s, wheel work {burnt:.2f} MJ against {spent:.2f} MJ, charge range {np.ptp(soc):.2f} of 4 MJ, recharge {e['recharge_dc']:.2f} of {e['recharge_limit']}, "
              f"power above the limit by {max(0, (np.array(o['deploy_kw']) - cap).max()):.1f} kW, label in the reply: {o.get('kind')}")


def statistics():
    title("Statistics: tyre life, causes of retirement, grid against finish")
    r = raw("races-race-results")
    eras = [(1980, 1988), (1989, 2005), (2006, 2013), (2014, 2021), (2022, 2025), (2026, 2026)]
    s = r[~r.positionText.isin([*OUT[:5], "DSQ"])]
    text = s.reasonRetired.fillna("").str.lower()
    accident = text.str.contains("collision|accident|spun|spin|crash|damage")
    other = text.str.contains("withdr|injur|unwell|ill|fuel$|safety concern|physical|unfit|disq")
    for a, b in eras:
        m = s.year.between(a, b)
        f = r[r.year.between(a, b) & r.positionNumber.notna()].assign(g=lambda t: pd.to_numeric(t.gridPositionText.replace("PL", "99"), errors="coerce")).dropna(subset=["g"])
        rho = [spearmanr(g.g, g.positionNumber)[0] for _, g in f.groupby("raceId") if len(g) >= 6]
        print(f"{a}-{b}: mechanical {((text != '') & ~accident & ~other)[m].mean():.1%}, accident {accident[m].mean():.1%}, grid to finish {np.mean(rho):.3f}")
    if not (STORE / "tables" / "stints.parquet").exists():
        return
    from pitwall.stats.survival import stint_lives
    d = stint_lives()
    for c in ("SOFT", "MEDIUM", "HARD"):
        g, alive = d[d.compound == c], 1.
        for t in sorted(g.length[g.ended].unique()):
            alive *= 1 - ((g.length == t) & g.ended).sum() / (g.length >= t).sum()
            if alive <= .5:
                break
        print(f"{c}: half changed by lap {t:.0f}, median of completed stints {g.length[g.ended].median():.0f}")


SECTIONS = dict(winner=winner, retirement=retirement, title=title_forecast, leakage=leakage, race=race_model, race_leakage=race_leakage, cfd=cfd, lap=lap, statistics=statistics, pits=pits, simulator=simulator)
SLOW = ("pits", "simulator")

if __name__ == "__main__":
    warnings.simplefilter("ignore")
    names = [a for a in sys.argv[1:] if a in SECTIONS] or [n for n in SECTIONS if n not in SLOW or "--slow" in sys.argv]
    for n in names:
        try:
            SECTIONS[n]()
        except FileNotFoundError as e:
            print(f"skipped {n}: {e.filename or e} is missing")
