"""Train the race network on your own computer, on an NVIDIA card if PyTorch can reach one, otherwise on the processor.

python -m pitwall.train --check        what this computer has and whether the card can be used
python -m pitwall.train                train on 2023 and 2024. The last eight of those races decide when to stop
python -m pitwall.train --resume       go on after an interruption
python -m pitwall.train --benchmark    time the processor and the card and write reports/gpu_v7.json

Weights and logs go to local/train and are never published. A trained network is an experiment: the dashboard keeps its own model.
2025 and 2026 are used test seasons, so nothing here is scored on them.
"""
import argparse
import json
import os
import platform
import shutil
import subprocess  # nosec B404 - one fixed call to nvidia-smi
import sys
import time
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .config import LOCAL, REPORTS, STORE, THREADS
from .features import FEATURES
from .predict import nll, softmax
from .sequence import SequenceNet, Stream, labels, pad, race_loss

RUNS = LOCAL / "train"
OutOfMemory = torch.OutOfMemoryError


# ---------------------------------------------------------------- what this computer has
def memory():
    """(total, in use by this program, highest so far) in MB. None where the system does not tell."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Status(ctypes.Structure):
                _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD), *[(n, ctypes.c_ulonglong) for n in ("total", "free", "page", "page_free", "virtual", "virtual_free", "extended")]]

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD), *[(n, ctypes.c_size_t) for n in ("peak", "now", "a", "b", "c", "d", "e", "f")]]
            s, c = Status(length=ctypes.sizeof(Status)), Counters(cb=ctypes.sizeof(Counters))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(ctypes.windll.kernel32.GetCurrentProcess()), ctypes.byref(c), c.cb)
            return s.total >> 20, c.now >> 20, c.peak >> 20
        rows = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") >> 20, int(rows["VmRSS"].split()[0]) >> 10, int(rows["VmHWM"].split()[0]) >> 10
    except (OSError, KeyError, ValueError, AttributeError):
        return None, None, None


def processor():
    try:
        if os.name == "nt":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        return next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    except (OSError, StopIteration):
        return platform.processor() or platform.machine()


def driver():
    """What the NVIDIA driver itself reports, so that a missing card and a PyTorch build without CUDA can be told apart."""
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return None
    try:
        r = subprocess.run([exe, "--query-gpu=name,driver_version,memory.total,memory.used,utilization.gpu", "--format=csv,noheader"], capture_output=True, text=True, timeout=20)  # noqa: S603  # nosec B603
        return r.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def machine():
    total, *_ = memory()
    card, usable = driver(), torch.cuda.is_available()
    out = dict(system=platform.platform(), processor=processor(), cores=os.cpu_count(), threads=THREADS, ram_mb=total, disk_free_gb=round(shutil.disk_usage(LOCAL if LOCAL.exists() else ".").free / 2**30, 1), python=platform.python_version(),
               torch=torch.__version__, cuda_build=torch.version.cuda, cuda=usable, driver=card)
    if usable:
        p = torch.cuda.get_device_properties(0)
        out |= dict(card=p.name, vram_mb=p.total_memory >> 20, vram_free_mb=torch.cuda.mem_get_info()[0] >> 20, cudnn=torch.backends.cudnn.version())
    elif torch.version.cuda is None:
        out["why_no_cuda"] = "This PyTorch was built without CUDA. On Windows, pip installs that build by default. Choose the CUDA build for Windows on pytorch.org/get-started/locally and run its command with .venv\\Scripts\\python.exe."
    else:
        out["why_no_cuda"] = "PyTorch has CUDA, but no NVIDIA card answers." + (" The driver lists one, so update the driver." if card else " nvidia-smi was not found either, so there is no card or no driver.")
    return out


# ---------------------------------------------------------------- one update
class Trainer:
    """Batches of whole races. A micro-batch holds as many races as fit in memory, and gradients add up until `races` are through."""
    def __init__(self, model, device, races=4, micro=0, amp=True, lr=2e-3, decay=.02, steps=1, seed=1):
        torch.manual_seed(seed)
        self.model, self.device, self.races, self.micro = model, device, races, micro or races
        self.net = model.make().to(device)
        self.opt = torch.optim.AdamW(self.net.parameters(), lr=lr, weight_decay=decay)
        self.sched = torch.optim.lr_scheduler.OneCycleLR(self.opt, lr, total_steps=max(steps, 1))
        self.amp = amp and device == "cuda"
        self.scaler = torch.amp.GradScaler("cuda", enabled=self.amp)
        self.shrunk = self.repeated = 0

    def loss(self, items):
        """Sum over the races of this micro-batch."""
        x, alive, laps = (t.to(self.device) for t in pad([(d["Z"], d["alive"], None) for d in items]))
        y = {k: v.to(self.device) for k, v in labels(items).items()}
        with torch.autocast(self.device, enabled=True) if self.amp else nullcontext():
            o = self.net(x, alive, laps)[0]
        return race_loss(o.float(), alive, laps, y, self.model.hp["extra"], self.model.hp["only_win"]).sum()

    def update(self, items):
        """One step on `items`. If the memory runs out, the micro-batch is halved and the same step is done again from the start.

        In half precision the loss is multiplied by a large number so that small gradients survive. That number starts too high on purpose. When the gradients overflow, it is halved and the same races are used again, so no step and no place in the learning rate plan is lost.
        """
        while True:
            total, norm = self.gradients(items)
            overflow = self.scaler.is_enabled() and np.isfinite(total) and not np.isfinite(norm) and self.scaler.get_scale() > 1
            self.scaler.step(self.opt)  # does nothing after an overflow
            self.scaler.update()
            if not overflow:
                break
            self.repeated += 1
        self.sched.step()
        return total, norm

    def gradients(self, items):
        while True:
            try:
                self.opt.zero_grad(set_to_none=True)
                total = 0.
                for i in range(0, len(items), self.micro):
                    part = self.loss(items[i:i + self.micro]) / len(items)
                    self.scaler.scale(part).backward()
                    total += float(part.detach())
                break
            except OutOfMemory:
                if self.micro == 1:
                    raise
                self.micro, self.shrunk = self.micro // 2, self.shrunk + 1
                if self.device == "cuda":
                    torch.cuda.empty_cache()
        self.scaler.unscale_(self.opt)
        return total, float(nn.utils.clip_grad_norm_(self.net.parameters(), self.model.hp["clip"]))

    def score(self, races):
        """Mean win log loss, each race once, without any temperature."""
        self.net.eval()
        out = []
        with torch.no_grad():
            for d in races:
                o = self.net(torch.from_numpy(d["Z"])[None].to(self.device), torch.from_numpy(d["alive"])[None].to(self.device))[0]
                out.append(nll(softmax(np.where(d["alive"], o[0, ..., 0].float().cpu().numpy(), -1e9)), d).mean())
        self.net.train()
        return float(np.mean(out))


# ---------------------------------------------------------------- checkpoints
def save(path, state):
    """Written beside the target first, so a power cut leaves the last good file."""
    temp = path.with_suffix(".part")
    torch.save(state, temp)
    temp.replace(path)


def snapshot(t, rng, epoch, best, history):
    return dict(epoch=epoch, net=t.net.state_dict(), opt=t.opt.state_dict(), sched=t.sched.state_dict(), scaler=t.scaler.state_dict(), micro=t.micro, best=best, history=history, order=json.dumps(rng.bit_generator.state),
                torch_rng=torch.get_rng_state(), cuda_rng=torch.cuda.get_rng_state_all() if t.device == "cuda" else [])


def restore(t, rng, path):
    s = torch.load(path, map_location="cpu", weights_only=True)  # tensors and plain values only, so the file cannot run code
    t.net.load_state_dict(s["net"])
    t.opt.load_state_dict(s["opt"])
    t.sched.load_state_dict(s["sched"])
    t.scaler.load_state_dict(s["scaler"])
    t.micro = s["micro"]
    rng.bit_generator.state = json.loads(s["order"])
    torch.set_rng_state(s["torch_rng"])
    if t.device == "cuda" and s["cuda_rng"]:
        torch.cuda.set_rng_state_all(s["cuda_rng"])
    return s


def fit_seed(model, train, check, folder, seed, device="cpu", epochs=30, races=4, micro=0, lr=2e-3, patience=6, amp=True, resume=False, stop_after=None, say=print):
    """Train one seed. Everything needed to go on is saved after each pass, so a resumed run ends where an uninterrupted one ends."""
    folder.mkdir(parents=True, exist_ok=True)
    last = folder / f"seed_{seed}.pt"
    updates = -(-len(train) // races)
    t, rng = Trainer(model, device, races, micro, amp, lr, model.hp["decay"], epochs * updates, seed), np.random.default_rng(seed)
    begin, best, history = 0, dict(loss=float("inf"), epoch=0, net=None), []
    if resume and last.exists():
        s = restore(t, rng, last)
        begin, best, history = s["epoch"], s["best"], s["history"]
        say(f"seed {seed}: going on after pass {begin}")
    for epoch in range(begin + 1, epochs + 1):
        if epoch - 1 - best["epoch"] >= patience and best["net"] is not None:
            break
        clock, order = time.perf_counter(), rng.permutation(len(train))
        if device == "cuda":
            torch.cuda.reset_peak_memory_stats()
        t.net.train()
        rows = np.array([t.update([train[j] for j in order[i:i + races]]) for i in range(0, len(order), races)])
        row = dict(epoch=epoch, train=float(rows[:, 0].mean()), check=t.score(check), gradient=float(np.median(rows[:, 1])), seconds=time.perf_counter() - clock, micro=t.micro, ram_mb=memory()[1], vram_mb=torch.cuda.max_memory_allocated() >> 20 if device == "cuda" else None)
        history.append(row)
        if row["check"] < best["loss"]:
            best = dict(loss=row["check"], epoch=epoch, net={k: v.detach().cpu().clone() for k, v in t.net.state_dict().items()})
        save(last, snapshot(t, rng, epoch, best, history))
        say(f"seed {seed} pass {epoch:3}/{epochs}  train {row['train']:.4f}  check {row['check']:.4f}{' *' if best['epoch'] == epoch else ''}  {row['seconds']:.1f} s  batch {row['micro']}  RAM {row['ram_mb']} MB" + (f"  VRAM {row['vram_mb']} MB" if row["vram_mb"] is not None else ""))
        if stop_after and epoch >= stop_after:
            return None
    return {k: v.numpy() for k, v in best["net"].items()}, history


def prepare(model, races):
    """Inputs scaled with numbers from the training races only."""
    return [dict(d, Z=model.standard(d["X"])) for d in races]


def scaling(model, train):
    flat = np.concatenate([model.scale(d["X"])[d["alive"]] for d in train])
    model.mean, model.std = flat.mean(0), flat.std(0) + 1e-3


def train(a):
    from .features import dataset
    if not (STORE / "tables" / "laps.parquet").exists():
        sys.exit("The race timing data is missing, so there is nothing to train on. See README.md.")
    dev = [d for d in dataset() if d["season"] <= 2024]
    past, check = dev[:-a.check_races], dev[-a.check_races:]
    device = pick_device(a.device)
    torch.set_num_threads(THREADS)
    model = SequenceNet(core=a.core, mix=a.mix, hidden=a.hidden, epochs=a.epochs, lr=a.lr, seeds=tuple(range(1, a.seeds + 1)), extra=a.extra)
    scaling(model, past)
    past, check = prepare(model, past), prepare(model, check)
    folder = RUNS / a.name
    settings = {k: v for k, v in vars(a).items() if k not in ("resume", "benchmark", "check", "device")}
    about = folder / "run.json"
    if a.resume and about.exists() and json.loads(about.read_text())["settings"] != settings:
        sys.exit(f"{about} was started with other settings. Use the same ones, or give this run another --name.")
    folder.mkdir(parents=True, exist_ok=True)
    about.write_text(json.dumps(dict(settings=settings, machine=machine(), device=device, races=len(past), check_races=len(check), started_utc=datetime.now(timezone.utc).isoformat()), indent=1))
    begin, model.states, logs = time.perf_counter(), [], {}
    for seed in model.hp["seeds"]:
        state, logs[seed] = fit_seed(model, past, check, folder, seed, device, a.epochs, a.races, a.batch, a.lr, a.patience, not a.no_amp, a.resume)
        model.states.append(state)
    np.savez(folder / "weights.npz", mean=model.mean, std=model.std, about=json.dumps(model.hp), **{f"{i}/{k}": v for i, s in enumerate(model.states) for k, v in s.items()})
    (folder / "log.json").write_text(json.dumps(logs, indent=1))
    p = [nll(model.predict(d)["win"], d).mean() for d in check]
    print(f"{device}: {time.perf_counter() - begin:.0f} s. Win log loss on the {len(check)} check races, which also chose when to stop: {np.mean(p):.4f}. Weights: {folder / 'weights.npz'}")


def load_weights(path):
    with np.load(path, allow_pickle=False) as z:
        hp = json.loads(str(z["about"]))
        model = SequenceNet(**(hp | dict(seeds=tuple(hp["seeds"]), drop=tuple(hp["drop"]))))
        model.mean, model.std = z["mean"], z["std"]
        model.states = [{k.split("/", 1)[1]: z[k] for k in z.files if k.startswith(f"{i}/")} for i in range(len(hp["seeds"]))]
    return model


def pick_device(want):
    if want == "cuda" and not torch.cuda.is_available():
        sys.exit(machine()["why_no_cuda"])
    return "cuda" if want != "cpu" and torch.cuda.is_available() else "cpu"


# ---------------------------------------------------------------- benchmark
def fake(laps=78, cars=22, seed=0):
    """A race of random numbers with plausible sizes. Timing does not depend on their meaning."""
    rng = np.random.default_rng(seed)
    X = rng.normal(0, 1, (laps - 1, cars, len(FEATURES))).astype(np.float32)
    X[..., 0], final = np.argsort(np.argsort(X[..., 0], 1), 1), rng.permutation(cars) + 1
    alive = np.arange(1, laps)[:, None] <= np.where(final > cars - 3, rng.integers(2, laps, cars), laps)
    return dict(X=np.abs(X), Z=X, alive=alive, final=final, win=int(final.argmin()), pit_next=(rng.random(alive.shape) < .04) * 1., order=np.argsort(np.argsort(X[..., 0], 1), 1) + 1, codes=[f"C{i}" for i in range(cars)])


def wait(device):
    if device == "cuda":
        torch.cuda.synchronize()


def measure(device, hidden=32, passes=3, lengths=(78, 90, 100, 150, 300, 600, 1200, 2400), most_seconds=60.):
    """Training, inference and the longest race tried on one device. Everything reported here was run."""
    model = SequenceNet(hidden=hidden, seeds=(1,))
    model.mean, model.std = np.zeros(len(FEATURES), np.float32), np.ones(len(FEATURES), np.float32)
    races, out = [fake(seed=i) for i in range(16)], dict(status="measured", hidden=hidden, laps=78, cars=22, training=[], lengths=[])
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    for size in (1, 4, 16):
        t = Trainer(model, device, races=size, steps=1000)
        before = [p.detach().clone() for p in t.net.parameters()]
        t.update(races[:size])  # the first step also builds buffers and is not timed
        wait(device)
        begin = time.perf_counter()
        for _ in range(passes):
            for i in range(0, len(races), size):
                t.update(races[i:i + size])
        wait(device)
        seconds = (time.perf_counter() - begin) / passes
        out["training"].append(dict(races_per_step=size, micro_batch=t.micro, ms_per_race=1000 * seconds / len(races), seconds_per_pass_of_46_races=46 * seconds / len(races), weights_changed=any(bool((a != b).any()) for a, b in zip(before, t.net.parameters()))))
    out["peak_ram_mb"], out["peak_vram_mb"] = memory()[2], torch.cuda.max_memory_allocated() >> 20 if device == "cuda" else None
    net, d = t.net.eval(), races[0]
    x, alive = torch.from_numpy(d["Z"])[None].to(device), torch.from_numpy(d["alive"])[None].to(device)
    state, laps, whole = None, [], []
    with torch.no_grad():
        for k in range(x.shape[1]):
            begin = time.perf_counter()
            _, state = net(x[:, k:k + 1], alive[:, k:k + 1], None, state)
            wait(device)
            laps.append(1000 * (time.perf_counter() - begin))
        for _ in range(20):
            begin = time.perf_counter()
            net(x, alive)
            wait(device)
            whole.append(1000 * (time.perf_counter() - begin))
    out["inference"] = dict(ms_per_lap_median=float(np.median(laps[5:])), ms_per_lap_p95=float(np.percentile(laps[5:], 95)), ms_whole_race_lap_by_lap=float(np.sum(laps)), ms_whole_race_at_once=float(np.median(whole)), networks=1)
    model.states = [{k: v.detach().cpu().numpy() for k, v in net.state_dict().items()}]
    if device == "cpu":  # the complete live path with three networks and the chances of every car
        model.states, times = model.states * 3, []
        s = Stream(model)
        for k in range(77):
            begin = time.perf_counter()
            s.step("benchmark", d["codes"], k + 1, d["X"][k], d["alive"][k])
            times.append(1000 * (time.perf_counter() - begin))
        out["live_path"] = dict(ms_per_lap_median=float(np.median(times[5:])), ms_per_lap_p95=float(np.percentile(times[5:], 95)), ms_whole_race=float(np.sum(times)), networks=3)
    for n in lengths:
        t, d = Trainer(model, device, races=1, steps=10), fake(n, 22)
        if device == "cuda":
            torch.cuda.reset_peak_memory_stats()
        try:
            t.update([d])  # finds the scale for half precision and builds buffers, not timed
            wait(device)
            begin = time.perf_counter()
            loss, norm = t.update([d])
            wait(device)
        except OutOfMemory:
            out["lengths"].append(dict(laps=n, result="out of memory"))
            break
        seconds = time.perf_counter() - begin
        out["lengths"].append(dict(laps=n, result="ok" if np.isfinite(loss) and np.isfinite(norm) else "not finite", seconds_forward_backward_update=seconds, peak_ram_mb=memory()[2], peak_vram_mb=torch.cuda.max_memory_allocated() >> 20 if device == "cuda" else None))
        if seconds > most_seconds:
            break
    out["longest_race_tried"] = max((r["laps"] for r in out["lengths"] if r["result"] == "ok"), default=None)
    return out, model, races[0]


def agreement(model, d):
    """Largest difference between the outputs of the card and the processor for the same weights."""
    net, x, alive = model.nets()[0], torch.from_numpy(d["Z"])[None], torch.from_numpy(d["alive"])[None]
    with torch.no_grad():
        a = net(x, alive)[0]
        b = net.to("cuda")(x.to("cuda"), alive.to("cuda"))[0].cpu()
    return float((a - b).abs().max())


def benchmark(a):
    from .compare import rounded
    here = machine()
    torch.set_num_threads(THREADS)
    out = dict(created_utc=datetime.now(timezone.utc).isoformat(), machine=here, data="random numbers in the shape of 16 races of 78 laps and 22 cars", procedure="first step of each setting not timed, then three passes; inference after five laps of warm-up; median and 95th percentile")
    out["cpu"], model, d = measure("cpu", a.hidden)
    if here["cuda"]:
        try:
            out["gpu"], *_ = measure("cuda", a.hidden)
            out["gpu"]["largest_difference_to_cpu"] = agreement(model, d)
        except RuntimeError as e:
            out["gpu"] = dict(status="FAILED", evidence=str(e)[:500])
    else:
        out["gpu"] = dict(status="BLOCKED", evidence=dict(torch_cuda_is_available=False, cuda_build=here["cuda_build"], nvidia_smi=here["driver"], reason=here["why_no_cuda"]), resume="On a computer with an NVIDIA card: python -m pitwall.train --check, then python -m pitwall.train --benchmark")
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "gpu_v7.json").write_text(json.dumps(rounded(out), indent=1))
    print(json.dumps(rounded(out, 3), indent=1))


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m pitwall.train", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="show the hardware and stop")
    p.add_argument("--benchmark", action="store_true", help="measure times and memory and stop")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--name", default="gru")
    p.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    p.add_argument("--core", choices=("gru", "lstm", "tcn", "transformer"), default="gru")
    p.add_argument("--mix", choices=("attention", "graph"), default="attention")
    p.add_argument("--hidden", type=int, default=32)
    p.add_argument("--extra", type=float, default=0., help="weight of the tasks that look five laps ahead")
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--patience", type=int, default=6, help="stop after so many passes without a better score on the check races")
    p.add_argument("--races", type=int, default=4, help="races per step. Gradients add up when they do not fit in memory together")
    p.add_argument("--batch", type=int, default=0, help="races in memory at once, 0 to find out")
    p.add_argument("--seeds", type=int, default=3)
    p.add_argument("--lr", type=float, default=2e-3)
    p.add_argument("--check-races", type=int, default=8)
    p.add_argument("--no-amp", action="store_true", help="full precision on the card")
    a = p.parse_args(argv)
    if a.check:
        print(json.dumps(machine(), indent=1))
    elif a.benchmark:
        benchmark(a)
    else:
        train(a)


if __name__ == "__main__":
    main()
