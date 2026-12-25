"""The form of every provider answer, taken from the 519 answers in the archive, and the limits of plausible values. An answer that breaks the form is not stored."""
import pandas as pd
import pyarrow as pa

from .raw import when

# i whole number, n number, s text, b yes or no, d time, l list, x number or text. A question mark allows null or a missing field.
FIELDS = {k: dict(f.split(":") for f in v.split()) for k, v in dict(
    sessions="session_key:i session_type:s session_name:s date_start:d date_end:d meeting_key:i circuit_key:i? circuit_short_name:s? country_key:i? country_code:s? country_name:s? location:s? gmt_offset:s? year:i is_cancelled:b?",
    drivers="meeting_key:i session_key:i driver_number:i broadcast_name:s? full_name:s? name_acronym:s? team_name:s? team_colour:s? first_name:s? last_name:s? headshot_url:s? country_code:s?",
    laps="meeting_key:i session_key:i driver_number:i lap_number:i date_start:d? duration_sector_1:n? duration_sector_2:n? duration_sector_3:n? i1_speed:n? i2_speed:n? is_pit_out_lap:b? lap_duration:n? "
         "segments_sector_1:l? segments_sector_2:l? segments_sector_3:l? st_speed:n?",
    stints="meeting_key:i session_key:i stint_number:i driver_number:i lap_start:i? lap_end:i? compound:s? tyre_age_at_start:i?",
    pit="date:d session_key:i pit_duration:n? meeting_key:i driver_number:i lap_number:i? lane_duration:n? stop_duration:n?",
    weather="date:d session_key:i rainfall:n? pressure:n? wind_speed:n? humidity:n? wind_direction:n? meeting_key:i track_temperature:n? air_temperature:n?",
    race_control="meeting_key:i session_key:i date:d driver_number:i? lap_number:i? category:s? flag:s? scope:s? sector:i? qualifying_phase:x? message:s?",
    position="date:d session_key:i meeting_key:i driver_number:i position:i",
    intervals="date:d session_key:i driver_number:i gap_to_leader:x? interval:x? meeting_key:i",
    car_data="date:d session_key:i drs:i? meeting_key:i driver_number:i n_gear:i? speed:i? rpm:i? brake:i? throttle:i?",
    location="date:d session_key:i driver_number:i meeting_key:i z:i? x:i? y:i?").items()}
KEYS = {
    "drivers": ["session_key", "driver_number"],
    "laps": ["session_key", "driver_number", "lap_number"],
    "stints": ["session_key", "driver_number", "stint_number"],
    "pit": ["session_key", "driver_number", "date"],
    "weather": ["session_key", "date"],
    "race_control": ["session_key", "date", "message"],
    "position": ["session_key", "driver_number", "date"],
    "intervals": ["session_key", "driver_number", "date"],
    "car_data": ["session_key", "driver_number", "date"],
    "location": ["session_key", "driver_number", "date"],
}
# Physically plausible limits. Values outside are counted and nulled, never invented.
LIMITS = {
    "laps": {"lap_duration": (50, 4000), "st_speed": (30, 390), "i1_speed": (30, 390), "i2_speed": (30, 390)},
    "pit": {"lane_duration": (8, 4000), "stop_duration": (1.0, 4000)},
    "weather": {"air_temperature": (-5, 55), "track_temperature": (-5, 75), "humidity": (0, 100)},
    "car_data": {"speed": (0, 390), "rpm": (0, 16000), "throttle": (0, 100), "brake": (0, 100), "n_gear": (0, 8)},
}
KIND = dict(i=int, n=(int, float), s=str, b=bool, d=str, l=list, x=(int, float, str))
SLACK = 1.  # seconds a sample may lie outside the window that was asked for


def wrong(endpoint, query, data):
    """What is wrong with an OpenF1 answer, or None. `query` holds what was asked for."""
    if not isinstance(data, list):
        return "not a list of records"
    fields = FIELDS[endpoint]
    want = {k: int(query[k]) for k in ("session_key", "driver_number", "year") if k in query}
    low, high = (when(query[k]) if k in query else None for k in ("date>", "date<"))
    for r in data:
        if not isinstance(r, dict):
            return "a record is not an object"
        for name, kind in fields.items():
            v = r.get(name)
            if v is None:
                if kind[-1] != "?":
                    return f"{name} is missing"
            elif not isinstance(v, KIND[kind[0]]) or (isinstance(v, bool) and kind[0] != "b"):
                return f"{name} has the unexpected value {str(v)[:40]!r}"
        for name, v in want.items():
            if r[name] != v:
                return f"{name} {r[name]} was sent, {v} was asked for"
        if low is not None or high is not None:
            try:
                t = when(r["date"])
            except ValueError:
                return f"date has the unexpected value {r['date'][:40]!r}"
            if (low is not None and t < low - SLACK) or (high is not None and t > high + SLACK):
                return f"a sample at {r['date']} lies outside the window"
    return None


def wrong_page(query, data):
    """The same for one page of Jolpica. A page that is not the one asked for would leave a silent hole."""
    page = data.get("MRData") if isinstance(data, dict) else None
    if not isinstance(page, dict) or not {"total", "limit", "offset"} <= set(page):
        return "not a page of results"
    return None if int(page["offset"]) == int(query.get("offset", 0)) and int(page["limit"]) > 0 else "another page than the one asked for"


def changed(endpoint, data):
    """Fields that appeared or vanished compared with the archive. Worth knowing, not an error: the raw answer keeps everything."""
    seen = set().union(*(r.keys() for r in data)) if data else set(FIELDS[endpoint])
    return dict(new=sorted(seen - set(FIELDS[endpoint])), gone=sorted(set(FIELDS[endpoint]) - seen))


def clean(name, frame, issues):
    """One row per key, the latest one, and nulls in place of impossible values. Every repair is written down in `issues`."""
    before = len(frame)
    frame = frame.drop_duplicates(KEYS[name], keep="last")
    if before != len(frame):
        issues.append(dict(table=name, check="duplicate key", rows=before - len(frame), action="kept last"))
    for column, (low, high) in LIMITS.get(name, {}).items():
        if column not in frame:
            continue
        values = pd.to_numeric(frame[column], errors="coerce")
        wrong = values.notna() & ~values.between(low, high)
        if wrong.any():
            issues.append(dict(table=name, check=f"{column} outside [{low}, {high}]", rows=int(wrong.sum()), action="set to null"))
        frame[column] = values.mask(wrong)
    if name == "location":
        nowhere = (frame[["x", "y", "z"]] == 0).all(axis=1)  # the origin of the map, at height zero, stands for "no position"
        if nowhere.any():
            issues.append(dict(table=name, check="position is exactly 0, 0, 0", rows=int(nowhere.sum()), action="set to null"))
            frame[["x", "y", "z"]] = frame[["x", "y", "z"]].mask(nowhere)
    return frame


def arrow(endpoint):
    """Column types of the stored table, the same ones as in version 6."""
    kinds = dict(i=pa.int64(), n=pa.float64(), s=pa.string(), b=pa.bool_(), d=pa.timestamp("ns", "UTC"), l=pa.string(), x=pa.string())
    own = {"brake": pa.float64(), "gap_to_leader": pa.float64(), "interval": pa.float64()}  # brake holds 0, 100 and nulls where the sensor fails
    columns = [(n, own.get(n, kinds[k[0]])) for n, k in FIELDS[endpoint].items()]
    if endpoint == "intervals":
        columns += [("gap_to_leader_laps", pa.int64()), ("interval_laps", pa.int64())]  # "+1 LAP" is kept as laps down
    return pa.schema(columns)
