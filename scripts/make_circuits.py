"""Build pitwall/circuits.json from a checkout of github.com/bacinger/f1-circuits. The checkout is only read, never run.

git clone https://github.com/bacinger/f1-circuits FOLDER
python scripts/make_circuits.py FOLDER          needs the history data: python -m pitwall.history --download
"""
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pitwall import history  # noqa: E402
from pitwall.circuit import FILE, length  # noqa: E402

STEP = 12.  # metres between points
# Pitwall id: (outline file, F1DB circuit id)
MAP = dict(albert_park=("au-1953", "melbourne"), americas=("us-2012", "austin"), bahrain=("bh-2002", "bahrain"), baku=("az-2016", "baku"), catalunya=("es-1991", "catalunya"), hungaroring=("hu-1986", "hungaroring"),
           imola=("it-1953", "imola"), interlagos=("br-1940", "interlagos"), jeddah=("sa-2021", "jeddah"), losail=("qa-2004", "lusail"), madring=("es-2026", "madring"), marina_bay=("sg-2008", "marina-bay"),
           miami=("us-2022", "miami"), monaco=("mc-1929", "monaco"), monza=("it-1922", "monza"), red_bull_ring=("at-1969", "spielberg"), rodriguez=("mx-1962", "mexico-city"), sepang=("my-1999", "sepang"),
           shanghai=("cn-2004", "shanghai"), silverstone=("gb-1948", "silverstone"), spa=("be-1925", "spa-francorchamps"), suzuka=("jp-1962", "suzuka"), vegas=("us-2023", "las-vegas"),
           villeneuve=("ca-1978", "montreal"), yas_marina=("ae-2009", "yas-marina"), zandvoort=("nl-1948", "zandvoort"))

# The outline of Monaco begins in the corner at Casino Square, which is not the line. It is started at the point nearest to F1DB's position for the circuit instead.
MOVED = {"monaco"}


def metres(c, box=None):
    """Longitude and latitude to metres east and north of the middle of the box (the points themselves by default), on the WGS84 ellipsoid. Good to centimetres over a few kilometres."""
    box = c if box is None else box
    lon, lat = (box.min(0) + box.max(0)) / 2
    a = math.radians(lat)
    return np.c_[(c[:, 0] - lon) * (111412.84 * math.cos(a) - 93.5 * math.cos(3 * a) + .118 * math.cos(5 * a)), (c[:, 1] - lat) * (111132.92 - 559.82 * math.cos(2 * a) + 1.175 * math.cos(4 * a))]


def even(p, shift=0., step=STEP):
    """Points at equal distances along the closed outline, starting `shift` metres after its first point."""
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    at = np.linspace(0, s[-1], round(s[-1] / step) + 1)[:-1]
    at = (at + shift) % s[-1]
    return np.interp(at, s, p[:, 0]), np.interp(at, s, p[:, 1]), float(s[-1])


def beside(p, q):
    """How far a published point q lies from the outline, and how far along it, counted from the first point."""
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    at = np.arange(0, s[-1], 1.)
    d = np.hypot(np.interp(at, s, p[:, 0]) - q[0], np.interp(at, s, p[:, 1]) - q[1])
    i = int(d.argmin())
    return float(d[i]), float(at[i] if at[i] < s[-1] / 2 else at[i] - s[-1])


def main(folder):
    commit = subprocess.run(["git", "-C", folder, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    races, places = history.table("races"), history.table("circuits").set_index("id")
    races = races[races.year >= 2023].sort_values(["year", "round"])
    out = {}
    for name, (file, f1db) in MAP.items():
        f = json.loads((Path(folder) / "circuits" / f"{file}.geojson").read_text(encoding="utf8"))["features"][0]
        c = np.array(f["geometry"]["coordinates"], float)
        if f["geometry"]["type"] != "LineString" or c.shape[1] != 2 or not np.isfinite(c).all() or (c[0] != c[-1]).any():
            raise ValueError(f"{file}: not a closed line")
        p = metres(c)
        x, y, source = even(p)
        turn = "anticlockwise" if np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y) > 0 else "clockwise"
        held = races[races.circuit_id == f1db]
        official = []
        for r in held.itertuples():
            if not official or official[-1][1] != round(1000 * r.course_length):
                official.append([int(r.year), round(1000 * r.course_length)])
        listed = {d.lower().replace("_", "") for d in held.direction}
        if len(listed) != 1:
            raise ValueError(f"{name}: F1DB lists more than one direction")
        # F1DB decides the direction of travel. The source's first point stays first.
        flip = listed != {turn}
        p = p[::-1] if flip else p
        # F1DB gives one position per circuit without saying what it marks. Several sit on the start line, so agreement is a hint and no more.
        off, along = beside(p, metres(np.array([[places.longitude[f1db], places.latitude[f1db]]]), c)[0])
        moved = round(along) if name in MOVED else 0
        x, y, source = even(p, moved)
        near = round(math.hypot(off, along)) if off < 65 and abs(along) < 100 else None
        out[name] = dict(name=str(f["properties"]["Name"]), file=file, direction=listed.pop(), reversed=flip, line=dict(moved_m=moved, off_m=round(off) if moved else None, f1db_m=near), length_m=round(source, 1), official_m=official, x=x.round(1).tolist(), y=y.round(1).tolist())
        print(f"{name:14} {source:7.0f} m, official {official[-1][1]} m, {100 * (source / official[-1][1] - 1):+.2f}%, resampled {length(x, y) - source:+.1f} m, {len(x)} points{', reversed' if flip else ''}{f', line moved {moved} m' if moved else ''}{f', F1DB point {near} m from the line' if near is not None else ''}")
    source = dict(repository="https://github.com/bacinger/f1-circuits", commit=commit, licence="MIT", copyright="Copyright (c) 2019-2025 Tomislav Bacinger", notice="docs/licenses/f1-circuits.txt",
                  lengths="Official lengths and direction of travel: F1DB, CC BY 4.0", units="metres east (x) and north (y) of the middle of the circuit")
    FILE.write_text(json.dumps(dict(source=source, circuits=out), separators=(",", ":"), ensure_ascii=False).replace('},"', '},\n"') + "\n", encoding="utf8")
    print(f"{FILE}: {FILE.stat().st_size / 1000:.0f} kB")


if __name__ == "__main__":
    main(sys.argv[1])
