"""Running and keeping the app: model versions, experiment log, backups, drift, and what the Windows command files do.

The command files themselves have not run on Windows here. Their Python part runs for real, in a folder with spaces and Turkish letters."""
import json
import os
import pickle
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from real_server import ARCHIVE, ROOT, Server, free_port, synthetic_store

from pitwall import backup, config, drift, launcher, registry, system

posix = pytest.mark.skipif(os.name == "nt", reason="uses signals of Linux and macOS")


# ---------------------------------------------------------------- models and experiments
@pytest.fixture
def shelf(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "REPORTS", tmp_path / "reports")
    config.MODELS.mkdir()
    return config.MODELS


def test_rollback_brings_the_model_before_back(shelf, capsys):
    for k in (1, 2, 3):
        config.save_model("toy.pkl", {"version": k}, data=f"{k} races", scores=dict(loss=1 / k))
    assert config.load_model("toy.pkl") == {"version": 3} and registry.read()["toy.pkl"]["active"] == 3
    assert registry.main(["rollback", "toy"]) == 0 and config.load_model("toy.pkl") == {"version": 2}
    assert "Version 2 is in use now" in capsys.readouterr().out
    assert registry.rollback("toy.pkl")["version"] == 1 and config.load_model("toy.pkl") == {"version": 1}
    assert registry.main(["rollback", "toy"]) == 1 and "none before it" in capsys.readouterr().out
    assert registry.main(["rollback", "toy", "3"]) == 0 and config.load_model("toy.pkl") == {"version": 3}  # forward works too
    entry = registry.read()["toy.pkl"]
    assert [v["version"] for v in entry["versions"]] == [1, 2, 3] and [s["version"] for s in entry["switches"]] == [1, 2, 3, 2, 1, 3]
    assert entry["versions"][1]["scores"] == dict(loss=.5) and registry.verify() == [] and registry.active()["toy"] == dict(version=3, checksum_ok=True)
    assert registry.main(["rollback", "nothing"]) == 1 and registry.main(["rollback", "toy", "9"]) == 1 and registry.main(["verify"]) == 0 and registry.main(["what"]) == 2


def test_training_twice_with_the_same_result_is_one_version(shelf):
    for _ in range(3):
        config.save_model("toy.pkl", [1, 2])
    assert len(registry.read()["toy.pkl"]["versions"]) == 1


def test_a_model_from_before_the_registry_is_kept(shelf):
    raw = pickle.dumps({"old": True})
    (shelf / "toy.pkl").write_bytes(raw)
    (shelf / "SHA256SUMS").write_text(f"{registry.digest(raw)}  toy.pkl\n")
    config.save_model("toy.pkl", {"old": False})
    assert registry.rollback("toy")["version"] == 1 and config.load_model("toy.pkl") == {"old": True}


def test_a_damaged_version_is_never_put_in_use(shelf):
    for k in (1, 2):
        config.save_model("toy.pkl", k)
    stored = shelf / "versions" / "toy-1.pkl"
    stored.write_bytes(stored.read_bytes() + b"x")
    with pytest.raises(RuntimeError, match="was changed"):
        registry.rollback("toy")
    assert config.load_model("toy.pkl") == 2 and registry.verify() == ["toy.pkl version 1: the file was changed"]
    stored.unlink()
    with pytest.raises(LookupError, match="is not here"):
        registry.rollback("toy")


def test_a_stop_between_model_and_checksum_is_safe(shelf, monkeypatch):
    """The power fails after the new model is written and before its checksum is. The app must refuse to load, and going back must repair it."""
    config.save_model("toy.pkl", "first")
    real = registry.write

    def fails(path, raw):
        if path.name == "SHA256SUMS":
            raise KeyboardInterrupt
        real(path, raw)
    monkeypatch.setattr(registry, "write", fails)
    with pytest.raises(KeyboardInterrupt):
        config.save_model("toy.pkl", "second")
    monkeypatch.setattr(registry, "write", real)
    with pytest.raises(RuntimeError, match="does not match"):
        config.load_model("toy.pkl")
    registry.rollback("toy", 1)
    assert config.load_model("toy.pkl") == "first" and registry.verify() == []


def test_the_shipped_registry_and_log_are_intact():
    assert registry.verify() == []
    for name, entry in registry.read().items():
        assert entry["versions"][-1]["created_utc"] and entry["versions"][-1]["data"], name
    rows = registry.experiments()
    assert len(rows) >= 9 and any(r["result"].startswith("Failed") for r in rows)  # failed experiments stay on record
    race = json.loads((config.REPORTS / "race_model.json").read_text())
    assert rows[0]["scores"]["2025"]["model"] == round(race["tests"]["2025"][race["chosen"]]["nll"], 4)


def test_the_experiment_log_can_only_grow(tmp_path):
    file = tmp_path / "log.jsonl"
    with ThreadPoolExecutor(8) as pool:  # eight trainings end at the same moment
        list(pool.map(lambda i: registry.record(f"run {i}", "Failed" if i % 2 else "Better", dict(loss=i), file=file), range(24)))
    rows = registry.experiments(file)
    assert [r["n"] for r in rows] == list(range(1, 25)) and {r["name"] for r in rows} == {f"run {i}" for i in range(24)} and not file.with_suffix(".lock").exists()
    lines = file.read_text().splitlines()
    for broken in (lines[:5] + lines[6:], [*lines[:5], lines[5].replace("run", "fun"), *lines[6:]], lines[1:]):
        file.write_text("\n".join(broken) + "\n")
        with pytest.raises(RuntimeError, match="changed or removed"):
            registry.experiments(file)
        with pytest.raises(RuntimeError, match="changed or removed"):
            registry.record("more", "x", {}, file=file)  # and nothing is written after a gap


# ---------------------------------------------------------------- backups
@pytest.fixture
def house(tmp_path, monkeypatch):
    for part, name in (("LOCAL", "local"), ("STORE", "local/store"), ("RAW", "local/raw"), ("MODELS", "models")):
        monkeypatch.setattr(config, part, tmp_path / name)
    for file, text in (("local/store/tables/laps.parquet", "laps"), ("local/store/quality.json", "{}"), ("models/a.pkl", "model"), ("models/versions/a-1.pkl", "older"), ("local/raw/open/x/latest.json", "raw")):
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text(text)
    return tmp_path


def content(folder):
    return {f.relative_to(folder).as_posix(): f.read_bytes() for f in sorted(folder.rglob("*")) if f.is_file()}


def test_a_restore_brings_back_every_byte_and_keeps_what_was_there(house):
    before = content(config.STORE), content(config.MODELS)
    file = backup.create(tell=lambda _: None)
    assert backup.verify(file) == [] and not list(file.parent.glob("*.part"))
    (config.STORE / "tables" / "laps.parquet").write_text("damaged")
    (config.STORE / "new.txt").write_text("later work")
    (config.MODELS / "a.pkl").unlink()
    moved = backup.restore(file, tell=lambda _: None)
    assert (content(config.STORE), content(config.MODELS)) == before
    assert content(moved["store"])["new.txt"] == b"later work" and content(moved["store"])["tables/laps.parquet"] == b"damaged"
    assert content(config.RAW) == {"open/x/latest.json": b"raw"} and not list(config.LOCAL.glob(".*new*"))  # raw data was not in the backup, so it is not touched


def test_raw_data_is_included_when_asked(house):
    file = backup.create(raw=True, tell=lambda _: None)
    shutil.rmtree(config.RAW)
    backup.restore(file, tell=lambda _: None)
    assert content(config.RAW) == {"open/x/latest.json": b"raw"}


def test_a_damaged_backup_never_restores_wrong_data(house):
    """One byte changed anywhere, two hundred times. Either the restore is refused and nothing changes, or every byte is right."""
    for f in config.STORE.rglob("*.parquet"):
        f.write_bytes(random.Random(1).randbytes(3000) + b"laps" * 500)
    file = backup.create(tell=lambda _: None)
    good, whole, rng, refused = file.read_bytes(), (content(config.STORE), content(config.MODELS)), random.Random(2), 0
    (config.MODELS / "a.pkl").write_text("later")
    later = content(config.STORE), content(config.MODELS)
    for _ in range(200):
        raw = bytearray(good)
        raw[rng.randrange(len(raw))] ^= 1 << rng.randrange(8)
        file.write_bytes(raw)
        bad = backup.verify(file)
        try:
            moved = backup.restore(file, tell=lambda _: None)
        except backup.BackupError:
            refused += 1
            assert bad and (content(config.STORE), content(config.MODELS)) == later
            continue
        assert not bad and (content(config.STORE), content(config.MODELS)) == whole
        for name, old in moved.items():
            shutil.rmtree(dict(store=config.STORE, models=config.MODELS)[name])
            old.rename(dict(store=config.STORE, models=config.MODELS)[name])
    assert refused > 100 and not list(config.LOCAL.glob(".*new*"))  # the rest hit the dates and other notes of the ZIP
    assert backup.main(["restore", str(house / "nothing.zip")]) == 1 and backup.main(["verify", str(house / "nothing.zip")]) == 1


def test_a_failure_halfway_puts_everything_back(house, monkeypatch):
    file = backup.create(tell=lambda _: None)
    before, real, count = (content(config.STORE), content(config.MODELS)), Path.rename, []

    def fails(self, target):
        count.append(1)
        if len(count) == 4:  # the store has changed places already, the models have not
            raise PermissionError("in use")
        return real(self, target)
    monkeypatch.setattr(Path, "rename", fails)
    with pytest.raises(PermissionError):
        backup.restore(file, tell=lambda _: None)
    monkeypatch.setattr(Path, "rename", real)
    assert (content(config.STORE), content(config.MODELS)) == before


def test_a_server_runs_on_a_restored_store(tmp_path, monkeypatch):
    """The whole way: back up a working store, lose it, restore it, and get the same answers."""
    for part, name in (("LOCAL", "local"), ("STORE", "local/store"), ("RAW", "local/raw"), ("MODELS", "models")):
        monkeypatch.setattr(config, part, tmp_path / name)
    shutil.copytree(synthetic_store(), config.STORE)
    shutil.copytree(ROOT / "models", config.MODELS)
    ask = lambda s: (s.get("/races/2026/3").json(), s.get("/races/2026/1/result").json(), s.get("/simulator/2026/4", lap=43, code="SAA").json())
    with Server(config.STORE, PITWALL_MODELS=str(config.MODELS)) as s:
        before = ask(s)
    file = backup.create(tell=lambda _: None)
    shutil.rmtree(config.STORE)
    shutil.rmtree(config.MODELS)
    backup.restore(file, tell=lambda _: None)
    with Server(config.STORE, PITWALL_MODELS=str(config.MODELS)) as s:
        assert ask(s) == before


@pytest.mark.skipif(not ARCHIVE, reason="needs the private race data")
def test_the_real_store_survives_a_round_trip(tmp_path, monkeypatch):
    import duckdb
    source = config.STORE
    count = lambda path: {t: duckdb.connect(str(path), read_only=True).execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for (t,) in duckdb.connect(str(path), read_only=True).execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    monkeypatch.setattr(config, "LOCAL", tmp_path)
    file = backup.create(tell=lambda _: None)
    monkeypatch.setattr(config, "STORE", tmp_path / "store")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    backup.restore(file, tell=lambda _: None)
    copy = tmp_path / "copy.duckdb"  # a second name, so that it does not share the handle of the server under test
    shutil.copy(tmp_path / "store" / "pitwall.duckdb", copy)
    shutil.copy(source / "pitwall.duckdb", tmp_path / "source.duckdb")
    assert count(copy) == count(tmp_path / "source.duckdb") and content(tmp_path / "store").keys() == content(source).keys()


# ---------------------------------------------------------------- drift
def races(n, rng, shift=0., cars=20):
    """Each race has its own level, so its values resemble each other, as in real races."""
    return [dict(X=rng.normal(rng.normal(0, 1), 1, (30, cars, 1)) + shift, alive=np.ones((30, cars), bool)) for _ in range(n)]


def test_drift_is_seen_when_it_is_there_and_rarely_when_not():
    rng = np.random.default_rng(3)
    assert drift.compare(races(40, rng), races(20, rng, shift=2.5), ["x"])[0]["changed"]
    false = [drift.compare(races(30, rng), races(15, rng), ["x"], seed=i)[0] for i in range(20)]
    assert sum(r["changed"] for r in false) <= 2
    assert sum(r["psi"] > .1 for r in false) > 5  # the usual limit alone would raise the alarm again and again
    a = np.full((1, 10), .1)
    assert drift.psi(a, a)[0] == 0 and drift.psi(a, np.eye(10)[:1])[0] > 1


def test_the_score_watch_reports_a_turn():
    model = [dict(round=i, race="r", nll=.5 if i < 10 else 1.5) for i in range(1, 17)]
    rule = [dict(round=i, race="r", nll=1.) for i in range(1, 17)]
    f = drift.follow(model, rule)
    assert f["rounds_worse_than_the_rule_over_six_races"] == [13, 14, 15, 16] and f["by_race"][4]["last_six"] is None and f["difference"]["races"] == 16


def test_the_published_drift_report_fits_the_published_scores():
    r, race = (json.loads((config.REPORTS / f"{n}.json").read_text()) for n in ("drift_v7", "race_model"))
    for y in ("2025", "2026"):
        assert r["scores"][y]["model"] == round(race["tests"][y][race["chosen"]]["nll"], 4) and r["scores"][y]["races"] == race["races"][y]
    assert next(x for x in r["inputs"]["2026"] if x["feature"] == "field")["changed"]  # 22 cars. The model never saw such a grid in training


# ---------------------------------------------------------------- this computer
def test_a_process_is_known_by_number_and_start():
    me = system.process_start(os.getpid())
    assert me and system.process_start(os.getpid()) == me and system.process_start(2 ** 22 + 5) is None
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])  # noqa: S603 - our own Python
    began = system.process_start(child.pid)
    assert began and began != me
    child.kill()
    child.wait()
    assert system.process_start(child.pid) != began
    assert system.own_memory() > 1e6 and system.memory()[0] >= system.memory()[1] > 0


@posix
def test_the_graphics_card_is_read_from_the_driver(tmp_path, monkeypatch):
    tool = tmp_path / "nvidia-smi"
    tool.write_text('#!/bin/sh\nif [ -z "$1" ]; then echo "| NVIDIA-SMI 581.29  Driver Version: 581.29  CUDA Version: 13.2 |"; else echo "NVIDIA GeForce RTX 4060 Laptop GPU, 581.29, 8188 MiB, 7900 MiB"; fi\n')
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert system.gpus() == [dict(name="NVIDIA GeForce RTX 4060 Laptop GPU", driver="581.29", memory="8188 MiB", free="7900 MiB", cuda="13.2")]
    tool.write_text("#!/bin/sh\necho broken driver\nexit 9\n")
    assert system.gpus() == []


def test_the_system_check_gives_advice_in_two_languages():
    good = dict(system="Windows-11", cpu="x", memory_gb=16., memory_free_gb=8., disk_free_gb=50., folder="C:\\Pitwall", python="3.13.1", bits=64, python_ok=True, venv=True, inside_venv=True, packages={"torch": "2"}, missing=[], gpus=[], torch=dict(version="2", cuda=None, ready=False),
                data=dict(raw_mb=1., races=True, races_mb=1., history=True, forecasts_current=True, models=["a"], backups=0), port=8765, port_owner="free")
    assert system.advice(good) == [] and "No problem found" in system.show(good)
    for change, level, word in ((dict(python_ok=False, python="3.10.1"), "stop", "3.10.1"), (dict(disk_free_gb=1., venv=False), "stop", "4 GB"), (dict(missing=["duckdb"]), "warn", "duckdb"), (dict(port_owner="other"), "warn", "8765"),
                                (dict(gpus=[dict(name="RTX", driver="1", cuda="13", memory="8")]), "note", "NVIDIA"), (dict(folder="C:\\Users\\a\\OneDrive\\Pitwall"), "warn", "OneDrive"), (dict(data=good["data"] | dict(races=False)), "note", "timing")):
        tips = system.advice(good | change)
        assert len(tips) == 1 and tips[0][0] == level and word in tips[0][2] and tips[0][1] != tips[0][2], change
        assert tips[0][1] in system.show(good | change)


# ---------------------------------------------------------------- the launcher, for real
@pytest.fixture(scope="module")
def home(tmp_path_factory):
    """A copy of the project in an awkward folder, with its own .venv that borrows the installed packages."""
    folder = tmp_path_factory.mktemp("place") / "Pit duvarı & ĞÜŞİÖÇ (1)"
    for name in ("pitwall", "models", "reports", "research", "scripts", "data", "web/dist"):
        shutil.copytree(ROOT / name, folder / name, ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("pyproject.toml", "Dashboard.html", *re.findall(r'<script src="([^"/]+)"', (ROOT / "Dashboard.html").read_text(encoding="utf8"))):
        shutil.copy(ROOT / f, folder / f)
    shutil.copytree(synthetic_store(), folder / "local" / "store")
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(folder / ".venv")], check=True, timeout=120)  # noqa: S603 - our own Python
    site = next((folder / ".venv").rglob("site-packages"))
    (site / "borrowed.pth").write_text("\n".join(p for p in sys.path if "packages" in p), encoding="utf8")
    return folder


def launch(home, *args, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("PITWALL_")}
    return subprocess.Popen([str(launcher_python(home)), "-m", "pitwall.launcher", *args], cwd=home, env=clean | dict(PYTHONUTF8="1", PYTHONWARNINGS="ignore") | env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf8", start_new_session=True)  # noqa: S603 - our own launcher


def launcher_python(home):
    return home / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ends(p, seconds=60):
    text = p.communicate(timeout=seconds)[0]
    return p.returncode, text


def until(p, words, seconds=60):
    text, end = "", time.monotonic() + seconds
    while words not in text:
        line = p.stdout.readline()
        text += line
        assert line and time.monotonic() < end, text
    return text


def test_start_and_stop_in_an_awkward_folder(home):
    port = free_port()
    first = launch(home, "start", "--no-browser", PITWALL_PORT=str(port))
    text = until(first, "Pitwall is open")
    assert f"127.0.0.1:{port}" in text and "Pitwall açık" in text and system.health(port)["races"] == 5
    note = json.loads((home / "local" / "run" / "server.json").read_text())
    assert note["port"] == port and system.process_start(note["pid"]) == note["started"]
    code, text = ends(launch(home, "start", "--no-browser", PITWALL_PORT=str(port)))
    assert code == 0 and "already open" in text
    code, text = ends(launch(home, "update"))
    assert code == 2 and "Close it with STOP.cmd first" in text and "Önce STOP.cmd" in text  # nothing may change the files of an open app
    code, text = ends(launch(home, "stop"))
    assert code == 0 and "Pitwall was closed" in text
    code, text = ends(first)
    assert code == 0 and "Pitwall has closed" in text and system.process_start(note["pid"]) != note["started"]
    assert not list((home / "local" / "run").glob("*")) and system.port_owner(port) == "free"
    log = [json.loads(line) for line in (home / "local" / "logs" / "server.log").read_text(encoding="utf8").splitlines()]
    assert any(x["message"] == "asked to stop" for x in log) and log[-1]["message"].startswith("Finished server process")  # it ended by itself


def test_start_takes_another_port_when_the_first_is_used(home):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        taken = s.getsockname()[1]
        p = launch(home, "start", "--no-browser", PITWALL_PORT=str(taken))
        text = until(p, "Pitwall is open")
        assert f"Port {taken} is in use" in text and f"http://127.0.0.1:{taken}/" not in text
        assert ends(launch(home, "stop"))[0] == 0 and ends(p)[0] == 0


@posix
def test_ctrl_c_ends_the_server_cleanly(home):
    p = launch(home, "start", "--no-browser", PITWALL_PORT=str(free_port()))
    until(p, "Pitwall is open")
    note = json.loads((home / "local" / "run" / "server.json").read_text())
    os.killpg(p.pid, signal.SIGINT)
    code, text = ends(p)
    assert code == 0 and "Pitwall has closed" in text and system.process_start(note["pid"]) != note["started"] and "Traceback" not in text


def test_a_server_that_cannot_start_says_where_to_look(home):
    store = home / "local" / "store"
    store.rename(home / "local" / "away")
    try:
        code, text = ends(launch(home, "start", "--no-browser", PITWALL_PORT=str(free_port())))
    finally:
        (home / "local" / "away").rename(store)
    assert code == 1 and "Pitwall did not start" in text and "server.log" in text and "Database missing" in (home / "local" / "logs" / "server.log").read_text(encoding="utf8")


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """The launcher in this process, with its files in a temporary folder."""
    monkeypatch.setattr(launcher, "RUN", tmp_path / "run")
    monkeypatch.setattr(launcher, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(launcher, "NOTE", tmp_path / "run" / "server.json")
    launcher.RUN.mkdir()
    return tmp_path


def bystander():
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])  # noqa: S603 - our own Python


def test_stop_never_touches_another_program(desk, capsys):
    """A note left over from a crash can carry a number that now belongs to something else."""
    other = bystander()
    try:
        for note in (dict(pid=other.pid, started="long ago", port=1, ident="0" * 16), dict(pid=other.pid, started=None, port=1, ident="0" * 16), dict(pid=other.pid, started=system.process_start(other.pid), port=1, ident="../../x"), dict(pid="x"), [], "text"):
            launcher.NOTE.write_text(json.dumps(note))
            assert launcher.main(["stop"]) == 0 and "Nothing was closed" in capsys.readouterr().out, note
            assert other.poll() is None and not launcher.NOTE.exists()
        assert launcher.main(["stop"]) == 0 and other.poll() is None
    finally:
        other.kill()
        other.wait()


def test_a_server_that_hangs_is_ended_after_a_while(desk, monkeypatch, capsys):
    monkeypatch.setattr(launcher, "POLITE", .5)
    hung, other = bystander(), bystander()  # neither looks at the stop file
    try:
        launcher.NOTE.write_text(json.dumps(dict(pid=hung.pid, started=system.process_start(hung.pid), port=1, ident="a" * 16)))
        assert launcher.main(["stop"]) == 0 and "does not react" in capsys.readouterr().out
        assert hung.wait(5) is not None and other.poll() is None and not list(launcher.RUN.glob("*"))
    finally:
        for p in (hung, other):
            p.kill()
            p.wait()


def test_a_task_runs_only_once_at_a_time(desk):
    with launcher.alone("setup"):
        with pytest.raises(launcher.Halt, match="another window"), launcher.alone("setup"):
            pass
    lock = launcher.RUN / "setup.lock"
    assert not lock.exists()
    lock.write_text(json.dumps([os.getpid(), "an earlier process"]))  # left by a crash
    with launcher.alone("setup"):
        pass


def test_setup_goes_on_where_it_stopped(desk, monkeypatch, capsys):
    """The steps are recorded instead of run. The first try fails in the middle, the second skips what is done."""
    done, fail = [], ["pitwall.history"]
    store = desk / "store"
    monkeypatch.setattr(launcher, "STORE", store)
    monkeypatch.setattr(launcher, "RAW", desk / "raw")
    monkeypatch.setattr(launcher, "ROOT", desk)
    monkeypatch.setattr(launcher.system, "venv_python", lambda: desk / ".venv" / "python")
    monkeypatch.setattr(launcher.system, "PYTHONS", (sys.version_info[:2],))  # the container runs a newer Python than setup accepts
    monkeypatch.setattr(launcher, "works", Path.exists)
    monkeypatch.setattr(launcher, "forecasts_current", lambda: True)
    monkeypatch.setattr(launcher, "tables_current", lambda: True)
    (desk / "pyproject.toml").write_text("x")
    (desk / "raw" / "open").mkdir(parents=True)

    def must(args, tr, en):
        name = args[args.index("-m") + 1] + (" " + args[args.index("-m") + 2] if "pip" in args or "venv" in args else "")
        done.append(name)
        if name in fail:
            raise launcher.Halt(tr, en)
        if name.startswith("venv"):
            (desk / ".venv").mkdir()
            (desk / ".venv" / "python").touch()
        if name == "pitwall.etl":
            store.mkdir()
            (store / "pitwall.duckdb").touch()
        if name == "pitwall.history":
            (store / "history.duckdb").touch()
            (store / "history").mkdir(exist_ok=True)
            (store / "history" / "features-x.parquet").touch()
    monkeypatch.setattr(launcher, "must", must)
    assert launcher.main(["setup"]) == 1 and "could not be downloaded" in capsys.readouterr().out
    assert done == ["venv --clear", "pip install", "pip install", "pitwall.etl", "pitwall.publish", "pitwall.history"]
    done.clear()
    fail.clear()
    assert launcher.main(["setup"]) == 0 and "Ready. Double-click START.cmd" in capsys.readouterr().out
    assert done == ["pitwall.history", "pytest"]
    done.clear()
    assert launcher.main(["setup", "--no-tests"]) == 0 and done == []
    assert launcher.main(["setup", "gpu", "--no-tests"]) == 0 and done == ["pip install"] * 3


def test_tasks_need_setup_and_keep_a_log(desk, monkeypatch, capsys):
    monkeypatch.setattr(launcher.system, "venv_python", lambda: desk / "nothing")
    for task in set(launcher.TASKS) - {"setup", "stop", "check"}:
        assert launcher.main([task]) == 2, task
        text = capsys.readouterr().out
        assert "Run SETUP.cmd first." in text and "Önce SETUP.cmd" in text
    assert launcher.main([]) == 2 and launcher.main(["rm"]) == 2
    launcher.LOGS.mkdir(exist_ok=True)
    (launcher.LOGS / "notes.log").write_text("mine")
    for i in range(40):
        (launcher.LOGS / f"start-20200101-0000{i:02}.log").touch()
    launcher.main(["stop"])
    logs = sorted(f.name for f in launcher.LOGS.iterdir())
    assert len(logs) == launcher.KEEP_LOGS + 1 and "notes.log" in logs  # other files in the folder stay
    assert "Nothing was closed" in (launcher.LOGS / next(n for n in logs if n.startswith("stop-"))).read_text(encoding="utf8")


def test_questions_and_exit_codes_pass_through(home):
    """The data tasks ask before a download. The question must reach the reader, and the answer the program."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)  # a shell that starts the tests in the background turns Ctrl+C off for all programs below it
    module = home / "pitwall" / "train.py"
    keep = module.read_bytes() if module.exists() else None
    module.write_text("import sys\nprint('Eğitim', flush=True)\nx = input('Continue? ')\nprint('got', x)\nsys.exit(7 if x == 'evet' else 0)\n", encoding="utf8")
    try:
        p = launch(home, "train")
        text = ""
        while "Continue? " not in text:  # shown before the line ends
            text += p.stdout.read(1)
        p.stdin.write("evet\n")
        p.stdin.flush()
        code, rest = ends(p)
        assert code == 7 and "got evet" in rest and "Eğitim" in text and "exit code 7" in rest and "çıkış kodu 7" in rest
        if os.name != "nt":
            p = launch(home, "train")
            until(p, "Eğitim")
            os.killpg(p.pid, signal.SIGINT)
            code, rest = ends(p)
            assert code == 130 and "Run it again to go on" in rest and "Yeniden çalıştırınca" in rest
    finally:
        signal.signal(signal.SIGINT, before)
        module.unlink()
        if keep:
            module.write_bytes(keep)


def test_the_ways_a_download_can_end_are_explained(desk, monkeypatch, capsys):
    monkeypatch.setattr(launcher, "python", lambda: "python")
    for code, words in ((0, ""), (1, "exit code 1"), (2, "No download was started"), (3, "Run it again to go on")):
        monkeypatch.setattr(launcher, "run", lambda args, code=code: code)
        assert launcher.main(["update"]) == code
        text = capsys.readouterr().out
        assert words in text and ("problem" in text) == (code == 1)


def test_backup_and_check_through_the_launcher(home):
    code, text = ends(launch(home, "backup"))
    assert code == 0 and "checked" in text
    file = next((home / "local" / "backups").glob("*.zip"))
    code, text = ends(launch(home, "backup", "restore", str(file)))
    assert code == 0 and "restored" in text and (home / "local" / "store" / "pitwall.duckdb").exists()
    code, text = ends(launch(home, "check"), 200)
    fits = sys.version_info[:2] in system.PYTHONS  # the container runs a newer Python, and there the check has to say so
    assert code == (0 if fits else 1) and ("does not fit" in text) != fits and "Python" in text and "GPU" in text and str(home) in text


# ---------------------------------------------------------------- the command files, read and not run
COMMANDS = ("SETUP", "START", "RACE_DAY", "STOP", "SYSTEM_CHECK", "UPDATE_DATA", "DOWNLOAD_TELEMETRY", "VERIFY_DATA", "NEXT_RACE", "TRAIN_MODELS", "RUN_TESTS", "RUN_ENDURANCE_TESTS", "RUN_BENCHMARKS", "BACKUP", "EXPORT_RELEASE")


def test_every_command_file_is_a_thin_wrapper():
    for name in (*COMMANDS, "COLLECT"):
        raw = (ROOT / f"{name}.cmd").read_bytes()
        assert raw.count(b"\r\n") == raw.count(b"\n") and raw.endswith(b"\r\n") and raw.isascii(), name
        lines = raw.decode("ascii").split("\r\n")
        task = re.fullmatch(r'call "%~dp0scripts\\pitwall\.cmd" ([a-z]+) %\*', lines[2])
        assert lines[0] == "@echo off" and lines[1].startswith("rem ") and lines[3:] == ["exit /b %errorlevel%", ""], name
        assert launcher.TASKS[task[1]][1] == ("UPDATE_DATA" if name == "COLLECT" else name)
    assert {cmd for _, cmd in launcher.TASKS.values()} == set(COMMANDS)


def test_no_command_file_can_do_harm():
    for f in [*ROOT.glob("*.cmd"), ROOT / "scripts" / "pitwall.cmd"]:
        text = f.read_text(encoding="ascii")
        assert not re.search(r"taskkill|runas|net session|\bdel\b|\berase\b|\brmdir\b|\brd\b|\bformat\b|reg add|setx|bypass|-verb|curl|bitsadmin", text, re.I), f.name
        for line in text.splitlines():
            for use in re.finditer(r"%~dp0", line):
                assert line[:use.start()].count('"') % 2 == 1, (f.name, line)  # always inside quotes, or a space in the path breaks it


def flow(works, launcher_code, clicked=False, no_pause=False, venv=True, folder=True):
    """Follow scripts/pitwall.cmd line by line. This checks its logic, and that it was read right. It is not Windows."""
    lines = (ROOT / "scripts" / "pitwall.cmd").read_text(encoding="ascii").splitlines()
    labels = {line[1:].strip(): i for i, line in enumerate(lines) if line.startswith(":")}
    env, level, ran, paused, i = {}, 0, [], False, 0
    if no_pause:
        env["PITWALL_NO_PAUSE"] = "1"
    for _ in range(200):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith(("rem ", ":", "@echo", "setlocal", "echo ")):
            continue
        cmdline = 'C:\\Windows\\system32\\cmd.exe /c ""C:\\Pit wall\\START.cmd" "' if clicked else '"C:\\Windows\\system32\\cmd.exe"'
        line = line.replace("%errorlevel%", str(level)).replace("%CODE%", env.get("CODE", ""))
        if m := re.fullmatch(r"if (not )?(-?\d+)==(\d+) (.+)", line):
            if (m[2] == m[3]) == bool(m[1]):
                continue
            line = m[4]
        elif m := re.fullmatch(r'if not exist "\.venv\\Scripts\\python\.exe" (.+)', line):
            if venv:
                continue
            line = m[1]
        elif m := re.fullmatch(r"if defined PITWALL_NO_PAUSE (.+)", line):
            if "PITWALL_NO_PAUSE" not in env:
                continue
            line = m[1]
        elif m := re.fullmatch(r'if "!LINE:\.cmd=!"=="!LINE!" (.+)', line):
            if ".cmd" in env["LINE"].lower():
                continue
            line = m[1]
        if m := re.fullmatch(r'set "(\w+)=(.*)"', line):
            env[m[1]] = m[2].replace("!cmdcmdline!", cmdline)
        elif m := re.fullmatch(r"goto (\w+)", line):
            i = labels[m[1]]
        elif m := re.fullmatch(r"exit /b (-?\d+)", line):
            return int(m[1]), ran, paused
        elif line == "pause":
            paused = True
        elif line == 'cd /d "%~dp0.."':
            level = 0 if folder else 1
        elif m := re.fullmatch(r'(".venv\\Scripts\\python.exe"|py -3\.1[23]|python) (-c ".*" >nul 2>&1|-m pitwall\.launcher %\*)', line):
            level = (0 if works.get(m[1].strip('"'), False) else 9009) if m[2].startswith("-c") else launcher_code
            if m[2].startswith("-m"):
                ran.append(m[1].strip('"'))
        else:
            pytest.fail(f"a line this test does not know: {line}")
    pytest.fail("the command file never ends")


def test_the_flow_of_the_shared_command_file():
    own, new, old, plain = ".venv\\Scripts\\python.exe", "py -3.13", "py -3.12", "python"
    assert flow({own: True, new: True}, 0) == (0, [own], False)
    assert flow({new: True, old: True}, 0) == (0, [new], False)  # a .venv that does not start is passed over
    assert flow({old: True}, 0, venv=False) == (0, [old], False) and flow({plain: True}, 3, venv=False) == (3, [plain], False)
    assert flow({}, 0) == (1, [], False)  # no Python at all
    assert flow({own: True}, 0, folder=False) == (1, [], False)
    for code in (0, 1, 2, 130, -1073741510):  # the last one is what Windows gives when a window is closed
        assert flow({own: True}, code, clicked=True) == (code, [own], True) and flow({own: True}, code, clicked=True, no_pause=True) == (code, [own], False)


@pytest.mark.skipif(not (ROOT / "pitwall" / "train.py").exists(), reason="the training module is not in this branch yet")
def test_the_modules_behind_the_data_and_training_files_know_their_options():
    for module, options in (("collector", ("--run", "--telemetry", "--verify")), ("train", ())):
        r = subprocess.run([sys.executable, "-m", f"pitwall.{module}", "--help"], cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)  # noqa: S603 - our own modules
        assert r.returncode == 0 and all(o in r.stdout for o in options), module


def test_an_older_data_folder_is_rebuilt_only_from_all_its_downloads(tmp_path, monkeypatch):
    from pitwall import etl
    store, raw = tmp_path / "store", tmp_path / "raw"
    store.mkdir()
    raw.mkdir()
    (store / "quality.json").write_text(json.dumps(dict(cached_responses=3)))
    monkeypatch.setattr(config, "STORE", store)
    for name, value in (("STORE", store), ("RAW", raw), ("LOCAL", tmp_path)):
        monkeypatch.setattr(etl, name, value)
    assert not config.tables_current()
    monkeypatch.setattr(etl.archive, "items", lambda _: iter([SimpleNamespace(record={"url": str(i)}) for i in range(2)]))
    assert "only 2 are here" in etl.outdated() and not (tmp_path / "backups").exists()
    monkeypatch.setattr(etl.archive, "items", lambda _: iter([SimpleNamespace(record={"url": str(i)}) for i in range(3)]))
    assert etl.outdated() is None and (tmp_path / "backups" / "store-of-an-older-version" / "quality.json").exists()
    (store / "quality.json").write_text(json.dumps(dict(version=config.BUILD)))
    assert config.tables_current()
