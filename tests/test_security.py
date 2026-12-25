"""What must stay closed: other hosts and pages, files, the database, model files, archives and the published repository."""
import ast
import json
import pickle
import re
import stat
import subprocess
import zipfile

import httpx
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from real_server import ARCHIVE, Server, synthetic_store

from pitwall import api, backup, checks, config, live, ops, registry
from pitwall.config import ROOT

LOCAL = "http://127.0.0.1:8765"


@pytest.fixture(scope="module")
def served():
    with Server(synthetic_store()) as s:
        yield s


@pytest.fixture(scope="module")
def web():
    with TestClient(api.app, base_url=LOCAL) as c:
        yield c


def tracked():
    """The published files: what Git tracks, or in an unpacked release what its list names. Not what Python or a test left beside them."""
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=False).stdout.split("\0")  # noqa: S607
    if not any(names) and (ROOT / "RELEASE_MANIFEST.json").exists():
        names = list(json.loads((ROOT / "RELEASE_MANIFEST.json").read_text(encoding="utf8"))["files"])
    files = [ROOT / f for f in names if f] or [f for f in ROOT.rglob("*") if f.is_file() and not {".venv", "node_modules", "local", ".git", "release", "__pycache__"} & set(f.relative_to(ROOT).parts)]
    return [f for f in files if f.is_file()]


# ---------------------------------------------------------------- who may ask
@pytest.mark.parametrize(("headers", "status"), [
    ({}, 200), (dict(host="localhost:8765"), 200), (dict(host="[::1]:8765"), 200),
    (dict(host="evil.example"), 403), (dict(host="127.0.0.1.evil.example"), 403), (dict(host="evil.example:8765"), 403), (dict(host=""), 403),
    (dict(origin=LOCAL), 200), (dict(origin="http://evil.example"), 403), (dict(origin="null"), 403), (dict(origin="http://127.0.0.1:3000"), 403), (dict(origin="http://127.0.0.1:8765.evil.example"), 403),
    ({"sec-fetch-site": "same-origin"}, 200), ({"sec-fetch-site": "cross-site", "sec-fetch-mode": "no-cors"}, 403), ({"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate"}, 200)])
def test_only_our_own_pages_may_ask(web, headers, status):
    r = web.get("/api/v1/circuit", headers=headers)
    assert r.status_code == status, headers
    if status == 403:
        assert r.json()["detail"] in ("Host not allowed", "Origin not allowed")


def test_a_websocket_has_the_same_guard_as_a_page(web, monkeypatch):
    """Browsers let any page open a WebSocket to this computer, so the server has to look at who asks."""
    from starlette.testclient import WebSocketDenialResponse
    race = dict(season=2026, round=1, race="x", circuit="x", timeline=dict(scheduled=0), codes=[], entrants=[])
    monkeypatch.setattr(checks, "timed_seasons", lambda: (2023, 2026))
    monkeypatch.setattr(live, "script", lambda s, r: (race, [dict(seq=0, messages=[])], ["{}"], [0.]))
    for headers in (dict(origin="http://evil.example"), dict(origin="null"), dict(host="evil.example"), dict(origin="http://127.0.0.1:3000"), {"sec-fetch-site": "cross-site", "sec-fetch-mode": "websocket"}):
        with pytest.raises(WebSocketDenialResponse) as e, web.websocket_connect("/api/v1/live/2026/1", headers={"host": "127.0.0.1:8765"} | headers):
            pass
        assert e.value.status_code == 403, headers
    with web.websocket_connect("/api/v1/live/2026/1", headers=dict(host="127.0.0.1:8765", origin=LOCAL)) as ws:
        assert ws.receive_json()["type"] == "snapshot"


def test_no_page_of_another_origin_can_read_an_answer(web):
    for r in (web.get("/api/v1/circuit"), web.options("/api/v1/engineering/lap", headers={"origin": "http://evil.example", "access-control-request-method": "POST"}), web.options("/api/v1/engineering/lap", headers={"origin": LOCAL, "access-control-request-method": "POST"})):
        assert not [h for h in r.headers if h.startswith("access-control-")]
    assert web.options("/api/v1/engineering/lap").status_code == 405


def test_every_answer_has_the_safe_headers(web):
    for path in ("/", "/api/v1/circuit", "/api/v1/nothing", "/demo/Dashboard.html", "/nothing", "/metrics", "/api/openapi.json", "/api/docs"):
        h = web.get(path).headers
        policy = h["content-security-policy"]
        assert "frame-ancestors 'none'" in policy and "base-uri 'none'" in policy and "unsafe-eval" not in policy, path
        assert "'unsafe-inline'" not in policy.split("script-src")[-1].split(";")[0] and "*" not in policy, path
        assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"] == "no-referrer" and h["cross-origin-resource-policy"] == "same-origin" and len(h["x-request-id"]) == 8, path
        assert "server" not in h or "uvicorn" not in h["server"]


def test_the_documentation_page_pins_foreign_code(web):
    page = web.get("/api/docs")
    tags = re.findall(r"<(?:script|link)[^>]+https?://[^>]+>", page.text)
    assert len(tags) == 2 and all(re.search(r"@\d+\.\d+\.\d+/", t) and re.search(r'integrity="sha384-[A-Za-z0-9+/=]{64}"', t) and "crossorigin" in t for t in tags)
    assert "default-src 'none'" in page.headers["content-security-policy"]
    for f in (ROOT / "web" / "dist").rglob("*.html"):  # the app itself loads nothing from elsewhere
        assert not re.search(r'(src|href)="(https?:)?//', f.read_text(encoding="utf8"))


def test_large_bodies_are_refused(served):
    big = b'{"era": "' + b"2" * ops.MAX_BODY + b'"}'
    r = served.http.post("/api/v1/engineering/lap", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json() == {"detail": "The request body is too large."}

    def drip():  # without a length in front, the bytes are counted as they come
        for _ in range(ops.MAX_BODY // 1000 + 5):
            yield b"2" * 1000
    assert served.http.post("/api/v1/engineering/lap", content=drip(), headers={"Content-Type": "application/json"}).status_code == 413
    with pytest.raises((httpx.TransportError, AssertionError)):  # a header without end: the server answers 400 or closes the line
        assert served.http.get("/api/v1/circuit", headers={"x": "y" * 3_000_000}).status_code == 200
    assert served.get("/circuit").status_code == 200


# ---------------------------------------------------------------- files and database
@pytest.mark.parametrize("path", ["/demo/collect.py", "/demo/../collect.py", "/demo/%2e%2e/pyproject.toml", "/demo/local/store/quality.json", "/../pyproject.toml", "/%2e%2e/%2e%2e/pyproject.toml", "/..%2f..%2fpyproject.toml", "/assets/..%5c..%5cpyproject.toml",
                                  "/%2e%2e%5cpyproject.toml", "//etc/passwd", "/C:/Windows/win.ini", "/.env", "/index.html%00.js", "/api/v1/cfd/wing/..%2f..%2fcases", "/api/v1/circuit/shape/..%2f..%2fconfig", "/api/v1/export/..%2fmanifest.csv?season=2026&rd=1"])
def test_no_path_reaches_another_file(served, path):
    r = served.http.get(path)
    assert r.status_code in (404, 422) and "[project]" not in r.text and "root:" not in r.text


def test_text_in_a_request_never_becomes_sql(served):
    before = served.get("/races").json()
    for evil in ("SAA' OR '1'='1", "SAA'; DROP TABLE laps; --", "SAA') UNION SELECT url FROM manifest --"):
        assert served.get("/races/2026/1/laps", codes=evil).status_code == 422 and served.get("/championship", season=2026, after=1, out=evil).status_code == 422
        assert served.get("/races/2026/1 OR 1=1").status_code == 422 and served.get("/history/drivers", q=evil).status_code in (200, 503)
    assert served.get("/races").json() == before


def test_the_database_handle_can_only_read_its_own_file(tmp_path, monkeypatch):
    """Even a query with a hole in it could not write, read other files, load code or loosen these rules."""
    import duckdb
    monkeypatch.setattr(api, "DB", synthetic_store() / "pitwall.duckdb")
    api.query("SELECT 1 a")
    outside = tmp_path / "secret.csv"
    outside.write_text("a\n1\n")
    for sql in (f"SELECT * FROM read_csv('{outside}')", f"COPY (SELECT 1) TO '{tmp_path / 'out.csv'}'", f"ATTACH '{tmp_path / 'other.db'}'", "CREATE TABLE x(i int)", "DELETE FROM laps", "DROP TABLE laps", "INSTALL httpfs", "LOAD httpfs", "SET enable_external_access = true", "SET lock_configuration = false", f"SELECT * FROM glob('{tmp_path}/*')"):
        with pytest.raises(duckdb.Error):
            api.query(sql)
    assert sorted(f.name for f in tmp_path.iterdir()) == ["secret.csv"]
    api.database.cache_clear()


def test_tables_in_exports_come_from_a_fixed_list(served):
    assert served.get("/export/manifest.csv", season=2026, rd=1).status_code == 422 and served.get("/export/laps.exe", season=2026, rd=1).status_code == 422


def test_exported_text_cannot_run_as_a_formula():
    f = api.no_formulas(pd.DataFrame(dict(message=['=HYPERLINK("http://x")', "+1", "-2", "@SUM(A1)", "\tx", "CAR 4 (NOR)", "", None], gap=[-1.5, 2, 3, 4, 5, 6, 7, 8.])))
    assert [str(v)[:1] for v in f.message[:5]] == ["'"] * 5 and f.message[5] == "CAR 4 (NOR)" and f.message[6] == "" and f.gap[0] == -1.5


# ---------------------------------------------------------------- model files
class Evil:
    """What an attacker would put into a pickle: a call that runs on opening."""
    def __init__(self, target):
        self.target = target

    def __reduce__(self):
        import os
        return os.system, (f"echo hacked > {self.target}",)


def by_hand(module, name, argument):
    return b"\x80\x04" + b"".join(b"\x8c" + bytes([len(t)]) + t.encode() for t in (module, name)) + b"\x93\x8c" + bytes([len(argument)]) + argument.encode() + b"\x85R."


@pytest.fixture
def models(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    config.MODELS.mkdir()
    return config.MODELS


def test_a_harmful_pickle_is_refused_even_with_the_right_checksum(models, tmp_path):
    """Whoever can swap a model file can often swap the list of checksums too. The list of allowed names is in the code."""
    target = tmp_path / "hacked"
    for raw in (pickle.dumps(Evil(target)), pickle.dumps(dict(models={"GRU": Evil(target)})), by_hand("builtins", "eval", f"open({str(target)!r}, 'w')"), by_hand("builtins", "exec", "1"), by_hand("subprocess", "Popen", "id"), by_hand("pitwall.etl", "build", "x"),
                by_hand("pitwall.predict", "json.codecs.open", str(target)), by_hand("collections", "namedtuple.__globals__", "x"), by_hand("numpy", "load", str(target)), by_hand("importlib", "import_module", "antigravity"), b"cos\nsystem\n(S'id'\ntR."):
        registry.write(models / "race_frozen.pkl", raw)
        registry.write(models / "SHA256SUMS", f"{registry.digest(raw)}  race_frozen.pkl\n".encode())
        with pytest.raises(pickle.UnpicklingError, match="not in the list SAFE"):
            config.load_model("race_frozen.pkl")
    assert not target.exists()


def test_a_model_of_an_unlisted_kind_cannot_be_saved(models):
    with pytest.raises(pickle.UnpicklingError, match="fractions.Fraction"):
        from fractions import Fraction
        config.save_model("odd.pkl", Fraction(1, 2))
    assert not (models / "odd.pkl").exists()


def test_a_huge_model_file_is_not_opened(monkeypatch):
    monkeypatch.setattr(config, "MAX_MODEL", 10)
    with pytest.raises(pickle.UnpicklingError, match="more than 10 bytes"):
        config.open_model(pickle.dumps(list(range(100))))


def test_the_shipped_models_open_and_nothing_else_opens_pickles():
    for f in (ROOT / "models").glob("*.pkl"):
        assert config.load_model(f.name) is not None
    users = [f.relative_to(ROOT).as_posix() for f in (ROOT / "pitwall").rglob("*.py") if re.search(r"pickle\.loads?\(|Unpickler|joblib|allow_pickle=True|weights_only=False", f.read_text(encoding="utf8"))]
    assert users == ["pitwall/config.py"]


# ---------------------------------------------------------------- archives
def zipped(path, names, listed=True, link=None):
    with zipfile.ZipFile(path, "w") as z:
        content = {n: b"x" for n in names}
        for n, body in content.items():
            i = zipfile.ZipInfo(n)
            if n == link:
                i.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(i, body)
        if listed:
            z.writestr(backup.LIST, json.dumps(dict(format=1, files={n: dict(sha256=registry.digest(b), bytes=len(b)) for n, b in content.items()})))
    return path


@pytest.mark.parametrize("name", ["../evil", "store/../../evil", "/etc/evil", "C:/evil", "store\\..\\evil", "store/./x", "store//x", "\\\\server\\x"])
def test_a_backup_cannot_write_outside_its_folder(tmp_path, monkeypatch, name):
    for part in ("LOCAL", "STORE", "MODELS", "RAW"):
        monkeypatch.setattr(config, part, tmp_path / "home" / part.lower())
    file = zipped(tmp_path / "b.zip", [name])
    if "\\" in name:  # zipfile turns the separators of this computer into slashes, so the bytes are changed by hand
        file.write_bytes(file.read_bytes().replace(name.replace("\\", "/").encode(), name.encode()))
    with pytest.raises(backup.BackupError, match="Unsafe|do not match"):
        backup.restore(file)
    assert not list(tmp_path.rglob("*evil*"))


def test_links_twins_foreign_folders_and_bombs_are_refused(tmp_path, monkeypatch):
    for part in ("LOCAL", "STORE", "MODELS", "RAW"):
        monkeypatch.setattr(config, part, tmp_path / "home" / part.lower())
    for names, link, text in ((["store/a"], "store/a", "Link"), (["store/a", "store/A"], None, "one name"), (["pitwall/api.py"], None, "do not match")):
        with pytest.raises(backup.BackupError, match=text):
            backup.restore(zipped(tmp_path / "b.zip", names, link=link))
    with pytest.raises(backup.BackupError, match="not a Pitwall backup"):
        backup.restore(zipped(tmp_path / "b.zip", ["store/a"], listed=False))
    monkeypatch.setattr(backup, "MOST_BYTES", 5)
    with pytest.raises(backup.BackupError, match="far larger"):
        backup.restore(zipped(tmp_path / "b.zip", ["store/a", "store/b"]))
    assert not list((tmp_path / "home").rglob("*"))


# ---------------------------------------------------------------- the code and the repository
def test_no_code_goes_through_a_shell_or_eval():
    """Of our own code only the V4 demo, which is kept unchanged, is left out."""
    bad = []
    for f in [*(ROOT / "pitwall").rglob("*.py"), *(ROOT / "scripts").glob("*.py")]:
        for node in ast.walk(ast.parse(f.read_text(encoding="utf8"))):
            if isinstance(node, ast.Call):
                name = ast.unparse(node.func)
                if name in ("eval", "exec", "os.system", "os.popen", "subprocess.getoutput", "yaml.load") or any(k.arg == "shell" and getattr(k.value, "value", None) is not False for k in node.keywords):
                    bad.append(f"{f.name}:{node.lineno} {name}")
    assert bad == []


SECRETS = re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{60,}|AKIA[0-9A-Z]{16}|xox[abpr]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9_-]{32,}|AIza[0-9A-Za-z_-]{35}|eyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}|(?i:password|passwd|api_?key|secret|token)\s*[:=]\s*[\"'][^\"'\s{}$<>]{12,}[\"']")


def test_no_secret_and_no_private_file_is_tracked():
    found = []
    for f in tracked():
        rel = f.relative_to(ROOT).as_posix()
        if re.search(r"(^|/)(local|node_modules|\.venv)/|(^|/)\.env$|\.(pem|key|pfx|duckdb)$|(^|/)id_(rsa|ed25519)", rel):
            found.append(rel)
        if f.stat().st_size < 3_000_000 and f.suffix not in (".png", ".pkl", ".npz", ".woff2", ".stl", ".parquet"):
            found += [f"{rel}: {m[0][:12]}..." for m in SECRETS.finditer(f.read_text(encoding="utf8", errors="ignore"))]
    assert found == []


def test_the_secret_scan_would_find_one():
    # Put together here, so that this file does not contain one itself.
    for text in ("ghp_" + "a" * 36, "AKIA" + "A" * 16, "-----BEGIN " + "PRIVATE KEY-----", "pass" + 'word = "correct-horse-battery"'):
        assert SECRETS.search(text), text


def test_workflows_are_pinned_and_have_few_rights():
    for f in (ROOT / ".github" / "workflows").glob("*.yml"):
        text = f.read_text(encoding="utf8")
        assert re.search(r"^permissions:", text, re.M), f.name
        for line in re.findall(r"uses:\s*(\S+)", text):
            assert re.search(r"@[0-9a-f]{40}$", line), (f.name, line)
        assert "pull_request_target" not in text and "secrets." not in text, f.name
    for image in re.findall(r"^FROM (\S+)", (ROOT / "Dockerfile").read_text(encoding="utf8"), re.M):
        assert "@sha256:" in image, image


def test_the_container_is_only_for_this_computer():
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf8")
    ports = re.findall(r'"([\d.:]+:\d+)"', text)
    assert ports and all(p.startswith("127.0.0.1:") for p in ports) and ":ro" in text and "privileged" not in text
    assert re.search(r"^USER (?!root)", (ROOT / "Dockerfile").read_text(encoding="utf8"), re.M)


@pytest.mark.skipif(not ARCHIVE, reason="needs the private race data")
def test_no_timing_table_is_tracked():
    """Lap times of the archive must not appear in a published file. Checked with two hundred random ones, written as in the tables."""
    from pitwall.etl import load
    laps = load("laps").dropna(subset=["lap_duration", "duration_sector_1", "duration_sector_2"])
    pick = laps.sample(200, random_state=1)
    marks = {f"{a}|{b}" for a, b in zip(pick.duration_sector_1, pick.duration_sector_2)}
    for f in tracked():
        if f.suffix in (".json", ".csv", ".jsonl") and f.stat().st_size < 30_000_000:
            numbers = re.findall(r"\d+\.\d{3}\b", f.read_text(encoding="utf8", errors="ignore"))
            assert not marks & {f"{float(a)}|{float(b)}" for a, b in zip(numbers, numbers[1:])}, f


def test_numbers_from_a_request_cannot_make_huge_arrays(served):
    """Every size in a calculation comes from the race, so a large number in a request is refused and not reserved."""
    for path, q in (("/simulator/2026/3", dict(lap=1, code="SAA", stops="9999")), ("/simulator/2026/3", dict(lap=10 ** 12, code="SAA")), ("/races/2026/3/explain", dict(lap=2, code="SAA", back=10 ** 15))):
        assert served.get(path, **q).status_code in (200, 404, 409, 422)
    assert served.get("/health").json()["memory_mb"] < 900
