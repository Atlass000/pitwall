"""Race length, grid size, padding, lost laps, streaming and saved state of the lap-by-lap networks."""
import subprocess
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

from pitwall import predict, sequence
from pitwall.config import STORE, load_model
from pitwall.features import form_table, frames

ROOT = Path(__file__).resolve().parent.parent
real = pytest.mark.skipif(not (STORE / "tables" / "laps.parquet").exists() or (STORE / "SYNTHETIC.txt").exists(), reason="needs the private race data")
# Streaming runs the same sums lap by lap. On the development machine the results were identical to the last bit, but another processor may round differently.
CLOSE = 1e-5
DRAWS = 4 / 400  # expected places come from 400 random orders. A rounding error can swap two cars in a few of them, and each swap moves a place by 1/400
SHAPES = ((44, 20, "short"), (78, 20, "full distance"), (78, 22, "stopped after 51 laps"), (90, 22, "full distance"), (100, 20, "red flag and restart"), (150, 26, "endurance, retirements"))
PARTS = (dict(), dict(core="lstm"), dict(core="tcn"), dict(core="transformer"), dict(mix="graph"), dict(extra=.3))


def made(laps, cars, story, rd=1):
    """One synthetic race with labels, in the form `features.dataset` gives."""
    from scripts.make_synthetic import race
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        r = race(rd, laps, cars, story)
    entries = pd.DataFrame(r["results"])
    d = frames(entries, pd.DataFrame(r["laps"]), "synthetic", form_table(entries), total=laps)
    final = entries.sort_values("driver_number").position.to_numpy()
    for k in ("X", "order", "alive", "cut", "pit_next"):
        d[k] = d[k][:entries.laps.max() - 1]
    return dict(d, final=final, win=int(final.argmin()), grid=np.arange(1, cars + 1), season=2026, round=rd)


@pytest.fixture(scope="module")
def races():
    return [made(*shape, rd=i) for i, shape in enumerate(SHAPES, 1)]


@pytest.fixture(scope="module")
def frozen():
    return load_model("race_frozen.pkl")["models"]["GRU"]


@pytest.fixture(scope="module")
def small(races):
    """One quickly trained network of every kind. Their scores mean nothing, their arithmetic is what counts."""
    return [sequence.SequenceNet(hidden=8, epochs=1, seeds=(1, 2), **parts).fit(races[:2]) for parts in PARTS]


def same(a, b, close=CLOSE):
    for k in a:
        np.testing.assert_allclose(a[k], b[k], rtol=0, atol=DRAWS if k == "position" else close, err_msg=k)


# ---- streaming
def test_streaming_equals_the_whole_prefix_for_every_length_and_grid(frozen, races):
    for d in races:
        same(sequence.stream(frozen, d), frozen.predict(d))


@real
@pytest.mark.parametrize(("season", "rd"), [(2023, 6), (2024, 8), (2025, 8), (2026, 6)])
def test_streaming_equals_the_whole_prefix_in_monaco(frozen, archive, season, rd):
    d = archive[season, rd]
    assert len(d["X"]) == 77 and d["total"] == 78
    same(sequence.stream(frozen, d), frozen.predict(d))


def test_the_streaming_check_can_fail(frozen, races):
    """Without the state, or with one lap left out, the chances do move."""
    d = races[1]
    whole, s, forgetful = frozen.predict(d)["win"], sequence.Stream(frozen), []
    for k in range(len(d["X"])):
        s.state = [None] * len(s.nets)
        forgetful.append(s.step("a", d["numbers"], k + 1, d["X"][k], d["alive"][k])["win"])
    assert np.abs(np.array(forgetful) - whole).max() > .01
    s = sequence.Stream(frozen)
    out = {k + 1: s.step("a", d["numbers"], k + 1, d["X"][k], d["alive"][k])["win"] for k in range(len(d["X"])) if k != 30}
    assert s.lost == [31] and np.abs(out[32] - whole[31]).max() > 1e-6


def test_a_new_race_starts_from_nothing(frozen, races):
    a, b = races[1], races[3]
    s = sequence.Stream(frozen)
    for k in range(40):
        s.step("a", a["numbers"], k + 1, a["X"][k], a["alive"][k])
    after = [s.step("b", b["numbers"], k + 1, b["X"][k], b["alive"][k]) for k in range(30)]  # another grid size too
    fresh = sequence.stream(frozen, b, upto=30)
    np.testing.assert_array_equal(np.stack([r["win"] for r in after]), fresh["win"])
    assert s.race == "b" and s.lap == 30 and s.lost == []
    np.testing.assert_array_equal(s.step("a", a["numbers"], 1, a["X"][0], a["alive"][0])["win"], sequence.stream(frozen, a, upto=1)["win"][0])


def test_steps_that_make_no_sense_are_refused(frozen, races):
    d = races[0]
    s = sequence.Stream(frozen)
    s.step("a", d["numbers"], 1, d["X"][0], d["alive"][0])
    with pytest.raises(ValueError, match="does not follow"):
        s.step("a", d["numbers"], 1, d["X"][0], d["alive"][0])
    with pytest.raises(ValueError, match="entrants"):
        s.step("a", d["numbers"][::-1], 2, d["X"][1], d["alive"][1])
    with pytest.raises(ValueError, match="recurrent"):
        sequence.Stream(sequence.SequenceNet(core="tcn"))


def test_a_saved_state_continues_in_another_process(frozen, races, tmp_path):
    d, stop = races[5], 100
    s = sequence.Stream(frozen)
    for k in range(stop):
        s.step("long", d["numbers"], k + 1, d["X"][k], d["alive"][k])
    s.save(tmp_path / "state.npz")
    np.savez(tmp_path / "rest.npz", X=d["X"][stop:], alive=d["alive"][stop:], numbers=d["numbers"])
    code = ("import sys, numpy as np\nfrom pitwall.config import load_model\nfrom pitwall.sequence import Stream\nz = np.load(sys.argv[2])\n"
            "s = Stream.load(load_model('race_frozen.pkl')['models']['GRU'], sys.argv[1])\n"
            "np.save(sys.argv[3], np.stack([s.step('long', z['numbers'], s.lap + 1, x, a)['win'] for x, a in zip(z['X'], z['alive'])]))")
    subprocess.run([sys.executable, "-c", code, str(tmp_path / "state.npz"), str(tmp_path / "rest.npz"), str(tmp_path / "out.npy")], cwd=ROOT, check=True, timeout=120)  # noqa: S603 - our own code
    np.testing.assert_allclose(np.load(tmp_path / "out.npy"), frozen.predict(d)["win"][stop:], atol=CLOSE)


def test_a_state_of_another_model_is_refused(frozen, small, races, tmp_path):
    s = sequence.Stream(small[0])
    s.step("a", races[0]["numbers"], 1, races[0]["X"][0], races[0]["alive"][0])
    s.save(tmp_path / "state.npz")
    assert sequence.Stream.load(small[0], tmp_path / "state.npz").lap == 1
    with pytest.raises(ValueError, match="another model"):
        sequence.Stream.load(frozen, tmp_path / "state.npz")


def test_lstm_streams_too(small, races):
    same(sequence.stream(small[1], races[5]), small[1].predict(races[5]))


# ---- batches
def test_padding_and_batch_mates_change_nothing(small, frozen, races):
    for model in (*small, sequence.from_v6(frozen)):
        together, _, _ = model.raw([(d["X"], d["alive"], None) for d in races])
        for i, (d, p) in enumerate(zip(races, model.predict_batch(races))):
            alone = model.raw([(d["X"], d["alive"], None)])[0][0]
            np.testing.assert_allclose(together[i, :alone.shape[0], :alone.shape[1]], alone, rtol=0, atol=2e-5)  # outputs before they become chances, typical size 3
            same(p, model.predict(d))


def test_a_lost_lap_is_waited_out(small, races):
    """A lap the provider lost is marked, not invented. The others get what they would get if it had never been in the list."""
    d = races[1]
    laps = np.ones(len(d["X"]), bool)
    laps[[20, 21, 40]] = False
    for model in small:
        p = model.predict_batch([dict(d, laps=laps), races[5]])[0]
        assert all(np.isnan(v[~laps]).all() for v in p.values())
        same({k: v[laps] for k, v in p.items()}, model.predict(dict(d, X=d["X"][laps], alive=d["alive"][laps])))


def test_gradients_ignore_padding(races):
    """A short race learns the same alone and beside a longer one with more cars."""
    short, long = races[0], races[5]
    for parts in PARTS:
        m = sequence.SequenceNet(hidden=8, **parts)
        m.mean, m.std = np.zeros(short["X"].shape[2], np.float32), np.full(short["X"].shape[2], 5, np.float32)
        torch.manual_seed(0)
        net = m.make().eval()  # without dropout, so both passes see the same network
        grads = []
        for items in ([short], [short, long]):
            x, alive, laps = sequence.pad([(m.standard(d["X"]), d["alive"], None) for d in items])
            net.zero_grad()
            sequence.race_loss(net(x, alive, laps)[0], alive, laps, sequence.labels(items), m.hp["extra"])[0].backward()
            grads.append(torch.cat([p.grad.ravel() for p in net.parameters()]).numpy())
        assert np.isfinite(grads[1]).all() and np.abs(grads[0]).max() > 0
        np.testing.assert_allclose(grads[1], grads[0], atol=1e-5 * np.abs(grads[0]).max(), err_msg=str(parts))


# ---- length
def test_no_part_has_a_longest_race(small, races):
    d = races[5]
    long = dict(d, X=np.concatenate([d["X"]] * 3), alive=np.concatenate([d["alive"]] * 3))
    for model in small:
        p = model.predict(long)
        assert p["win"].shape == (3 * 149, 26) and np.isfinite(p["win"]).all() and np.allclose(p["win"].sum(1), 1, atol=1e-4)
    assert 1 + sum(small[2].nets()[0].core.reach) == 256


def test_lap_one_still_counts_at_the_end_of_a_long_race(small, races):
    """The convolutions reach back over 150 laps: a change on lap 1 must be visible in the last raw output."""
    d = races[5]
    changed = dict(d, X=d["X"].copy())
    changed["X"][0, :, 0] = changed["X"][0, ::-1, 0]
    a, b = (small[2].raw([(x["X"], x["alive"], None)])[0][0, -1] for x in (d, changed))
    assert np.abs(a - b).max() > 0


def test_the_new_trainer_is_the_old_one(races):
    old, new = predict.GRUNet(hidden=8, epochs=2, seeds=(1,), device="cpu").fit(races[:3]), sequence.SequenceNet(hidden=8, epochs=2, seeds=(1,)).fit(races[:3])
    same(new.predict(races[3]), old.predict(races[3]), close=1e-4)
    assert new.curve[-1][2] == pytest.approx(old.curve[-1][2], rel=1e-3)


def test_tables_by_place_survive_a_field_of_forty(races):
    d = races[0]
    wide = dict(d, X=np.concatenate([d["X"], d["X"]], 1), alive=np.concatenate([d["alive"]] * 2, 1), final=np.arange(1, 41), win=0, grid=np.arange(1, 41))
    wide["X"][:, :, 0] = np.arange(40)
    for name in ("Leader", "Grid"):
        p = predict.FACTORY[name]().fit([d]).predict(wide)
        assert np.allclose(p["win"].sum(1), 1) and p["win"].shape[1] == 40
