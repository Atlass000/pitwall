"""Nothing that happens after a cut may change a forecast made at the cut.

The tests change the raw tables, not the finished inputs: later laps, stops, results and the length of the race are deleted or replaced,
everything is built again, and the rows up to the cut are compared. See docs/DATA_LEAKAGE_AUDIT.md.
"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pitwall import predict, sequence
from pitwall.config import RULE, STORE, load_model
from pitwall.features import FEATURES, form_table, frames
from pitwall.pits import PitModel, PitTable
from pitwall.predict import FOLDS

ROOT = Path(__file__).resolve().parent.parent
real = pytest.mark.skipif(not (STORE / "published" / "forecasts.parquet").exists() or (STORE / "SYNTHETIC.txt").exists(), reason="needs the private race data")
CLOSE = 1e-6
# Monaco four times, a red flag on lap 1, a race shortened before the start, one shortened during it, and the shortest one.
RACES = ((2023, 6), (2024, 8), (2025, 8), (2026, 6), (2024, 4), (2025, 1), (2026, 16), (2023, 12))
CHANGES = ("delete later laps", "change later laps", "change later stops", "run a longer race", "change every result")


# ---------------------------------------------------------------- changing the future of a race
def known(laps, cut):
    """For every row: seconds of its start, had the lap begun by the cut, and was it over by then?

    A later lap of the same car that had begun settles both. The archive holds a few laps with a missing or impossible start time:
    in Japan 2024 the first lap "starts" 1,567 seconds after the second one, because the race was stopped and started again.
    """
    start = (laps.date_start - laps.date_start.min()).dt.total_seconds()
    reached = laps.lap_number.where(start <= cut).groupby(laps.driver_number).transform("max").fillna(0)
    began = (laps.lap_number <= reached) | (start <= cut)
    return start.to_numpy(), began.to_numpy(), ((laps.lap_number < reached) | (start + laps.lap_duration <= cut)).to_numpy()


def future(kind, laps, entries, cut, seed=0):
    """The raw tables as they would be if everything after `cut` (seconds) had gone differently. What is known at the cut stays."""
    rng = np.random.default_rng(seed)
    cars = sorted(entries.driver_number)
    laps, entries = laps[laps.driver_number.isin(cars)].copy(), entries.copy()
    start, began, done = known(laps, cut)
    if kind == "delete later laps":
        laps.loc[~done, "lap_duration"] = np.nan
        laps = laps[began]
    elif kind in ("change later laps", "change later stops"):
        flip = ~began & (rng.random(len(laps)) < .5)
        laps["is_pit_out_lap"] = laps.is_pit_out_lap.fillna(False).astype(bool) ^ flip
        if kind == "change later laps":
            # A lap under way at the cut must still be under way there, also one that a retired car never finished.
            laps.loc[~done, "lap_duration"] = (np.where(began, cut - start, 60) + rng.uniform(1, 400, len(laps)))[~done]
            laps.loc[~began, "date_start"] = laps.date_start[~began] + pd.to_timedelta(rng.uniform(5, 3000, (~began).sum()), unit="s")
    elif kind == "run a longer race":
        last = laps[laps.lap_number == laps.lap_number.max()]
        more = [last.assign(lap_number=last.lap_number + j, date_start=last.date_start + pd.Timedelta(seconds=90 * j), lap_duration=90.) for j in range(1, 30)]
        laps = pd.concat([laps, *more], ignore_index=True)
        entries["laps"] += 29
    if kind != "run a longer race":
        order = rng.permutation(len(entries))
        entries["position"], entries["points"] = entries.position.to_numpy()[order], rng.uniform(0, 26, len(entries))
        entries["classified"], entries["status"], entries["laps"] = rng.random(len(entries)) < .5, "Retired", rng.integers(1, 99, len(entries))
    return laps, entries


@pytest.fixture(scope="module")
def raw():
    from pitwall.etl import load
    return dict(results=load("results"), laps=dict(tuple(load("laps").groupby("session_key"))), races=load("races"))


def rebuilt(raw, archive, season, rd, kind, cut, rule="v6"):
    """Inputs of one race after its future was changed. The results of later races change too."""
    d, results = archive[season, rd], raw["results"].copy()
    entries = results[(results.season == season) & (results["round"] == rd) & ~results.status.isin(["Did not start", "Withdrew"])]
    laps, entries = future(kind, raw["laps"][d["session_key"]], entries, cut)
    results.loc[entries.index, entries.columns] = entries
    after = results.season * 100 + results["round"] > season * 100 + rd
    results.loc[after, "position"] = results.loc[after, "position"].to_numpy()[::-1]
    form = form_table(results)
    e = frames(entries, laps, d["circuit"], form[form.order == season * 100 + rd], total=d["total"], rule=rule)
    return dict(d, **{k: e[k] for k in ("X", "order", "alive", "cut", "pit_next")}, total=d["total"])


@pytest.fixture(scope="module")
def models():
    """Everything that turns inputs into numbers on a page: the frozen and the refitted V6 models, both pit models."""
    out = {f"{file} {m}": model for file in ("race_frozen", "race_refit") for m, model in load_model(f"{file}.pkl")["models"].items()}
    return out | {"streamed GRU": Streamed(out["race_frozen GRU"])}


class Streamed:
    def __init__(self, model):
        self.model = model

    def predict(self, d):
        return sequence.stream(self.model, d)


@pytest.fixture(scope="module")
def stopping(archive):
    dev = [d for d in archive.values() if d["season"] <= 2024]
    return {"pit table": PitTable().fit(dev), "pit model": PitModel().fit(dev)}


def cuts(d):
    return sorted({1, min(30, len(d["X"])), len(d["X"])})  # lap 1, lap 30 and the last forecast


@real
@pytest.mark.parametrize("kind", CHANGES)
@pytest.mark.parametrize(("season", "rd"), RACES)
def test_the_future_changes_no_input_and_no_forecast(archive, raw, models, stopping, season, rd, kind):
    d = archive[season, rd]
    whole = {m: model.predict(d) for m, model in models.items()}
    pits = {m: model.predict(d) for m, model in stopping.items()}
    changed = 0
    for lap in cuts(d):
        e = rebuilt(raw, archive, season, rd, kind, float(d["cut"][lap - 1]))
        assert len(e["X"]) >= lap
        for k in ("X", "order", "alive", "cut"):
            np.testing.assert_allclose(e[k][:lap], d[k][:lap], rtol=0, atol=CLOSE, err_msg=k)
        n = min(len(e["X"]), len(d["X"]))
        changed += len(e["X"]) != len(d["X"]) or not np.array_equal(e["X"][:n], d["X"][:n])
        if lap in (1, len(d["X"])) and kind not in ("delete later laps", "change later laps"):
            continue  # with equal inputs the forecasts are equal, so all models run on every cut only for the two strongest changes
        for m, model in models.items():
            p = model.predict(e)
            for h in p:
                np.testing.assert_allclose(p[h][:lap], whole[m][h][:lap], rtol=0, atol=4 / 400 if h == "position" else CLOSE, err_msg=f"{m} {h} lap {lap}")
        for m, model in stopping.items():
            np.testing.assert_allclose(model.predict(e)[:lap], pits[m][:lap], rtol=0, atol=CLOSE, err_msg=m)
    assert changed or kind == "change every result"  # the test really changed something that the models can see later


@real
@pytest.mark.parametrize(("season", "rd"), RACES)
def test_the_new_rule_for_running_cars_looks_back_only(raw, archive, season, rd):
    d = archive[season, rd]
    full = rebuilt(raw, archive, season, rd, "change every result", 1e9, rule="v7")
    for lap in cuts(d):
        e = rebuilt(raw, archive, season, rd, "change later laps", float(d["cut"][lap - 1]), rule="v7")
        for k in ("X", "alive", "order"):
            np.testing.assert_allclose(e[k][:lap], full[k][:lap], rtol=0, atol=CLOSE, err_msg=k)


@real
def test_the_known_exception_of_the_v6_inputs_and_its_repair(raw, archive):
    """V6 waits for the start of the next lap to call a lap finished. Where that start was stamped after the cut, the inputs hang on a later row.

    37 of 5,506 cuts are affected, all listed in docs/DATA_LEAKAGE_AUDIT.md. The frozen model keeps its inputs, the "v7" rule has no such case.
    """
    from pitwall.features import dataset
    new = {(d["season"], d["round"]): d for d in dataset(rule="v7")}
    form = form_table(raw["results"])
    for (season, rd), expected in {(2024, 15): [27, 60, 62], (2024, 4): [2], (2025, 4): [37]}.items():
        r = raw["results"]
        entries = r[(r.season == season) & (r["round"] == rd) & ~r.status.isin(["Did not start", "Withdrew"])]
        for rule, d, want in (("v6", archive[season, rd], expected), ("v7", new[season, rd], [])):
            found = differing(d, raw["laps"][d["session_key"]], entries, form[form.order == season * 100 + rd], rule, [k - 1 for k in (*expected, 1, 30)])
            assert sorted(k + 1 for k, *_ in found) == want, (season, rd, rule)


@real
def test_the_check_would_notice_a_leak(raw, archive, models):
    """The same comparison with an input that does look ahead: the laps the race will really have."""
    d = archive[2025, 8]
    e = rebuilt(raw, archive, 2025, 8, "run a longer race", float(d["cut"][29]))
    leak = lambda r: np.concatenate([r["X"][:30], np.full((30, r["X"].shape[1], 1), len(r["X"]) + 1)], -1)
    with pytest.raises(AssertionError):
        np.testing.assert_allclose(leak(e), leak(d), atol=CLOSE)
    shifted = dict(d, X=np.roll(d["X"], -1, 0))  # inputs that arrive one lap too early
    assert np.abs(models["race_frozen GRU"].predict(shifted)["win"][:30] - models["race_frozen GRU"].predict(d)["win"][:30]).max() > .01


# ---------------------------------------------------------------- what the pages show
@real
def test_published_forecasts_can_be_made_without_the_rest_of_the_race(archive, raw, stopping):
    """The stored rows of 2025 and 2026 against forecasts from races that end at the cut."""
    from pitwall.publish import live_rows
    stored = pd.read_parquet(STORE / "published" / "forecasts.parquet")
    for season, rd in [r for r in RACES if r[0] >= 2025]:
        rows = stored[(stored.season == season) & (stored["round"] == rd)]
        d = archive[season, rd]
        assert rows.lap.max() == len(d["X"])  # no row at the flag
        for lap in cuts(d):
            e = rebuilt(raw, archive, season, rd, "delete later laps", float(d["cut"][lap - 1]), rule=RULE)
            e = dict(e, **{k: e[k][:lap] for k in ("X", "order", "alive", "cut", "pit_next")})
            new = live_rows([e], stopping=stopping["pit model"])
            old = rows[rows.lap <= lap].reset_index(drop=True)
            assert old.code.tolist() == new.code.tolist() and old.alive.tolist() == new.alive.tolist() and old.order.tolist() == new.order.tolist()
            for c in ("win", "podium", "points", "baseline_win", "pit", "gap"):
                np.testing.assert_allclose(new[c], old[c], rtol=0, atol=2e-5, err_msg=c)


@real
@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_the_drivers_on_the_chart_are_chosen_without_later_laps(tmp_path):
    """Runs the page's own function on the published forecasts, with the later laps deleted and replaced."""
    stored, cases = pd.read_parquet(STORE / "published" / "forecasts.parquet"), []
    rng = np.random.default_rng(0)
    for season, rd in [r for r in RACES if r[0] >= 2024]:
        g = stored[(stored.season == season) & (stored["round"] == rd)]
        win = g.win.to_numpy().reshape(g.lap.nunique(), -1)
        for lap in (1, 30, len(win)):
            other = win.copy()
            other[lap:] = rng.dirichlet(np.ones(win.shape[1]), len(win) - lap) if lap < len(win) else other[lap:]
            cases.append(dict(lap=lap, win=win.tolist(), cut=win[:lap].tolist(), other=other.tolist()))
    (tmp_path / "cases.json").write_text(json.dumps(cases))
    code = ("import { readFileSync } from 'node:fs'; import { contenders } from '" + (ROOT / "web" / "src" / "laps.ts").as_uri() + "';"
            "const c = JSON.parse(readFileSync(process.argv[1], 'utf8')).map((x) => [contenders(x.win, x.lap), contenders(x.cut, x.lap), contenders(x.other, x.lap)]); console.log(JSON.stringify(c))")
    r = subprocess.run([shutil.which("node"), "--no-warnings", "--input-type=module", "-e", code, str(tmp_path / "cases.json")], capture_output=True, text=True, timeout=60)  # noqa: S603 - our own code
    if "Unknown file extension" in r.stderr or "ERR_UNKNOWN_FILE_EXTENSION" in r.stderr:
        pytest.skip("this Node.js cannot read TypeScript")
    assert r.returncode == 0, r.stderr
    for whole, cut, other in json.loads(r.stdout):
        assert whole == cut == other and len(whole) == 6


# ---------------------------------------------------------------- splits, scaling, identity, length
@real
def test_folds_are_in_time_order_and_share_no_race(archive):
    dev = [d for d in archive.values() if d["season"] <= 2024]
    for a, b in FOLDS:
        past, held = dev[:a], dev[a:b]
        assert max(d["date"] for d in past) < min(d["date"] for d in held)
        assert not {d["session_key"] for d in past} & {d["session_key"] for d in held}
    keys = [d["X"].tobytes() for d in archive.values()]
    assert len(set(keys)) == len(keys) == len({d["session_key"] for d in archive.values()})  # no race twice, under another name either


@real
def test_scaling_was_fitted_on_the_training_races_only(archive):
    for file, last in (("race_frozen", 2024), ("race_refit", 2025)):
        b = load_model(f"{file}.pkl")["models"]
        train = [d for d in archive.values() if d["season"] <= last]
        flat = np.concatenate([b["GRU"].scale(d["X"])[d["alive"]] for d in train])
        # Processors round the last digit differently, by 7e-8 on the owner's computer. One race too many changes some value by more than 1e-2, so 1e-6 still finds it.
        np.testing.assert_allclose(b["GRU"].mean, flat.mean(0), rtol=1e-6)
        np.testing.assert_allclose(b["GRU"].std, flat.std(0) + 1e-3, rtol=1e-6)
        later = next(d for d in archive.values() if d["season"] > last)
        more = np.concatenate([flat, b["GRU"].scale(later["X"])[later["alive"]]])
        assert max(np.abs(more.mean(0) / b["GRU"].mean - 1).max(), np.abs((more.std(0) + 1e-3) / b["GRU"].std - 1).max()) > 1e-3
        for m in ("RankGap", "CLogit"):
            basis = np.concatenate([b[m].basis(d["X"])[d["alive"]] for d in train])
            np.testing.assert_allclose(b[m].mean, basis.mean(0), rtol=1e-6)


def test_names_do_not_matter(toy):
    """Other names, numbers and teams give the same inputs, only in another row order. So no driver can be recognised by name."""
    results, laps = toy
    rng = np.random.default_rng(3)
    numbers = dict(zip(range(1, 13), rng.permutation(np.arange(20, 32)).tolist()))
    other, runs = results.copy(), laps.copy()
    for c in ("driver_id", "constructor_id"):
        names = sorted(other[c].unique())
        other[c] = other[c].map(dict(zip(names, rng.permutation([f"x{i}" for i in range(len(names))]))))
    other["driver_number"], runs["driver_number"] = other.driver_number.map(numbers), runs.driver_number.map(numbers)

    def build(r, k):
        form = form_table(r)
        return frames(r[r["round"] == 4], k, "yas_marina", form[form.order == 202404])
    a, b = build(results, laps), build(other, runs)
    back = [b["numbers"].index(numbers[n]) for n in a["numbers"]]
    np.testing.assert_array_equal(a["X"], b["X"][:, back])
    np.testing.assert_array_equal(a["alive"], b["alive"][:, back])


@real
def test_the_real_length_is_not_an_input(archive, models):
    """Races are cut at their real end, which decides how many rows there are and nothing else: any shorter cut gives the same rows. Races that were shortened still count from the planned distance."""
    left = FEATURES.index("laps_left")
    d = archive[2023, 14]  # 53 laps planned, 51 run
    assert len(d["X"]) == 50 and d["X"][-1, 0, left] == 3
    for n in (1, 30, 49):
        part = dict(d, **{k: d[k][:n] for k in ("X", "alive", "order")})
        for m, model in models.items():
            np.testing.assert_allclose(model.predict(part)["win"], model.predict(d)["win"][:n], rtol=0, atol=CLOSE, err_msg=m)
    assert all(d["X"][k, 0, left] == max(d["total"] - k - 1, 0) for d in archive.values() for k in (0, len(d["X"]) - 1))


def test_the_lowest_score_for_a_miss_is_the_same_for_everybody():
    """A winner who looked retired costs a fixed amount, so no model gains by calling many cars retired."""
    assert predict.nll(np.zeros((3, 4)), dict(win=2)).tolist() == [pytest.approx(-np.log(1e-4))] * 3


# ---------------------------------------------------------------- every cut of every race, ten minutes: python tests/test_leakage.py
def differing(d, laps, entries, form, rule, cuts_):
    """Cuts whose inputs change when every later row is deleted: (lap index, inputs, running cars) as they would have been."""
    for k in cuts_:
        e = frames(entries, future("delete later laps", laps, entries, float(d["cut"][k]))[0], d["circuit"], form, total=d["total"], rule=rule)
        if (np.abs(e["X"][k] - d["X"][k]) > CLOSE).any() or (e["alive"][k] != d["alive"][k]).any():
            yield k, e["X"][k], e["alive"][k]


def audit(rules=("v6", "v7")):
    from pitwall.etl import load
    from pitwall.features import dataset
    results, laps, net = load("results"), dict(tuple(load("laps").groupby("session_key"))), load_model("race_frozen.pkl")["models"]["GRU"]
    form = form_table(results)
    for rule in rules:
        data, found = dataset(rule=rule), []
        for d in data:
            entries = results[(results.season == d["season"]) & (results["round"] == d["round"]) & ~results.status.isin(["Did not start", "Withdrew"])]
            for k, X, alive in differing(d, laps[d["session_key"]], entries, form[form.order == d["season"] * 100 + d["round"]], rule, range(len(d["X"]))):
                part = {n: d[n][:k + 1].copy() for n in ("X", "alive")}
                before = net.predict(part)["win"][k]
                part["X"][k], part["alive"][k] = X, alive
                after = net.predict(part)["win"][k]
                change = lambda w: -np.log(max(w[d["win"]], 1e-4))
                found.append((d["season"], d["round"], k + 1, int((np.abs(X - d["X"][k]) > CLOSE).any(1).sum()), round(float(np.abs(after - before).max()), 5), round(float(change(after) - change(before)) / len(d["X"]), 6)))
        print(f"rule {rule}: {sum(len(d['X']) for d in data)} cuts, {sum(d['alive'].size for d in data)} car-snapshots. Cuts whose inputs depend on later rows: {len(found)}")
        if found:
            print("  largest change of a win chance", max(f[4] for f in found), "| median", float(np.median([f[4] for f in found])))
            for season in sorted({f[0] for f in found}):
                print(f"  {season}: effect on the season's mean log loss {sum(f[5] for f in found if f[0] == season) / sum(d['season'] == season for d in data):+.6f}")
        for f in found:
            print("   season %d round %d lap %d, cars %d, largest win change %.5f, change of the race's log loss %+.6f" % f)


if __name__ == "__main__":
    audit()
