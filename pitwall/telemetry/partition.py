"""High-rate answers -> one Parquet file per session, with one driver in memory at a time.

tables/<intervals, car_data or location>/<session_key>.parquet
Every file remembers the hashes of the answers it was made from, so an unchanged session is not read again.
"""
import hashlib
import json
from collections import defaultdict

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .raw import swap
from .schema import FIELDS, arrow, clean

HIGH = ("intervals", "car_data", "location")
VERSION = 1  # raise it when the rules below change, so that every file is made again


def mark(parts):
    """The fingerprint of a set of answers."""
    return hashlib.sha256("\n".join([str(VERSION), *sorted(f"{i.folder.name} {i.record['sha256']}" for i in parts)]).encode()).hexdigest()


def about(file):
    """What a file says about itself, or an empty dict if it is not one of ours or damaged."""
    try:
        return json.loads(pq.read_metadata(file).metadata[b"pitwall"])
    except (OSError, KeyError, TypeError, ValueError):  # ArrowInvalid is a ValueError
        return {}


def tidy(endpoint, rows, issues):
    frame = pd.DataFrame(rows).reindex(columns=list(FIELDS[endpoint]))  # a field that vanished becomes a column of nulls
    frame["date"] = pd.to_datetime(frame.date, utc=True, format="ISO8601")
    if endpoint == "intervals":  # "+1 LAP" strings are kept as laps down, seconds as numbers
        for column in ("gap_to_leader", "interval"):
            frame[column + "_laps"] = pd.to_numeric(frame[column].astype("string").str.extract(r"\+(\d+) LAP")[0], errors="coerce").astype("Int64")
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return clean(endpoint, frame, issues).sort_values(["driver_number", "date"], kind="stable")


def write(endpoint, session, parts, folder):
    """Make the file of one session from its stored answers. Returns what the file says about itself."""
    target, made_from = folder / endpoint / f"{session}.parquet", mark(parts)
    if (old := about(target)).get("made_from") == made_from:
        return old | dict(reused=True)
    by = defaultdict(list)
    for i in parts:
        by[i.driver].append(i)
    if None in by:  # an answer for all cars at once cannot be split, so the session is handled in one piece
        by = {None: parts}
    schema, issues, rows, cars, records = arrow(endpoint), [], 0, [], {}
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    with pq.ParquetWriter(temp, schema, compression="zstd") as out:
        for car in sorted(by, key=lambda c: c or 0):
            data = []
            for i in sorted(by[car], key=lambda i: i.window or (0, 0)):
                answer = json.loads(i.body())
                records[i.folder.name] = len(answer)
                data += answer
            if data:
                frame = tidy(endpoint, data, issues)
                out.write_table(pa.Table.from_pandas(frame, schema=schema, preserve_index=False))
                rows += len(frame)
                cars += sorted(int(c) for c in frame.driver_number.unique())
        facts = dict(made_from=made_from, rows=rows, cars=cars, records=records, issues=join(issues))
        out.add_key_value_metadata({"pitwall": json.dumps(facts)})
    swap(temp, target)
    return facts


def fingerprint(frame, *more):
    """Changes whenever a value of the frame or one of the other inputs changes."""
    h = hashlib.sha256(pd.util.hash_pandas_object(frame, index=False).to_numpy().tobytes())
    h.update(repr((VERSION, more)).encode())
    return h.hexdigest()


def keep(file, frame, made_from):
    """A small derived table that remembers what it was made from."""
    file.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(frame, preserve_index=False)
    temp = file.with_suffix(".tmp")
    pq.write_table(table.replace_schema_metadata({**(table.schema.metadata or {}), b"pitwall": json.dumps(dict(made_from=made_from)).encode()}), temp, compression="zstd")
    swap(temp, file)


def join(issues):
    """Repairs of the same kind counted together."""
    out = {}
    for i in issues:
        out.setdefault((i["table"], i["check"], i["action"]), dict(i, rows=0))["rows"] += i["rows"]
    return list(out.values())
