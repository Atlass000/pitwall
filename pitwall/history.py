"""World Championship history, 1950 onward, from F1DB (CC BY 4.0). Run: python -m pitwall.history [--download]"""
import argparse
import hashlib
import io
import json
import re
import urllib.request
import zipfile
from datetime import datetime, timezone

import duckdb
import numpy as np
import pandas as pd

from .config import LOCAL, STORE

VERSION = "v2026.23.0"  # change both lines together to take a newer release
SHA256 = "4507ecb6ccdaba59a65432bcf2645bee9473a5d7ee04e70295c420a57a353780"
URL = f"https://github.com/f1db/f1db/releases/download/{VERSION}/f1db-csv.zip"
ZIP = LOCAL / "f1db" / "f1db-csv.zip"
LATEST = "https://api.github.com/repos/f1db/f1db/releases/latest"
H = STORE / "history"
DB = STORE / "history.duckdb"
FILES = dict(races="races", results="races-race-results", qualifying="races-qualifying-results", sprint="races-sprint-race-results", sprint_qualifying="races-sprint-qualifying-results",
             pit_stops="races-pit-stops", fp1="races-free-practice-1-results", fp2="races-free-practice-2-results", fp3="races-free-practice-3-results", fastest="races-fastest-laps",
             driver_standings="seasons-driver-standings", constructor_standings="seasons-constructor-standings", round_standings="races-driver-standings",
             drivers="drivers", constructors="constructors", circuits="circuits", layouts="circuits-layouts", countries="countries")
ACCIDENT = r"accident|collision|spun|spin|puncture|crash|damage|debris|off track|stuck|injur"
PERSONAL = r"\bdriver|\bill\b|illness|illegal|unwell|withdr|disqual|not |fatal|safety|black flag|excluded|heat (exhaustion|stroke)|seat|visor|pain|physical"


def snake(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def retirement_kind(reason):
    """Accident, mechanical or other, from the free-text reason. Rules are listed above and in the docs."""
    if not isinstance(reason, str) or not reason:
        return None
    text = reason.lower()
    if re.search(ACCIDENT, text):
        return "accident"
    return "other" if re.search(PERSONAL, text) else "mechanical"


def download(path=ZIP):
    path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(URL, timeout=120) as r:  # noqa: S310  # nosec B310 - fixed https address, checksum verified
        body = r.read(60_000_000)
    if hashlib.sha256(body).hexdigest() != SHA256:
        raise ValueError("The F1DB download does not match its expected checksum")
    temp = path.with_suffix(".tmp")
    temp.write_bytes(body)
    temp.replace(path)


def fetch(url, most):
    if not url.startswith("https://"):
        raise ValueError("Only https addresses are read")
    with urllib.request.urlopen(url, timeout=120) as r:  # noqa: S310  # nosec B310 - https only, see above
        body = r.read(most + 1)
    if len(body) > most:
        raise ValueError("The answer is larger than expected")
    return body


def newest(path=ZIP):
    """Take the newest F1DB release, which a new season needs. GitHub states the checksum of the file. The new tables replace the old ones only when they hold at least the same races and pass the checks. Returns the release, or None if it is here already."""
    release = json.loads(fetch(LATEST, 2_000_000))
    number = lambda name: [int(v) for v in re.findall(r"\d+", str(name))]
    if (H / "report.json").exists() and number(release["tag_name"]) < number(version()):
        raise ValueError(f"The newest release is said to be {release['tag_name']}, which is older than the stored {version()}, so it is not used")
    file = next((a for a in release["assets"] if a["name"] == "f1db-csv.zip"), None)
    if not file or not str(file.get("digest")).startswith("sha256:") or not file["browser_download_url"].startswith("https://github.com/f1db/f1db/releases/download/"):
        raise ValueError("The newest F1DB release has no file with a checksum")
    digest = file["digest"].removeprefix("sha256:")
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return None
    body = fetch(file["browser_download_url"], 60_000_000)
    if hashlib.sha256(body).hexdigest() != digest:
        raise ValueError("The F1DB download does not match the checksum of its release")
    fresh = read(body)
    found = checks(fresh)
    if (H / "races.parquet").exists() and (gone := set(table("races").id) - set(fresh["races"].id)):
        raise ValueError(f"The new release lacks {len(gone)} races that are stored here, so it is not used")
    for name in ("results", "qualifying", "sprint"):  # a race can be listed while its result is missing
        if (H / f"{name}.parquet").exists() and (short := set(table(name).race_id) - set(fresh[name].race_id)):
            raise ValueError(f"The new release lacks the {name} of {len(short)} races that are stored here, so it is not used")
    if found["duplicate_results"] or any(m["year"] < fresh["races"].year.max() for m in found["mismatches"]):
        raise ValueError("The new release does not pass the checks of the totals, so it is not used")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(body)
    build(temp, file["browser_download_url"])
    temp.replace(path)
    return str(release["tag_name"])


def version():
    """The release that the stored tables come from."""
    file = H / "report.json"
    name = re.search(r"/(v\d[\w.]*)/", json.loads(file.read_text())["source"]) if file.exists() else None
    return name[1] if name else VERSION


def read(raw):
    out = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for name, file in FILES.items():
            with z.open(f"f1db-{file}.csv") as f:
                t = pd.read_csv(f, low_memory=False)
            t.columns = [snake(c) for c in t.columns]
            out[name] = t
    r = out["results"]
    r["kind"] = r.reason_retired.map(retirement_kind)
    r["classified"] = r.position_number.notna()
    r["started"] = ~r.position_text.isin(["DNS", "DNQ", "DNPQ", "DNP", "EX", "WD"])
    return out


def build(path=ZIP, source=URL):
    H.mkdir(parents=True, exist_ok=True)
    raw = path.read_bytes()
    out = read(raw)
    for name, t in out.items():
        for c in [c for c in t if pd.api.types.is_object_dtype(t[c]) or pd.api.types.is_string_dtype(t[c])]:
            t[c] = t[c].astype("string")
        t.to_parquet(H / f"{name}.parquet", compression="zstd", index=False)
    DB.unlink(missing_ok=True)
    with duckdb.connect(str(DB)) as con:
        for f in sorted(H.glob("*.parquet")):
            con.execute(f'CREATE TABLE "{f.stem}" AS SELECT * FROM read_parquet(?)', [str(f)])
    report = dict(built_utc=datetime.now(timezone.utc).isoformat(), source=source, licence="CC BY 4.0", sha256=hashlib.sha256(raw).hexdigest(), rows={k: len(v) for k, v in out.items()},
                  seasons=[int(out["results"].year.min()), int(out["results"].year.max())], checks=checks(out))
    (H / "report.json").write_text(json.dumps(report, indent=1))
    store_features()
    return report


def checks(t):
    """Season totals rebuilt from race and sprint points, against the official table (all scores counted from 1991)."""
    pts = pd.concat([t["results"][["year", "driver_id", "points"]], t["sprint"][["year", "driver_id", "points"]]]).groupby(["year", "driver_id"]).points.sum()
    official = t["driver_standings"].set_index(["year", "driver_id"]).points.fillna(0)
    gap = (official - pts.reindex(official.index).fillna(0))
    recent = gap[gap.index.get_level_values(0) >= 1991]
    wrong = recent[recent.abs() > .01]
    return dict(driver_seasons_checked=len(recent), mismatches=[dict(year=int(y), driver=d, official_minus_races=float(v)) for (y, d), v in wrong.items()],
                duplicate_results=int(t["results"].duplicated(["race_id", "driver_id", "driver_number", "constructor_id", "position_display_order"]).sum()),
                races=len(t["races"]), races_without_result=int((~t["races"].id.isin(t["results"].race_id)).sum()))


def table(name):
    return pd.read_parquet(H / f"{name}.parquet")


# -------------------------------------------------------------- pre-race features
FEATURES = ["log_grid", "grid", "front_row", "q_gap", "q_missing", "fp_gap", "fp_missing", "form", "team_form", "form_missing", "pace_form", "team_pace", "dnf_driver", "dnf_team",
            "circuit_form", "stickiness", "sticky_grid", "penalty", "points_share", "mate_grid"]


def best_gap(frame, columns):
    """Percent off the fastest car in the session, using each driver's best time."""
    best = frame[columns].min(axis=1)
    return pd.Series(100 * (best / best.groupby(frame.race_id).transform("min") - 1).to_numpy(), index=pd.MultiIndex.from_frame(frame[["race_id", "driver_id"]])).groupby(level=[0, 1]).min()


def prerace(first=1994):
    """One row per starter. Every value is known on the grid: earlier races, this weekend's practice and qualifying."""
    races = table("races").sort_values(["year", "round"])
    r = table("results")
    r = r[r.started & (r.year >= first - 6)].merge(races[["id", "circuit_id"]].rename(columns={"id": "race_id"}), on="race_id")
    r = r.drop_duplicates(["race_id", "driver_id"]).sort_values(["race_id", "position_display_order"]).reset_index(drop=True)
    n = r.groupby("race_id").driver_id.transform("size")
    r["finish"] = r.groupby("race_id").cumcount() + 1
    r["grid"] = r.grid_position_number.fillna(n).clip(upper=n).astype(float)
    r["score"] = 1 - (r.finish - 1) / (n - 1)
    q = table("qualifying")
    cols = [c for c in ("time_millis", "q1_millis", "q2_millis", "q3_millis") if c in q]
    key = pd.MultiIndex.from_frame(r[["race_id", "driver_id"]])
    r["q_gap"] = best_gap(q, cols).reindex(key).to_numpy()
    fp = pd.concat([table(f)[["race_id", "driver_id", "time_millis"]] for f in ("fp1", "fp2", "fp3")])
    r["fp_gap"] = best_gap(fp, ["time_millis"]).reindex(key).to_numpy()
    r["q_missing"], r["fp_missing"] = r.q_gap.isna() * 1., r.fp_gap.isna() * 1.
    worst = r.groupby("race_id").q_gap.transform("max").fillna(3)
    r["q_gap"] = r.q_gap.fillna(worst).clip(0, 7)
    r["fp_gap"] = r.fp_gap.fillna(r.q_gap).clip(0, 7)
    r["dnf"] = r.kind.isin(["accident", "mechanical"]).fillna(False).astype(float)
    r["mechanical"] = r.kind.eq("mechanical").fillna(False).astype(float)
    r["qpos"] = r.qualification_position_number.fillna(r.grid)
    r["penalty"] = (r.grid - r.qpos).clip(0, 20)
    out, state = [], dict(d={}, t={}, p={}, tp={}, fd={}, ft={}, c={}, stick={}, pts={})
    get = lambda k, key, size, default: float(np.mean(state[k][key][-size:])) if state[k].get(key) else default
    year = None
    for _, g in r.groupby("race_id", sort=True):  # race ids are chronological
        if g.year.iloc[0] != year:
            year, state["pts"] = g.year.iloc[0], {}
        cid = g.circuit_id.iloc[0]
        stick = np.mean((state["stick"].get(cid, []) + [.55] * 3)[:12]) if not state["stick"].get(cid) else (np.sum(state["stick"][cid][-6:]) + 3 * .55) / (len(state["stick"][cid][-6:]) + 3)
        top = max(state["pts"].values(), default=0) or 1
        rows = []
        for x in g.itertuples():
            team = get("t", x.constructor_id, 12, .4)
            tp = get("tp", x.constructor_id, 8, 2.5)
            rows.append((get("d", x.driver_id, 6, team), team, float(x.driver_id not in state["d"]), get("p", x.driver_id, 5, tp), tp, get("fd", x.driver_id, 15, .25), get("ft", x.constructor_id, 24, .25),
                         get("c", (x.driver_id, cid), 4, get("d", x.driver_id, 6, team)), stick, state["pts"].get(x.driver_id, 0) / top))
        f = pd.DataFrame(rows, index=g.index, columns=["form", "team_form", "form_missing", "pace_form", "team_pace", "dnf_driver", "dnf_team", "circuit_form", "stickiness", "points_share"])
        out.append(f)
        for x in g.itertuples():
            for k, key, v in (("d", x.driver_id, x.score), ("t", x.constructor_id, x.score), ("p", x.driver_id, x.q_gap), ("tp", x.constructor_id, x.q_gap), ("fd", x.driver_id, x.dnf),
                              ("ft", x.constructor_id, x.mechanical), ("c", (x.driver_id, cid), x.score)):
                state[k].setdefault(key, []).append(v)
            state["pts"][x.driver_id] = state["pts"].get(x.driver_id, 0) + x.points if x.points == x.points else state["pts"].get(x.driver_id, 0)
        state["stick"].setdefault(cid, []).append(g[["grid", "finish"]].corr("spearman").iloc[0, 1])
    r = r.join(pd.concat(out))
    r["log_grid"], r["front_row"] = np.log(r.grid), (r.grid <= 2) * 1.
    r["sticky_grid"] = r.log_grid * (r.stickiness - .55) * 5
    r["mate_grid"] = r.grid - r.groupby(["race_id", "constructor_id"]).grid.transform("mean")
    return r[r.year >= first].reset_index(drop=True)


def features_file():
    """The name holds a checksum of the code above and of the tables, so features of older code or data are never read."""
    import inspect
    parts = [inspect.getsource(f) for f in (prerace, best_gap)] + [(H / "report.json").read_text()]
    return H / f"features-{hashlib.sha256(''.join(parts).encode()).hexdigest()[:12]}.parquet"


def store_features():
    """`prerace` takes six seconds. Stored next to the tables, the first title page of a day opens at once."""
    file = features_file()
    if not file.exists():
        prerace().to_parquet(file.with_suffix(".tmp"), index=False)
        file.with_suffix(".tmp").replace(file)
        for old in H.glob("features-*.parquet"):
            if old != file:
                old.unlink()


def stored_features():
    """The stored copy, or a fresh calculation. Nothing is written here, because the server only reads."""
    file = features_file() if (H / "report.json").exists() else None
    return pd.read_parquet(file) if file and file.exists() else prerace()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--newest", action="store_true", help="take the newest release if there is one")
    ap.add_argument("--features", action="store_true", help="only add the stored features if they are missing")
    a = ap.parse_args()
    if a.features:
        store_features()
        raise SystemExit
    if a.newest:
        taken = newest()
        print(f"F1DB {taken} is stored." if taken else "The newest F1DB release is here already.")
        raise SystemExit
    if a.download or not ZIP.exists():
        download()
    print(json.dumps(build(), indent=1))
