"""A real Pitwall server in its own process, for tests that need sockets, files, memory or a restart. Not a test file."""
import atexit
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from functools import lru_cache
from pathlib import Path

import httpx

from pitwall.config import STORE

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = (STORE / "pitwall.duckdb").exists() and not (STORE / "SYNTHETIC.txt").exists()


@lru_cache(maxsize=1)
def synthetic_store():
    """Five made-up races of 90, 100, 150, 44 and 51 of 78 laps. It takes six seconds and serves every test of this run."""
    folder = Path(tempfile.mkdtemp(prefix="pitwall-synthetic-"))
    atexit.register(shutil.rmtree, folder, True)
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_synthetic.py"), str(folder)], cwd=ROOT, env=dict(os.environ, PITWALL_STORE=str(folder), PYTHONWARNINGS="ignore"), check=True, capture_output=True, timeout=300)  # noqa: S603 - our own script
    return folder


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, store, **env):
        self.port, self.local = free_port(), Path(tempfile.mkdtemp(prefix="pitwall-local-"))
        self.log = self.local / "server.log"
        with self.log.open("wb") as log:
            self.process = subprocess.Popen([sys.executable, "-m", "pitwall.api"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,  # noqa: S603 - our own server
                                            env=dict(os.environ, PITWALL_STORE=str(store), PITWALL_LOCAL=str(self.local), PITWALL_PORT=str(self.port), PYTHONWARNINGS="ignore", **env))
        self.http = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=120, trust_env=False)
        end = time.monotonic() + 60
        while True:
            try:
                self.http.get("/api/v1/health")
                return
            except httpx.TransportError:
                if self.process.poll() is not None or time.monotonic() > end:
                    self.close()
                    raise RuntimeError("the test server did not start: " + self.text()) from None
                time.sleep(.1)

    def get(self, path, **params):
        return self.http.get("/api/v1" + path, params=params)

    def text(self):
        return self.log.read_text(encoding="utf8", errors="replace")

    def close(self):
        self.http.close()
        self.process.terminate()
        try:
            self.process.wait(20)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
        shutil.rmtree(self.local, ignore_errors=True)
