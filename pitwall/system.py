"""What this computer is and what is running on it. Standard library only, because SYSTEM_CHECK.cmd must work before anything is installed.

python -m pitwall.system [--json]
"""
import ctypes
import json
import os
import platform
import re
import shutil
import socket
import subprocess  # every call below has a fixed command and no shell  # nosec B404
import sys
import tomllib
import urllib.request
from importlib import metadata
from pathlib import Path
from typing import Any

from .config import LOCAL, MODELS, RAW, ROOT, STORE, forecasts_current

PORT = 8765
PYTHONS = ((3, 12), (3, 13))
NEED_GB = 4  # packages about 1 GB, the same again while pip unpacks them, and room for data


# ---------------------------------------------------------------- processes and memory
def process_start(pid: int) -> str | None:
    """When a process began, as text to compare, or None if it is not running. Numbers of ended processes are used again, the pair of number and start is not."""
    if sys.platform == "win32":
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype, k.OpenProcess.argtypes = wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4)
        k.GetExitCodeProcess.argtypes, k.CloseHandle.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)), (wintypes.HANDLE,)
        handle = k.OpenProcess(0x1000, False, pid)  # the right to ask, not to change
        if not handle:
            return None
        try:
            times, code = [wintypes.FILETIME() for _ in range(4)], wintypes.DWORD()
            alive = k.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == 259  # 259: still active
            if not alive or not k.GetProcessTimes(handle, *map(ctypes.byref, times)):
                return None
            return str((times[0].dwHighDateTime << 32) + times[0].dwLowDateTime)
        finally:
            k.CloseHandle(handle)
    if Path("/proc/self/stat").exists():
        try:
            fields = Path(f"/proc/{int(pid)}/stat").read_text().rpartition(")")[2].split()
        except OSError:
            return None
        return None if fields[0] in "ZX" else Path("/proc/sys/kernel/random/boot_id").read_text().strip() + ":" + fields[19]
    out = subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))], capture_output=True, text=True, check=False)  # noqa: S603, S607 - a number and nothing else  # nosec B603 B607
    return out.stdout.strip() or None


def own_memory() -> int:
    """Bytes of memory this process uses now."""
    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD), *[(n, ctypes.c_size_t) for n in ("peak", "now", "a", "b", "c", "d", "e", "f")]]
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
        c = Counters()
        c.cb = ctypes.sizeof(c)
        return int(c.now) if k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.cb) else 0
    try:
        return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except OSError:
        return 0


def memory() -> tuple[int, int]:
    """Total and free bytes of the computer, (0, 0) if unknown."""
    if sys.platform == "win32":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), *[(n, ctypes.c_ulonglong) for n in ("total", "free", "a", "b", "c", "d", "e")]]
        s = Status()
        s.length = ctypes.sizeof(s)
        return (int(s.total), int(s.free)) if ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(s)) else (0, 0)
    try:
        rows = dict(re.findall(r"^(\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M))
        return int(rows["MemTotal"]) * 1024, int(rows["MemAvailable"]) * 1024
    except (OSError, KeyError):
        return 0, 0


def peak_mb() -> int:
    """The most memory this process has held so far, in MB, or 0 if unknown."""
    if sys.platform == "win32":
        class Counters(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("faults", ctypes.c_ulong), *[(n, ctypes.c_size_t) for n in ("peak", "now", "a", "b", "c", "d", "e", "f")]]
        c, k = Counters(), ctypes.WinDLL("kernel32")
        c.size, k.GetCurrentProcess.restype = ctypes.sizeof(c), ctypes.c_void_p
        k.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        return int(c.peak) >> 20 if k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.size) else 0
    import resource
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1 << (20 if sys.platform == "darwin" else 10)))


# ---------------------------------------------------------------- hardware
def cpu() -> str:
    try:
        if sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                name = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        else:
            found = re.search(r"^model name\s*:\s*(.+)$", Path("/proc/cpuinfo").read_text(), re.M)
            name = found[1] if found else platform.processor()
    except OSError:
        name = platform.processor()
    return f"{name or 'unknown'}, {os.cpu_count()} threads"


def gpus() -> list[dict[str, str]]:
    """NVIDIA cards as the driver reports them. Empty without a card or driver."""
    tool = shutil.which("nvidia-smi")
    if not tool:
        return []
    ask = lambda *a: subprocess.run([tool, *a], capture_output=True, text=True, timeout=30, check=False).stdout  # noqa: S603 - fixed arguments  # nosec B603
    try:
        cuda = re.search(r"CUDA (?:UMD )?Version:\s*([\d.]+)", ask())
        rows = [r.split(", ") for r in ask("--query-gpu=name,driver_version,memory.total,memory.free", "--format=csv,noheader").splitlines() if r.count(", ") == 3]
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [dict(name=r[0], driver=r[1], memory=r[2], free=r[3], cuda=cuda[1] if cuda else "unknown") for r in rows]


def venv_python() -> Path:
    return ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def torch_build(python: str) -> dict[str, Any] | None:
    code = "import json, torch; print(json.dumps(dict(version=torch.__version__, cuda=torch.version.cuda, ready=torch.cuda.is_available())))"
    try:
        r = subprocess.run([python, "-c", code], capture_output=True, text=True, timeout=180, check=False)  # noqa: S603 - our own Python and code  # nosec B603
        return dict(json.loads(r.stdout.splitlines()[-1])) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        return None


# ---------------------------------------------------------------- packages, data, ports
def packages() -> tuple[dict[str, str], list[str]]:
    """Versions of the required packages in this Python, and the names that are missing."""
    needs = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]["dependencies"]
    have, missing = {}, []
    for name in (re.split(r"[<>=!~\[; ]", n, maxsplit=1)[0] for n in needs):
        try:
            have[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            missing.append(name)
    return have, missing


def health(port: int, timeout: float = 3) -> dict[str, Any] | None:
    """What a Pitwall server on this computer says about itself, or None. Asked directly: a proxy set in Windows must not see it."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{int(port)}/api/v1/health", timeout=timeout) as r:
            answer = json.load(r)
            return answer if isinstance(answer, dict) and "forecasts_current" in answer else None
    except (OSError, ValueError):
        return None


def port_owner(port: int = PORT) -> str:
    """free, pitwall or other."""
    if health(port):
        return "pitwall"
    with socket.socket() as s:
        if sys.platform != "win32":  # a port that was just closed counts as free. On Windows this flag would mean something else
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return "free"
        except OSError:
            return "other"


def size_mb(path: Path) -> float:
    files = [path] if path.is_file() else [f for f in path.rglob("*") if f.is_file()] if path.exists() else []
    return round(sum(f.stat().st_size for f in files) / 1e6, 1)


def data() -> dict[str, Any]:
    models = [f.name for f in sorted(MODELS.glob("*.pkl"))] if MODELS.exists() else []
    return dict(raw_mb=size_mb(RAW), races=(STORE / "pitwall.duckdb").exists(), races_mb=size_mb(STORE / "pitwall.duckdb"), history=(STORE / "history.duckdb").exists(),
                forecasts_current=forecasts_current(), models=models, backups=len(list((LOCAL / "backups").glob("*.zip"))) if LOCAL.exists() else 0)


# ---------------------------------------------------------------- the report
def report() -> dict[str, Any]:
    total, free = memory()
    disk = shutil.disk_usage(ROOT)
    inside = sys.prefix != sys.base_prefix
    here = venv_python() if venv_python().exists() else Path(sys.executable)
    have, missing = packages()
    return dict(system=platform.platform(), machine=platform.machine(), cpu=cpu(), memory_gb=round(total / 1e9, 1), memory_free_gb=round(free / 1e9, 1), disk_free_gb=round(disk.free / 1e9, 1), folder=str(ROOT),
                python=platform.python_version(), bits=64 if sys.maxsize > 2 ** 32 else 32, python_ok=sys.version_info[:2] in PYTHONS and sys.maxsize > 2 ** 32, venv=venv_python().exists(), inside_venv=inside,
                packages=have, missing=missing, gpus=gpus(), torch=torch_build(str(here)) if "torch" in have else None, data=data(), port=PORT, port_owner=port_owner())


def advice(r: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(level, Turkish, English) for everything that needs attention. Levels: stop, warn, note."""
    out = []
    add = lambda level, tr, en: out.append((level, tr, en))
    if not r["python_ok"]:
        add("stop", f"Python {r['python']} uygun değil. 64 bit Python 3.12 veya 3.13 kurun: python.org", f"Python {r['python']} does not fit. Install 64-bit Python 3.12 or 3.13 from python.org")
    if r["disk_free_gb"] < NEED_GB and not r["venv"]:
        add("stop", f"Diskte {r['disk_free_gb']} GB boş. Kurulum için {NEED_GB} GB gerekir.", f"{r['disk_free_gb']} GB of disk space is free. Setup needs {NEED_GB} GB.")
    if 0 < r["memory_gb"] < 6:
        add("warn", f"Bellek {r['memory_gb']} GB. Uygulama açılır, model eğitimi yavaş olabilir.", f"{r['memory_gb']} GB of memory. The app opens, training may be slow.")
    if r["missing"]:
        add("warn", f"Eksik paketler: {', '.join(r['missing'])}. SETUP.cmd dosyasını çalıştırın.", f"Missing packages: {', '.join(r['missing'])}. Run SETUP.cmd.")
    if not r["data"]["races"]:
        add("note", "Yarış zaman verisi yok. Yarış sayfaları kapalı, diğer sayfalar çalışır.", "No race timing data. The race pages stay closed, all other pages work.")
    elif not r["data"]["forecasts_current"]:
        add("warn", "Kayıtlı tahminler eski. SETUP.cmd onları yeniler.", "The stored forecasts are old. SETUP.cmd renews them.")
    if not r["data"]["history"]:
        add("note", "1950'den beri sonuçlar henüz indirilmedi. SETUP.cmd indirir.", "The results since 1950 are not downloaded yet. SETUP.cmd does that.")
    if r["port_owner"] == "pitwall":
        add("note", f"Pitwall şu anda açık: http://127.0.0.1:{r['port']}/", f"Pitwall is open now: http://127.0.0.1:{r['port']}/")
    elif r["port_owner"] == "other":
        add("warn", f"{r['port']} numaralı port başka bir programda. START.cmd boş bir port seçer.", f"Port {r['port']} is used by another program. START.cmd picks a free one.")
    if r["gpus"] and r["torch"] and not r["torch"]["ready"]:
        add("note", "NVIDIA ekran kartı var, ama kurulu PyTorch yalnızca işlemciyi kullanıyor. Kurulum kılavuzunda GPU bölümüne bakın.", "There is an NVIDIA card, but the installed PyTorch only uses the processor. See the GPU part of the installation guide.")
    if sys.platform == "win32" and len(r["folder"]) > 90:
        add("warn", "Klasör yolu çok uzun. Projeyi C:\\Pitwall gibi kısa bir yere taşıyın.", "The folder path is very long. Move the project to a short place such as C:\\Pitwall.")
    if "onedrive" in r["folder"].lower():
        add("warn", "Klasör OneDrive içinde. Eşitleme kurulumu yavaşlatır ve veri dosyalarını kilitleyebilir.", "The folder is inside OneDrive. Syncing slows setup down and can lock data files.")
    return out


def show(r: dict[str, Any]) -> str:
    d, t = r["data"], r["torch"]
    rows = [("Sistem / System", r["system"]), ("İşlemci / CPU", r["cpu"]), ("Bellek / Memory", f"{r['memory_gb']} GB, {r['memory_free_gb']} GB boş / free"), ("Disk", f"{r['disk_free_gb']} GB boş / free"), ("Klasör / Folder", r["folder"]),
            ("Python", f"{r['python']}, {r['bits']} bit" + (", .venv" if r["inside_venv"] else "")),
            ("Paketler / Packages", f"{len(r['packages'])} kurulu / installed, {len(r['missing'])} eksik / missing"),
            *([("GPU", f"{g['name']}, driver {g['driver']}, CUDA {g['cuda']}, {g['memory']}") for g in r["gpus"]] or [("GPU", "NVIDIA kartı bulunamadı / no NVIDIA card found")]),
            ("PyTorch", f"{t['version']}, GPU {'hazır / ready' if t['ready'] else 'yok / no'}" if t else "kurulu değil / not installed"),
            ("Yarış verisi / Race data", f"{d['races_mb']} MB" if d["races"] else "yok / none"), ("Ham veri / Raw data", f"{d['raw_mb']} MB"), ("Tarih / History", "var / yes" if d["history"] else "yok / none"),
            ("Modeller / Models", str(len(d["models"]))), ("Yedekler / Backups", str(d["backups"])),
            (f"Port {r['port']}", dict(free="boş / free", pitwall="Pitwall açık / Pitwall is open", other="dolu / in use")[r["port_owner"]])]
    width = max(len(a) for a, _ in rows)
    marks = dict(stop="[X]", warn="[!]", note="[i]")
    tips = [line for level, tr, en in advice(r) for line in (f"{marks[level]} {tr}", f"    {en}")]
    return "\n".join([*(f"{a:<{width}}  {b}" for a, b in rows), "", *(tips or ["[ok] Sorun bulunmadı. / No problem found."])])


def main(argv: list[str]) -> int:
    r = report()
    print(json.dumps(r, indent=1, ensure_ascii=False) if "--json" in argv else show(r))
    return int(any(level == "stop" for level, _, _ in advice(r)))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
