"""Training on the owner's computer: interruption, small memory, early stopping, and the card where there is one."""
import json
import pickle

import numpy as np
import pytest
import torch

from pitwall import sequence, train

KEYS = dict(epochs=6, races=2, patience=99, say=lambda *_: None)


@pytest.fixture(scope="module")
def setup():
    model = sequence.SequenceNet(hidden=8)
    model.mean, model.std = np.zeros(23, np.float32), np.ones(23, np.float32)
    return model, [train.fake(30 + 7 * i, 12 + i, i) for i in range(5)], [train.fake(40, 14, 9)]


def equal(a, b):
    for k in a:
        np.testing.assert_array_equal(a[k], b[k], err_msg=k)


def test_a_resumed_run_ends_where_an_uninterrupted_one_ends(setup, tmp_path):
    whole, log = train.fit_seed(*setup, tmp_path / "a", 1, **KEYS)
    assert train.fit_seed(*setup, tmp_path / "b", 1, stop_after=3, **KEYS) is None
    torch.manual_seed(999)  # whatever happened in between must not matter
    again, log2 = train.fit_seed(*setup, tmp_path / "b", 1, resume=True, **KEYS)
    equal(whole, again)
    assert len(log) == len(log2) == 6 and [(r["train"], r["check"]) for r in log] == [(r["train"], r["check"]) for r in log2]


def test_a_crash_in_the_middle_of_a_pass_costs_only_that_pass(setup, tmp_path, monkeypatch):
    whole, _ = train.fit_seed(*setup, tmp_path / "a", 2, **KEYS)
    real, calls = train.Trainer.update, []

    def unplugged(self, items):
        calls.append(1)
        if len(calls) == 11:  # three steps per pass, so this is in pass 4
            raise KeyboardInterrupt
        return real(self, items)
    monkeypatch.setattr(train.Trainer, "update", unplugged)
    with pytest.raises(KeyboardInterrupt):
        train.fit_seed(*setup, tmp_path / "b", 2, **KEYS)
    monkeypatch.setattr(train.Trainer, "update", real)
    said = []
    again, _ = train.fit_seed(*setup, tmp_path / "b", 2, resume=True, **(KEYS | dict(say=said.append)))
    assert "after pass 3" in said[0]
    equal(whole, again)


def gradient(setup, micro, monkeypatch=None):
    model, races, _ = setup
    t = train.Trainer(model, "cpu", races=4, micro=micro, steps=10)
    t.net.eval()  # dropout would draw other numbers for another batch
    if monkeypatch:
        real = t.loss

        def small(items):
            if len(items) > 1:
                raise torch.OutOfMemoryError("pretend")
            return real(items)
        monkeypatch.setattr(t, "loss", small)
    t.net.train = lambda *_: t.net
    total, norm = t.update(races[:4])
    return total, norm, torch.cat([p.detach().ravel() for p in t.net.parameters()]).numpy(), t


def test_split_batches_give_the_gradient_of_the_whole(setup):
    a, b = gradient(setup, 4), gradient(setup, 1)
    assert a[0] == pytest.approx(b[0], rel=1e-5) and a[1] == pytest.approx(b[1], rel=1e-4)


def test_running_out_of_memory_halves_the_batch_and_repeats_the_step(setup, monkeypatch):
    a, b = gradient(setup, 1), gradient(setup, 4, monkeypatch)
    assert b[3].micro == 1 and b[3].shrunk == 2 and b[3].sched.last_epoch == 1
    np.testing.assert_array_equal(a[2], b[2])


def test_it_stops_when_the_check_races_get_worse(setup, tmp_path, monkeypatch):
    values = iter([1., .8, .9, .95, .97, .99])
    monkeypatch.setattr(train.Trainer, "score", lambda self, races: next(values))
    _, log = train.fit_seed(*setup, tmp_path, 1, **(KEYS | dict(patience=2)))
    assert [r["check"] for r in log] == [1., .8, .9, .95]


def test_a_checkpoint_cannot_run_code(setup, tmp_path):
    class Bad:
        def __reduce__(self):
            return print, ("this must not run",)
    (tmp_path / "seed_1.pt").write_bytes(pickle.dumps(Bad()))
    with pytest.raises(Exception, match="(?i)weights_only|invalid|unsupported|magic|failed"):
        train.fit_seed(*setup, tmp_path, 1, resume=True, **KEYS)


def test_saved_weights_can_be_read_back(setup, tmp_path):
    model = setup[0]
    model.states = [train.fit_seed(*setup, tmp_path, s, **(KEYS | dict(epochs=1)))[0] for s in model.hp["seeds"]]
    np.savez(tmp_path / "w.npz", mean=model.mean, std=model.std, about=json.dumps(model.hp), **{f"{i}/{k}": v for i, s in enumerate(model.states) for k, v in s.items()})
    d = setup[2][0]
    np.testing.assert_array_equal(train.load_weights(tmp_path / "w.npz").predict(d)["win"], model.predict(d)["win"])


def test_the_benchmark_measures_the_processor_and_never_guesses_the_card(tmp_path, monkeypatch):
    monkeypatch.setattr(train, "REPORTS", tmp_path)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    real = train.measure
    monkeypatch.setattr(train, "measure", lambda device, hidden: real(device, hidden, passes=1, lengths=(78, 150)))
    train.main(["--benchmark", "--hidden", "8"])
    out = json.loads((tmp_path / "gpu_v7.json").read_text())
    assert out["cpu"]["status"] == "measured" and out["cpu"]["longest_race_tried"] == 150 and all(r["weights_changed"] and r["ms_per_race"] > 0 for r in out["cpu"]["training"])
    assert out["gpu"]["status"] == "BLOCKED" and set(out["gpu"]) == {"status", "evidence", "resume"}


@pytest.mark.skipif(not torch.cuda.is_available(), reason="needs an NVIDIA card")
def test_the_card_trains_and_agrees_with_the_processor():
    out, model, d = train.measure("cuda", 32, passes=1, lengths=(78, 150))
    assert out["status"] == "measured" and out["longest_race_tried"] == 150 and out["peak_vram_mb"] > 0
    assert all(r["weights_changed"] for r in out["training"]) and train.agreement(model, d) < 1e-3


def test_an_overflow_in_half_precision_repeats_the_step():
    """Seen on the first real card: the first steps were left out while the learning rate went on."""
    races, ends = [train.fake(12, 6, seed=i) for i in range(2)], []
    for scale in (1., 2. ** 127):  # the second one overflows until it has been lowered
        model = sequence.SequenceNet(hidden=8, seeds=(1,))
        model.mean, model.std = np.zeros(23, np.float32), np.ones(23, np.float32)
        t = train.Trainer(model, "cpu", races=2, steps=10)
        t.scaler = torch.amp.GradScaler("cpu", init_scale=scale, backoff_factor=2. ** -20)
        t.net.eval()  # without dropout, which would draw other numbers in the repeated step
        flat = lambda pick: torch.cat([pick(p).detach().ravel().clone() for p in t.net.parameters()])
        before, rate = flat(lambda p: p), t.sched.get_last_lr()[0]
        loss, norm = t.update(races)
        assert np.isfinite(loss) and np.isfinite(norm) and t.sched.last_epoch == 1
        ends.append((t.repeated, flat(lambda p: p) - before, flat(lambda p: torch.zeros_like(p) if p.grad is None else p.grad)))
    assert ends[0][0] == 0 and ends[1][0] > 0
    # Adam divides by the size of the gradient. Where that is only rounding, near 1e-10, the step is rounding too and differs between processors.
    real = ends[0][2].abs() > 1e-6
    assert real.float().mean() > .9
    assert (ends[1][1][real].abs() > rate / 2).all()  # the step was taken, not left out
    assert torch.allclose(ends[0][1][real], ends[1][1][real], rtol=0, atol=1e-6)
