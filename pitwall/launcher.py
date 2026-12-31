"""What the .cmd files do. Standard library only, because SETUP.cmd runs before anything is installed.

python -m pitwall.launcher TASK [options]        run it from the project folder. Without a task it lists them

Every task can be stopped with Ctrl+C and started again: finished steps are skipped. Exit codes: 0 done, 1 failed, 2 refused or wrong use, 3 stopped early, 130 stopped by the user.
"""
import codecs
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess  # every call below has a fixed command and no shell  # nosec B404
import sys
import tempfile
import time
import webbrowser
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from . import system
from .config import LOCAL, RAW, ROOT, STORE, forecasts_current, tables_current

RUN, LOGS = LOCAL / "run", LOCAL / "logs"
NOTE = RUN / "server.json"
KEEP_LOGS = 30
POLITE, FIRM = 15., 10.  # seconds for the server to end by itself, and after it was told to
CUDA = "https://download.pytorch.org/whl/cu132"  # the CUDA version of the PyTorch 2.16 packages. Chosen without a test on a real card, see the installation guide


class Halt(Exception):
    """Ends a task with a message in both languages."""
    def __init__(self, tr: str, en: str, code: int = 1):
        super().__init__(en)
        self.tr, self.en, self.code = tr, en, code


# ---------------------------------------------------------------- output and logs
class Log:
    file: IO[str] | None = None
    path: Path | None = None


def open_log(task: str) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    Log.path = LOGS / f"{task}-{datetime.now():%Y%m%d-%H%M%S}.log"
    Log.file = Log.path.open("w", encoding="utf8", newline="\n")
    ours = sorted(f for f in LOGS.glob("*.log") if re.fullmatch(r"[a-z]+-\d{8}-\d{6}\.log", f.name))
    for old in sorted(ours, key=lambda f: f.name.split("-", 1)[1])[:-KEEP_LOGS]:
        old.unlink(missing_ok=True)


def out(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()
    if Log.file:
        Log.file.write(text)
        Log.file.flush()


def say(tr: str, en: str, mark: str = "") -> None:
    pad = " " * len(mark)
    out(f"{mark}{tr}\n{pad}{en}\n")


def run(args: list[str], env: dict[str, str] | None = None) -> int:
    """Run a program, show what it prints at once, and keep a copy in the log. Questions work, because the keyboard stays connected."""
    out("> " + " ".join(Path(a).name if i == 0 else a for i, a in enumerate(args)) + "\n")
    p = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environment(env))  # noqa: S603 - our own commands, never through a shell  # nosec B603
    assert p.stdout
    decode = codecs.getincrementaldecoder("utf8")("replace")
    try:
        while block := os.read(p.stdout.fileno(), 4096):
            out(decode.decode(block))
        return p.wait()
    except KeyboardInterrupt:  # Ctrl+C reaches the program too. It gets time to finish the file it is writing
        try:
            p.wait(15)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            p.kill()
            p.wait()
        raise


def environment(more: dict[str, str] | None = None) -> dict[str, str]:
    return os.environ | {"PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"} | (more or {})


def must(args: list[str], tr: str, en: str) -> None:
    code = run(args)
    if code:
        raise Halt(f"{tr} (çıkış kodu {code})", f"{en} (exit code {code})")


# ---------------------------------------------------------------- shared checks
def python() -> str:
    """The project's own Python. Everything except SETUP and SYSTEM_CHECK needs it."""
    if not works(system.venv_python()):
        raise Halt("Önce SETUP.cmd dosyasını çalıştırın.", "Run SETUP.cmd first.", 2)
    return str(system.venv_python())


def works(file: Path) -> bool:
    """A copied or moved .venv still has its python.exe, but it does not start any more."""
    try:
        return file.exists() and subprocess.run([str(file), "-c", ""], capture_output=True, timeout=60, check=False).returncode == 0  # noqa: S603  # nosec B603
    except (OSError, subprocess.TimeoutExpired):
        return False


def server() -> dict[str, Any] | None:
    """The server that START began, or None. The note alone is not enough: the process must exist and have begun at the noted moment."""
    try:
        note = json.loads(NOTE.read_text(encoding="utf8"))
        ident = re.fullmatch(r"[0-9a-f]{16}", str(note["ident"]))
        return dict(note) if ident and note["started"] and system.process_start(int(note["pid"])) == note["started"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def closed() -> None:
    if server():
        raise Halt("Pitwall açık ve veri dosyalarını kullanıyor. Önce STOP.cmd ile kapatın, sonra yeniden deneyin.", "Pitwall is open and uses the data files. Close it with STOP.cmd first, then try again.", 2)


@contextmanager
def alone(task: str) -> Iterator[None]:
    """One at a time for tasks that write files, so a second double-click does no harm."""
    RUN.mkdir(parents=True, exist_ok=True)
    lock = RUN / f"{task}.lock"
    me = json.dumps([os.getpid(), system.process_start(os.getpid())])
    try:
        pid, started = json.loads(lock.read_text(encoding="utf8"))
        busy = system.process_start(int(pid)) == started
    except (OSError, ValueError, TypeError):
        busy = False
    if busy:
        raise Halt("Bu işlem başka bir pencerede zaten çalışıyor.", "This task is already running in another window.", 2)
    lock.write_text(me, encoding="utf8")
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


# ---------------------------------------------------------------- setup
def inside_zip(folder: Path, temp: Path) -> bool:
    """True if a file was opened from inside a ZIP. Windows and archive programs then unpack to a temporary folder and may empty it at any time."""
    f, t = folder.resolve(), temp.resolve()
    return f.is_relative_to(t) and any(re.search(r"\.(zip|7z|rar)|^7zO|^Rar\$", p, re.I) for p in f.relative_to(t).parts)


def fingerprint() -> str:
    return hashlib.sha256((ROOT / "pyproject.toml").read_bytes() + sys.version.encode()).hexdigest()[:16]


def install(gpu: bool) -> None:
    done = ROOT / ".venv" / "pitwall-setup.txt"
    if not works(system.venv_python()):
        say("Bu proje için ayrı bir Python ortamı hazırlanıyor (.venv).", "Creating a separate Python environment for this project (.venv).")
        must([sys.executable, "-m", "venv", "--clear", str(ROOT / ".venv")], "Python ortamı oluşturulamadı.", "The Python environment could not be created.")
    py = str(system.venv_python())
    broken = Path(sys.prefix).resolve() == (ROOT / ".venv").resolve() and bool(system.packages()[1])  # the mark is there, but packages were lost
    if done.exists() and done.read_text() == fingerprint() and not gpu and not broken:
        return say("Paketler zaten kurulu.", "The packages are already installed.")
    must([py, "-m", "pip", "install", "--upgrade", "pip"], "pip güncellenemedi. İnternet bağlantısını kontrol edin.", "pip could not be updated. Check the internet connection.")
    if gpu:
        say("PyTorch'un NVIDIA sürümü indiriliyor. Yaklaşık 3 GB.", "Downloading the NVIDIA build of PyTorch, about 3 GB.")
        must([py, "-m", "pip", "install", "--upgrade", "--force-reinstall", "--no-deps", "torch", "--index-url", CUDA], "NVIDIA sürümü kurulamadı. pytorch.org adresindeki komutu kullanın.", "The NVIDIA build could not be installed. Use the command shown on pytorch.org.")
    must([py, "-m", "pip", "install", "-e", ".[dev]"], "Paketler kurulamadı. Yeniden çalıştırınca kaldığı yerden devam eder.", "The packages could not be installed. Run it again to go on from here.")
    done.write_text(fingerprint())


def prepare_data() -> None:
    py, races, fail = str(system.venv_python()), STORE / "pitwall.duckdb", ("Veri hazırlanamadı.", "The data could not be prepared.")
    if not races.exists() and (RAW / "open").exists():
        must([py, "-m", "pitwall.etl"], *fail)
        must([py, "-m", "pitwall.publish"], *fail)
    elif races.exists():
        if not tables_current():  # a data folder of an earlier version. Its first tables are kept in local/backups
            must([py, "-m", "pitwall.etl", "--if-old"], *fail)
        if not forecasts_current():
            must([py, "-m", "pitwall.publish", "--if-old"], *fail)
    else:
        say("Yarış zaman verisi yok, bu yüzden yarış sayfaları kapalı kalır. Tarih, tahminler ve mühendislik sayfaları çalışır.", "No race timing data, so the race pages stay closed. History, forecasts and engineering work.")
        say("Eklemek için eski \"local\" klasörünüzü bu klasöre kopyalayın ve SETUP.cmd dosyasını yeniden çalıştırın.", "To add it, copy your earlier \"local\" folder into this folder and run SETUP.cmd again.")
    if not (STORE / "history.duckdb").exists():
        must([py, "-m", "pitwall.history", "--download"], "1950'den beri sonuçlar indirilemedi. İnternet bağlantısını kontrol edin.", "The results since 1950 could not be downloaded. Check the internet connection.")
    elif not list((STORE / "history").glob("features-*.parquet")):
        must([py, "-m", "pitwall.history", "--features"], *fail)


def setup(args: list[str]) -> int:
    if inside_zip(ROOT, Path(tempfile.gettempdir())):
        raise Halt("Bu pencere ZIP dosyasının içinden açıldı. Windows bu geçici klasörü kurulum sırasında silebilir. ZIP dosyasına sağ tıklayın, \"Tümünü ayıkla\" seçin ve SETUP.cmd dosyasını çıkan klasörden açın.",
                   "This was opened from inside the ZIP file. Windows may delete this temporary folder during setup. Right-click the ZIP, choose \"Extract all\" and open SETUP.cmd in the new folder.", 2)
    gpu, tests = "gpu" in args, "--no-tests" not in args
    steps = 4 if tests else 3
    if sys.version_info[:2] not in system.PYTHONS or sys.maxsize < 2 ** 32:
        raise Halt("64 bit Python 3.12 veya 3.13 gerekli: python.org", "64-bit Python 3.12 or 3.13 is needed: python.org")
    say("Bilgisayar kontrol ediliyor.", "Checking this computer.", f"[1/{steps}] ")
    free = shutil.disk_usage(ROOT).free / 1e9
    if free < system.NEED_GB and not system.venv_python().exists():
        raise Halt(f"Diskte {free:.1f} GB boş yer var, {system.NEED_GB} GB gerekli.", f"{free:.1f} GB of disk space is free, {system.NEED_GB} GB are needed.")
    cards = system.gpus()
    say(f"Python {sys.version.split()[0]}, {free:.0f} GB boş, ekran kartı: {cards[0]['name'] if cards else 'NVIDIA yok'}", f"Python {sys.version.split()[0]}, {free:.0f} GB free, graphics card: {cards[0]['name'] if cards else 'no NVIDIA card'}")
    if cards and not gpu:
        say("Model eğitimini ekran kartında yapmak isterseniz sonra şunu çalıştırın: SETUP.cmd gpu", "To train models on the graphics card, run this later: SETUP.cmd gpu")
    with alone("setup"):
        closed()
        say("Paketler kuruluyor, yaklaşık 1 GB. Birkaç dakika sürebilir.", "Installing packages, about 1 GB. This can take a few minutes.", f"[2/{steps}] ")
        install(gpu)
        say("Veri hazırlanıyor.", "Preparing the data.", f"[3/{steps}] ")
        prepare_data()
        if tests:
            say("Testler çalışıyor, birkaç dakika sürebilir.", "Running the tests. This can take a few minutes.", f"[4/{steps}] ")
            must([str(system.venv_python()), "-m", "pytest", "-q"], "Bazı testler başarısız oldu.", "Some tests failed.")
    say("Hazır. START.cmd dosyasına çift tıklayın.", "Ready. Double-click START.cmd.")
    return 0


# ---------------------------------------------------------------- start and stop
def start(args: list[str], page: str = "") -> int:
    py, browse = python(), "--no-browser" not in args
    if Path(sys.prefix).resolve() == (ROOT / ".venv").resolve() and (missing := system.packages()[1]):
        raise Halt(f"Kurulum yarım kalmış, eksik paketler: {', '.join(missing)}. SETUP.cmd dosyasını yeniden çalıştırın.", f"Setup is incomplete. Missing packages: {', '.join(missing)}. Run SETUP.cmd again.", 2)
    show = lambda port: webbrowser.open(f"http://127.0.0.1:{port}/{page}") if browse else None
    now = server()
    if now:
        say(f"Pitwall zaten açık: http://127.0.0.1:{now['port']}/", f"Pitwall is already open: http://127.0.0.1:{now['port']}/")
        show(now["port"])
        return 0
    first = int(os.getenv("PITWALL_PORT", str(system.PORT)))
    port = next((p for p in range(first, first + 20) if system.port_owner(p) == "free"), None)
    if port is None:
        raise Halt(f"{first} ile {first + 19} arasında boş port yok.", f"No free port between {first} and {first + 19}.")
    if port != first:
        say(f"{first} numaralı port kullanımda, {port} seçildi.", f"Port {first} is in use, so {port} was chosen.")
    say("Pitwall açılıyor.", "Pitwall is starting.")
    log = LOGS / "server.log"
    p = subprocess.Popen([py, "-m", "pitwall.api"], cwd=ROOT, env=environment(dict(PITWALL_PORT=str(port), PITWALL_NOTE="1", PITWALL_LOG_FILE=str(log))))  # noqa: S603 - our own server  # nosec B603
    try:
        end = time.monotonic() + 90
        while not system.health(port, 2):
            if p.poll() is not None or time.monotonic() > end:
                p.terminate()
                raise Halt(f"Pitwall açılamadı. Ayrıntılar: {log}", f"Pitwall did not start. Details: {log}")
            time.sleep(.3)
        say(f"Pitwall açık: http://127.0.0.1:{port}/", f"Pitwall is open: http://127.0.0.1:{port}/")
        say("Kapatmak için bu pencereyi kapatın veya STOP.cmd dosyasını çalıştırın.", "To close it, close this window or run STOP.cmd.")
        show(port)
        p.wait()
    except KeyboardInterrupt:
        try:
            p.wait(10)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            p.terminate()
            p.wait()
    say("Pitwall kapandı.", "Pitwall has closed.")
    return 0


def raceday(args: list[str]) -> int:
    """START, with the page Live in front. The page says whether the live feed is ready, and plays a recording for practice."""
    return start(args, "#live")


def stop(args: list[str]) -> int:
    now = server()
    if not now:
        NOTE.unlink(missing_ok=True)  # left over from a crash or a restart of the computer
        say("START.cmd ile açılmış bir Pitwall yok. Hiçbir program kapatılmadı.", "No Pitwall opened by START.cmd is running. Nothing was closed.")
        return 0
    gone = lambda seconds: wait_until(lambda: system.process_start(now["pid"]) != now["started"], seconds)
    (RUN / f"stop-{now['ident']}").touch()  # the server looks for this file, finishes its answers and ends by itself
    if not gone(POLITE):
        say("Pitwall yanıt vermiyor, kapatılıyor.", "Pitwall does not react, so it is being ended.")
        if server() == now:  # checked again just before, so that no other program can be hit
            os.kill(now["pid"], signal.SIGTERM)
        if not gone(FIRM):
            raise Halt("Pitwall kapatılamadı.", "Pitwall could not be closed.")
    for f in (NOTE, RUN / f"stop-{now['ident']}"):
        f.unlink(missing_ok=True)
    say("Pitwall kapatıldı.", "Pitwall was closed.")
    return 0


def wait_until(done: Callable[[], bool], seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            return False
        time.sleep(.1)
    return True


# ---------------------------------------------------------------- the short tasks
def check(args: list[str]) -> int:
    say("Bilgisayar kontrol ediliyor, birkaç saniye sürer.", "Checking this computer. This takes a few seconds.")
    if works(system.venv_python()) and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        return run([str(system.venv_python()), "-m", "pitwall.system", *args])  # the packages live there
    r = system.report()
    out(system.show(r) + "\n")
    return int(any(level == "stop" for level, _, _ in system.advice(r)))


def module(name: str, *flags: str, writes: bool = False) -> Callable[[list[str]], int]:
    """A task that is one Python module of this project. `writes`: it changes the data files, so the server has to be closed."""
    def task(args: list[str]) -> int:
        py = python()
        if not (ROOT / "pitwall" / f"{name}.py").exists():
            raise Halt(f"Bu sürümde pitwall/{name}.py yok.", f"This version has no pitwall/{name}.py.", 2)
        if writes:
            closed()
        return run([py, "-m", f"pitwall.{name}", *flags, *args])
    return task


def collect(flag: str) -> Callable[[list[str]], int]:
    """The collector shows the size, asks, and says with its exit code how it ended: 0 done, 1 failed, 2 not agreed, 3 stopped early."""
    def task(args: list[str]) -> int:
        code = module("collector", flag, writes=True)(args)
        if code == 2:
            say("İndirme başlatılmadı, hiçbir şey değişmedi.", "No download was started and nothing was changed.")
        if code == 3:
            say("Erken durdu. İndirilenler saklandı. Yeniden çalıştırınca devam eder.", "Stopped early. What was downloaded is kept. Run it again to go on.")
        return code
    return task


def update(args: list[str]) -> int:
    """Lap times from the collector, then the results since 1950. The second part is one small file and only read when there is a newer one."""
    code = collect("--run")(args)
    if code == 0 and "--plan" not in args:
        if run([python(), "-m", "pitwall.history", "--newest"]):
            say("1950'den beri sonuçlar yenilenemedi. Eski veriler duruyor, her şey çalışmaya devam eder.", "The results since 1950 could not be renewed. The stored ones are kept and everything goes on working.", "i")
    return code


def nextrace(args: list[str]) -> int:
    """What is publicly known about the next race. It writes only local/next, so Pitwall may stay open."""
    with alone("next"):
        code = module("weekend")(args)
    if code == 1:
        say("Bazı kaynaklar okunamadı. Önceki bilgiler saklandı. Biraz sonra yeniden çalıştırın.", "Some sources could not be read. What they said earlier is kept. Run it again a little later.")
    return code


def train(args: list[str]) -> int:
    """Goes on with an interrupted training. --fresh begins again. The result is an experiment in local/train, the dashboard keeps its own model."""
    if "--fresh" in args or {"--check", "--benchmark"} & set(args):
        more = [a for a in args if a != "--fresh"]
    else:
        more = ["--resume", *args]
    with alone("train"):
        return module("train")(more)


def bench(args: list[str]) -> int:
    codes = [script("load_test.py")(args)]
    if (ROOT / "pitwall" / "train.py").exists():
        say("Şimdi işlemci ve varsa ekran kartı ölçülüyor.", "Now measuring the processor and, if there is one, the graphics card.")
        codes.append(module("train", "--benchmark")([]))
    return int(any(codes))


def test(args: list[str]) -> int:
    py = python()
    codes = [run([py, "-m", "pytest", "-q", *args]), run([py, "-m", "unittest", "-q"])]
    npm = shutil.which("npm")
    if npm and (ROOT / "web" / "node_modules").exists():
        codes.append(subprocess.run([npm, "test"], cwd=ROOT / "web", check=False).returncode)  # noqa: S603 - npm of this computer, fixed argument  # nosec B603
    else:
        say("Sayfa testleri atlandı: Node.js veya web/node_modules yok.", "The page tests were skipped: Node.js or web/node_modules is missing.")
    return finish(codes)


def endurance(args: list[str]) -> int:
    py = python()
    say("44 ile 150 tur arası yarışlar uçtan uca sınanıyor.", "Testing races from 44 to 150 laps from end to end.")
    return finish([run([py, "-m", "pytest", "-q", "tests/test_endurance.py", *args]), run([py, "-m", "pytest", "-q", "tests/test_backend.py", "-k", "stream"])])


def finish(codes: list[int]) -> int:
    bad = sum(c not in (0, 5) for c in codes)  # 5: pytest found nothing to run
    say("Tüm testler geçti." if not bad else f"{bad} test grubu başarısız oldu.", "All tests passed." if not bad else f"{bad} groups of tests failed.")
    return int(bool(bad))


def script(name: str) -> Callable[[list[str]], int]:
    return lambda args: run([python(), str(Path("scripts") / name), *args])


def backup(args: list[str]) -> int:
    if args[:1] == ["restore"]:
        closed()
    return run([python(), "-m", "pitwall.backup", *(args if args[:1] in (["restore"], ["verify"]) else ["create", *args])])


TASKS: dict[str, tuple[Callable[[list[str]], int], str]] = dict(
    setup=(setup, "SETUP"), start=(start, "START"), raceday=(raceday, "RACE_DAY"), stop=(stop, "STOP"), check=(check, "SYSTEM_CHECK"),
    update=(update, "UPDATE_DATA"), telemetry=(collect("--telemetry"), "DOWNLOAD_TELEMETRY"), verify=(module("collector", "--verify"), "VERIFY_DATA"),
    next=(nextrace, "NEXT_RACE"), train=(train, "TRAIN_MODELS"), test=(test, "RUN_TESTS"), endurance=(endurance, "RUN_ENDURANCE_TESTS"), bench=(bench, "RUN_BENCHMARKS"),
    backup=(backup, "BACKUP"), release=(script("make_release.py"), "EXPORT_RELEASE"))


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if not argv or argv[0] not in TASKS:
        print(__doc__)
        print("\n".join(f"  {name:10} {cmd}.cmd" for name, (_, cmd) in TASKS.items()))
        return 2
    task = argv[0]
    open_log(task)
    try:
        code = TASKS[task][0](argv[1:])
        if code not in (0, 2, 3) and Log.path:  # those two were explained already
            say(f"Bitti, ama sorun var (çıkış kodu {code}). Kayıt: {Log.path}", f"Finished with a problem (exit code {code}). Log: {Log.path}")
        return code
    except Halt as e:
        say(e.tr, e.en, "[!] ")
        if e.code == 1:
            say(f"Yardım isterken bu dosyayı gönderin: {Log.path}", f"When asking for help, send this file: {Log.path}")
        return e.code
    except KeyboardInterrupt:
        say("Durduruldu. Yeniden çalıştırınca kaldığı yerden devam eder.", "Stopped. Run it again to go on from here.")
        return 130
    finally:
        if Log.file:
            Log.file.close()
            Log.file = None


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
