-- SQLite event store. Preserve late corrections, including their receipt time.
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS session (
 id TEXT PRIMARY KEY, season INTEGER NOT NULL, round_number INTEGER,
 track TEXT NOT NULL, layout TEXT, kind TEXT NOT NULL, scheduled_laps INTEGER,
 rules_version TEXT NOT NULL, start_utc_ms INTEGER
);
CREATE TABLE IF NOT EXISTS entrant (
 session_id TEXT REFERENCES session(id), car_id TEXT, driver_id TEXT NOT NULL,
 constructor_id TEXT NOT NULL, car_number TEXT NOT NULL, grid INTEGER,
 PRIMARY KEY(session_id,car_id), UNIQUE(session_id,car_number)
);
CREATE TABLE IF NOT EXISTS event (
 seq INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES session(id),
 provider TEXT NOT NULL, topic TEXT NOT NULL, natural_key TEXT NOT NULL,
 revision INTEGER NOT NULL, car_id TEXT, source_ms INTEGER NOT NULL,
 received_ms INTEGER NOT NULL, payload_json TEXT NOT NULL, sha256 TEXT NOT NULL,
 UNIQUE(session_id,provider,topic,natural_key,revision),
 FOREIGN KEY(session_id,car_id) REFERENCES entrant(session_id,car_id)
);
CREATE INDEX IF NOT EXISTS by_cut ON event(session_id,received_ms,source_ms);
CREATE TABLE IF NOT EXISTS prediction (
 session_id TEXT, cut_ms INTEGER, model_id TEXT, car_id TEXT, max_event_seq INTEGER,
 win REAL CHECK(win BETWEEN 0 AND 1), pit_next REAL CHECK(pit_next BETWEEN 0 AND 1),
 feature_version TEXT, quality TEXT, PRIMARY KEY(session_id,cut_ms,model_id,car_id),
 FOREIGN KEY(session_id,car_id) REFERENCES entrant(session_id,car_id)
);
-- Bind :cut and :session. Reject future receipt before ranking revisions.
WITH observed AS (
 SELECT *,ROW_NUMBER() OVER (PARTITION BY provider,topic,natural_key
   ORDER BY revision DESC,received_ms DESC,seq DESC) AS rn
 FROM event WHERE session_id=:session AND received_ms<=:cut AND source_ms<=:cut
) SELECT * FROM observed WHERE rn=1 ORDER BY source_ms,received_ms,seq;
