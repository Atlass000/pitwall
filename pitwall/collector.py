"""Download the race data the archive still lacks. One request at a time and inside the provider's limits.
Every finished answer is kept at once, so it can be stopped at any moment and started again.

python -m pitwall.collector --plan          what is missing, with sizes and time. Downloads nothing
python -m pitwall.collector --run           tyres, pit stops, race control, weather and the other small tables of all races
python -m pitwall.collector --telemetry     car telemetry and positions of Monaco 2025 and 2026, from the grid to the flag
python -m pitwall.collector --status        what is stored, what failed and what is left. Downloads nothing
python -m pitwall.collector --verify        check every stored answer against its SHA-256. Downloads nothing

More: --telemetry --plan shows the cost of the telemetry only. --races 2025/1,2025/2 or --races all chooses other races. --intervals adds
the live gaps of 2023 and 2024. --sessions sprint,qualifying,practice adds the small tables of other sessions. --yes answers the question
before a large download. --recheck asks again for what the provider did not have. --verify --repair puts damaged answers aside.
Exit codes: 0 done, 1 something is wrong or failed, 2 not agreed to or a wrong option, 3 stopped early: run it again to go on.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from dataclasses import replace

import pandas as pd

from .config import RAW, STORE
from .telemetry import plan, schema
from .telemetry import raw as archive
from .telemetry.client import LIMITS, Client, Trouble

ENDPOINTS = ("drivers", "stints", "pit", "weather", "race_control", "position")
ASK_BYTES, ASK_SECONDS = 50e6, 30 * 60  # above either of these the owner has to agree first
SHORTEST = 120  # seconds. A time window that is still too big at this length is given up


def missing(manifest, races, endpoints=ENDPOINTS):
    """Grands Prix without an answer for one of the small tables."""
    have = {tuple(m) for m in manifest.url.str.extract(r"/v1/(\w+)\?session_key=(\d+)$").dropna().to_numpy()}
    return [(int(r.session_key), r.season, r.race, name) for r in races.dropna(subset=["session_key"]).itertuples() for name in endpoints if (name, str(int(r.session_key))) not in have]


def lost():
    """Answers the database was built from that are no longer in the raw folder. Rebuilding without them would silently lose data."""
    manifest = STORE / "tables" / "manifest.parquet"
    return set(pd.read_parquet(manifest).url) - {i.record["url"] for i in archive.items(RAW)} if manifest.exists() else set()


def pending_build():
    """A completed download can outlive an interrupted or deferred database build."""
    import duckdb

    db = STORE / "pitwall.duckdb"
    cached = {item.record["url"]: item.record["sha256"] for item in archive.items(RAW)}
    if not db.exists():
        return bool(cached)
    # Check the live database. Parquet may have advanced before a failed database swap.
    with duckdb.connect(str(db), read_only=True) as con:
        built = dict(con.execute("SELECT url, sha256 FROM manifest").fetchall())
    if built.keys() - cached.keys():
        raise SystemExit("The database uses missing downloads. Restore the raw archive before rebuilding.")
    return cached != built


@contextmanager
def only_one():
    """Two collectors at once would break the rate limit. The system frees this lock when the program ends, however it ends."""
    RAW.mkdir(parents=True, exist_ok=True)
    with (RAW / "collector.lock").open("a") as f:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("Another download is already running. Wait for it or close it first.") from None
        yield


def expected(job):
    return max(LIMITS[job.source].gap, plan.SECONDS[0] + plan.SECONDS[1] * job.size / 1e6)


def halves(job):
    """The same request in two shorter windows, for a provider that finds one too big."""
    low, high = job.window
    middle = 60 * round((low + high) / 120) if high - low >= 240 else (low + high) / 2
    return [replace(job, params=job.params | {"date>": archive.stamp(a), "date<": archive.stamp(b)}, window=(a, b), size=job.size * (b - a) / (high - low)) for a, b in ((low, middle), (middle, high))]


def download(todo, client, minutes=None, say=print):
    """Work through the jobs. Returns the number of saved answers, the failures, and why it stopped early if it did."""
    queue, saved, failed, stop = deque(todo), 0, [], None
    left, spent, begin = sum(map(expected, todo)), 0., time.time()
    number, silent, row, refused, last_page = 0, 0, 0, Counter(), {}
    while queue and not stop:
        if minutes and time.time() - begin > 60 * minutes:
            stop = f"{minutes} minutes are over"
            break
        job = queue.popleft()
        number += 1
        left -= expected(job)
        url, query = job.url, {k: str(v) for k, v in job.params.items()}
        if job.source == "jol" and int(query["offset"]) >= last_page.get(job.path, 1e9):
            continue  # the plan expected more pages than there are
        stored = RAW / job.source / archive.tag(url) / "latest.json"
        if stored.exists() and not job.refresh and json.loads(stored.read_text(encoding="utf8")).get("records") != 0:
            continue  # an empty answer is asked for again when the plan says so
        head, pace = f"[{number}/{number + len(queue)}] {job.label}", (time.time() - begin) / spent if spent > 20 else 1.
        try:
            body, data, facts = client.get(job.source, url, (lambda d: schema.wrong(job.path, query, d)) if job.source == "open" else (lambda d: schema.wrong_page(query, d)))
        except Trouble as e:
            if e.kind == "too big" and job.window and job.window[1] - job.window[0] >= 2 * SHORTEST:
                say(f"{head}: too much for one answer, asking for two halves")
                queue.extendleft(reversed(halves(job)))
                left += expected(job)
                continue
            known, what = dict(session_key=int(query["session_key"])) if "session_key" in query else {}, job.path.rstrip("/").split("/")[-1]
            archive.note_failure(RAW, url, kind=e.kind, detail=e.detail, http=e.http, attempts=e.attempts, endpoint=what, label=job.label, **known)
            say(f"{head}: {'nothing there' if e.kind == 'absent' else e.kind + ', ' + e.detail}")
            if e.kind != "absent":
                failed.append((job, e))
            silent, row = silent + (e.kind == "failed"), row + (e.kind == "refused")
            refused[what] += e.kind == "refused"
            if refused[what] == 2:  # no means no: the other requests of this kind are not even sent
                queue, before = deque(j for j in queue if not j.path.rstrip("/").endswith(what)), len(queue)
                left = sum(map(expected, queue))
                say(f"    refused twice, so {before - len(queue)} more requests for {plan.NAMES.get(what, what)} are left out")
            if e.kind == "later":
                stop = f"the provider asks for a break of {e.wait / 60:.0f} minutes"
            elif row >= 2 or (refused[what] >= 2 and not queue):
                stop = "the provider refuses these requests. During a live session it only serves paying users, so try again some hours after it"
            elif silent >= 3:
                stop = "the provider does not answer"
            continue
        silent = row = 0
        spent += expected(job)
        count = len(data) if job.source == "open" else int(data["MRData"]["total"])
        if job.source == "open" and any((new := schema.changed(job.path, data)).values()):
            facts["fields"] = new
        archive.save(RAW, job.source, url, body, records=count, **facts)
        archive.note_failure(RAW, url)
        saved += 1
        if job.source == "jol":
            last_page[job.path] = count
            step = int(data["MRData"]["limit"])  # the provider may send fewer than were asked for
            after = int(query["offset"]) + step
            ahead = replace(job, params=job.params | dict(offset=after), label=re.sub(r" page \d+$", "", job.label) + f" page {after // step + 1}", refresh=False)
            there = (RAW / "jol" / archive.tag(ahead.url) / "latest.json").exists() and not job.refresh
            if after < count and not there and all(j.url != ahead.url for j in queue):
                queue.appendleft(ahead)
                left += expected(ahead)
        say(f"{head}: {count:,} records, {len(body) / 1000:,.0f} kB, {plan.duration(left * pace)} left" if queue else f"{head}: {count:,} records, {len(body) / 1000:,.0f} kB")
    return saved, failed, stop


def agreed(cost, yes):
    """Small downloads start at once. A large one needs a yes."""
    if yes or (cost["sent"] <= ASK_BYTES and cost["seconds"] <= ASK_SECONDS):
        return True
    if not sys.stdin or not sys.stdin.isatty():
        print("This is a large download and nobody is there to agree to it. Add --yes to start it without a question. Nothing was downloaded.")
        return False
    answer = input(f"Download about {plan.size(cost['sent'])} in about {plan.duration(cost['seconds'])}? Type yes to start: ")
    return answer.strip().lower() in ("yes", "y", "evet", "e")


def room(cost):
    """Whether the disk has the space, with a reserve for rebuilding the database next to the old one."""
    RAW.mkdir(parents=True, exist_ok=True)
    free, need = shutil.disk_usage(RAW).free, 1.5 * cost["disk"] + 5e8
    if free < need:
        print(f"Not enough disk space: {plan.size(free)} are free and {plan.size(need)} are needed, reserve included. Nothing was downloaded.")
    return free >= need


def stored_tables():
    """The tables the plan is made from. Built first when there are only raw answers, empty when there is nothing at all."""
    if not (STORE / "tables" / "races.parquet").exists():
        if any(i.source == "jol" and i.endpoint == "results" for i in archive.items(RAW)):
            rebuild()
        else:
            empty = lambda *names: pd.DataFrame({n: pd.Series(dtype="float64") for n in names})
            return dict(sessions=schema.arrow("sessions").empty_table().to_pandas(), races=empty("season", "round", "race", "session_key"),
                        results=empty("season", "round", "driver_number", "position", "laps", "race_time_ms", "code"), laps=schema.arrow("laps").empty_table().to_pandas())
    return plan.tables_from(STORE)


def rebuild():
    from .etl import build
    if gone := lost():
        print(f"{len(gone)} answers that the database was built from are still missing, so it was not rebuilt. Run the download again.")
        return
    laps = STORE / "tables" / "laps.parquet"
    before = hashlib.sha256(laps.read_bytes()).hexdigest() if laps.exists() else None
    report = build(RAW, STORE)
    print(f"Database rebuilt from {report['cached_responses']} stored answers.")
    if before and before != hashlib.sha256(laps.read_bytes()).hexdigest() and (STORE / "published").exists():
        print("Lap times changed, so the stored forecasts are out of date. Refresh them with: python -m pitwall.publish")


def verify(repair=False):
    """Every stored answer against its own record."""
    n, size, bad, other = 0, 0, [], Counter()
    for item in archive.items(RAW):
        n, size = n + 1, size + item.record.get("bytes", 0)
        if error := archive.problem(item):
            bad.append((item, error))
        elif host := archive.foreign(item):
            other[host] += 1
    for item, error in bad:
        print(f"DAMAGED  {item.record.get('url', item.folder.name)}\n         {error}" + (f". Put aside in {archive.set_aside(RAW, item)}" if repair else ""))
    print(f"{n - len(bad)} of {n} stored answers are intact, {plan.size(size)} as sent.")
    if bad:
        print("The next download fetches them again." if repair else "Add --repair to put them aside, then run the download again.")
    for host, k in other.items():
        print(f"{k} answers did not come from a provider but from {host}. This is test data and must not be mixed with real data.")
    return 1 if bad or (other and not os.getenv("PITWALL_TEST_SERVER")) else 0


def status():
    """What is stored, what failed and what is left."""
    count, size, last = Counter(), defaultdict(int), ""
    for i in archive.items(RAW):
        name = plan.NAMES.get(i.endpoint, i.endpoint) if i.source == "open" else "Jolpica " + i.endpoint
        count[name] += 1
        size[name] += i.record["bytes"]
        last = max(last, i.record["retrieved_utc"])
    print(f"{sum(count.values())} stored answers in {RAW}, the newest from {last[:16].replace('T', ' ')} UTC" if count else f"No stored answers in {RAW}")
    for name, n in sorted(count.items()):
        print(f"  {name:<28} {n:>6} answers  {plan.size(size[name]):>8}")
    kinds = defaultdict(list)
    for f in archive.failures(RAW).values():
        kinds[f["kind"]].append(f)
    for kind, fs in sorted(kinds.items()):
        print(f"  {'nothing there' if kind == 'absent' else kind}: {len(fs)} requests, for example {fs[0].get('label')}: {fs[0]['detail']}")
    manifest = STORE / "tables" / "manifest.parquet"
    if manifest.exists():
        names = Counter(e for *_, e in missing(pd.read_parquet(manifest), pd.read_parquet(STORE / "tables" / "races.parquet")))
        print("Races without small tables: " + (", ".join(f"{plan.NAMES[e]} {n}" for e, n in names.items()) or "none"))
    tables = stored_tables()
    parts = [("Small tables of all races", plan.jobs(RAW, tables)), ("Telemetry of every race", plan.jobs(RAW, tables, small=False, high=True, races="all"))]
    if set(plan.MONACO[:2]) <= set(zip(tables["races"].season, tables["races"]["round"])):
        parts.insert(1, ("Telemetry of Monaco 2025 and 2026", plan.jobs(RAW, tables, small=False, high=True)))
    for title, todo in parts:
        c = plan.cost(todo)
        print(f"{title}: " + (f"{c['requests']:,} requests left, {plan.size(c['sent'])} to download, about {plan.duration(c['seconds'])}" if todo else "complete"))
    return 0


def options(argv):
    ap = argparse.ArgumentParser(prog="python -m pitwall.collector", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("run", "telemetry", "status", "verify", "repair", "yes", "intervals", "recheck", "no-build"):
        ap.add_argument("--" + name, action="store_true")
    ap.add_argument("--plan", "--dry-run", dest="plan", action="store_true")
    ap.add_argument("--races", help="for the telemetry, such as 2025/8,2026/6, or all")
    ap.add_argument("--sessions", default="", help="sprint, qualifying or practice, separated by commas")
    ap.add_argument("--window", type=int, default=30, choices=range(5, 121), metavar="5-120", help="minutes of telemetry in one request")
    ap.add_argument("--minutes", type=int, help="stop by itself after this time")
    a = ap.parse_args(argv)
    if a.races and a.races != "all":
        try:
            a.races = [tuple(int(v) for v in r.split("/")) for r in a.races.split(",")]
            if any(len(r) != 2 for r in a.races):
                raise ValueError
        except ValueError:
            ap.error("write --races as 2025/8,2026/6 or all")
    a.sessions = [s for s in a.sessions.split(",") if s]
    if set(a.sessions) - set(plan.KINDS):
        ap.error("--sessions takes sprint, qualifying and practice")
    return a


def work(a):
    if a.verify:
        return verify(a.repair)
    if a.status:
        return status()
    if lost() - {archive.link(*a) for a in archive.aside(RAW)}:
        print(f"The original downloads are not all in {RAW}.\nCopy the 'raw' folder from your existing 'local' folder there first. Nothing was changed.")
        return 1
    high = a.telemetry or bool(a.races)
    choose = lambda: plan.jobs(RAW, stored_tables(), races=a.races, small=not high or a.run, high=high, intervals=a.intervals, sessions=a.sessions, window=a.window, recheck=a.recheck)
    todo = choose()
    print("\n".join(plan.describe(todo)), flush=True)
    if any(j.group == plan.CALENDAR for j in todo):
        print("  Races held since then are added to the plan once the calendar has been read.")
    if a.plan:
        return 0
    if not todo:
        if not a.no_build and (a.run or high or a.sessions or a.intervals):
            with only_one():
                if pending_build():
                    print("Indexing previously downloaded answers. No new requests are needed.")
                    rebuild()
        return 0
    cost = plan.cost(todo)
    if not room(cost) or not agreed(cost, a.yes):
        return 2
    saved, failed, stop = 0, [], None
    with only_one():
        client = Client(RAW, say=lambda text: print(text, flush=True))
        try:
            while todo and not stop:
                first = [j for j in todo if j.group == plan.CALENDAR]  # a new race shows only after the calendar was read
                n, bad, stop = download(first or todo, client, a.minutes, lambda text: print(text, flush=True))
                saved, failed = saved + n, failed + bad
                if not first or not n:
                    break
                rebuild()
                todo = [j for j in choose() if j.group != plan.CALENDAR]
        except KeyboardInterrupt:
            stop = "you stopped it"
    print(f"\n{saved} answers saved, {len(failed)} failed.")
    if stop:
        print(f"Stopped early: {stop}. Everything saved so far is kept. Run the same command again to go on.")
    if saved and not a.no_build:
        rebuild()
    if failed and not stop:
        print("Run the same command again to retry the failed ones. --status lists them.")
    return 3 if stop else 1 if failed else 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # old Windows consoles cannot print every name
    return work(options(argv))


if __name__ == "__main__":
    sys.exit(main())
