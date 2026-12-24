"""Build PITWALL-V6-FINAL.zip, its checksum and a file list from the committed files. Private data is never tracked, and this checks it.

python scripts/make_release.py [output folder]
"""
import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "PITWALL-V6-FINAL"
PRIVATE = re.compile(r"(^|/)(local|node_modules|\.venv|__pycache__)/|(^|/)\.env|\.duckdb$|\.(pem|key)$")


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()
    if git("status", "--porcelain"):
        sys.exit("Commit or remove your changes first")
    target = out / f"{NAME}.zip"
    git("archive", "--format=zip", f"--prefix={NAME}/", "-o", str(target.resolve()), "HEAD")
    with zipfile.ZipFile(target) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        bad = [i.filename for i in files if PRIVATE.search(i.filename)]
        if bad:
            target.unlink()
            sys.exit(f"Private files in the archive: {bad[:5]}")
        rows = [f"{hashlib.sha256(z.read(i)).hexdigest()}  {i.file_size:>9}  {i.filename}" for i in files]
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (out / f"{NAME}.sha256").write_text(f"{digest}  {NAME}.zip\n")
    (out / f"{NAME}-MANIFEST.txt").write_text(f"{NAME}\ncommit {git('rev-parse', 'HEAD')}\n{len(files)} files\n\nSHA-256, size in bytes, path\n" + "\n".join(rows) + "\n")
    print(f"{target}: {len(files)} files, {target.stat().st_size / 1e6:.1f} MB, sha256 {digest}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "release"))
