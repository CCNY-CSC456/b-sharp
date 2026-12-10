
-- NOTE: from radar at large
----|                                 [ORD]                                 |-->

-- NOTE: create_aircraft_table is really a schema, eventually goes in radar/schemas

-- name: create_aircraft_table
CREATE TABLE IF NOT EXISTS aircraft (
    aircraft_id TEXT PRIMARY KEY,
    latitude REAL,
    longitude REAL,
    altitude REAL,
    status TEXT CHECK(status IN ('Flight', 'Landing', 'Parked', 'Departing')),   -- REQ-RAD-021: + Flight
    timestamp TEXT,
    runway_id TEXT
);

-- name: insert_aircraft
INSERT INTO aircraft (aircraft_id, latitude, longitude, altitude, status, timestamp, runway_id)
VALUES (?, ?, ?, ?, ?, ?, ?);

-- name: select_aircraft_by_id
SELECT aircraft_id, latitude, longitude, altitude, status, timestamp, runway_id
FROM aircraft
WHERE aircraft_id = ?;

-- name: update_aircraft_runway
UPDATE aircraft
SET runway_id = ?, timestamp = ?
WHERE aircraft_id = ?;

-- name: delete_aircraft_by_id
DELETE FROM aircraft
WHERE aircraft_id = ?;

-- name: update_aircraft_altitude
UPDATE aircraft
SET altitude = ?, timestamp = ?
WHERE aircraft_id = ?;

-- NOTE: Airplane main CLI list query

-- name: select_all_aircraft
SELECT aircraft_id, latitude, longitude, altitude, status, timestamp, runway_id
FROM aircraft;



-- NOTE: the bullshit from Airport_Repo

-- name: create_handled_messages_table
CREATE TABLE IF NOT EXISTS handled_messages (
    message_key TEXT PRIMARY KEY
);

-- name: create_conflicts_table
CREATE TABLE IF NOT EXISTS conflicts (
    conflict_id TEXT PRIMARY KEY,
    aircraft_id TEXT,
    reason TEXT,
    status TEXT CHECK(status IN ('OPEN', 'RESOLVED')),
    opened_at TEXT,
    resolved_at TEXT
);

-- name: create_runway_timers_table
CREATE TABLE IF NOT EXISTS runway_timers (
    timer_key TEXT PRIMARY KEY,
    aircraft_id TEXT,
    runway_id TEXT,
    request TEXT,
    assigned_at TEXT,
    done INTEGER DEFAULT 0
);

-- name: create_departures_table
CREATE TABLE IF NOT EXISTS departures (
    aircraft_id TEXT PRIMARY KEY,
    departed_at TEXT
);

-- name: update_aircraft_position
UPDATE aircraft
SET latitude = ?, longitude = ?, timestamp = ?
WHERE aircraft_id = ?;

-- REQ-RAD-021: change a plane's status (Flight -> Landing -> Parked -> Departing -> Flight).
-- name: update_aircraft_status
UPDATE aircraft
SET status = ?, timestamp = ?
WHERE aircraft_id = ?;

-- REQ-RAD-021: an aircraft table made before Flight existed refuses it. SQLite can't change a CHECK,
-- so aircraft_repo.upgrade_aircraft_table renames it, recreates it (create_aircraft_table), copies the rows back
-- and drops the old one.
-- name: select_aircraft_table_sql
SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'aircraft';

-- name: rename_aircraft_table_before_flight
ALTER TABLE aircraft RENAME TO aircraft_before_flight;

-- name: copy_aircraft_from_before_flight
INSERT INTO aircraft (aircraft_id, latitude, longitude, altitude, status, timestamp, runway_id)
SELECT aircraft_id, latitude, longitude, altitude, status, timestamp, runway_id
FROM aircraft_before_flight;

-- name: drop_aircraft_before_flight
DROP TABLE aircraft_before_flight;

-- name: update_aircraft_landed
UPDATE aircraft
SET status = 'Parked', altitude = 0, runway_id = NULL, timestamp = ?
WHERE aircraft_id = ?;

-- name: clear_aircraft_runway
UPDATE aircraft
SET runway_id = NULL, timestamp = ?
WHERE aircraft_id = ?;

-- name: touch_aircraft_timestamp
UPDATE aircraft
SET timestamp = ?
WHERE aircraft_id = ?;

-- name: check_message_handled
SELECT 1
FROM handled_messages
WHERE message_key = ?;

-- name: mark_message_handled
INSERT OR IGNORE INTO handled_messages (message_key)
VALUES (?);

-- name: check_open_conflict_by_reason
SELECT 1
FROM conflicts
WHERE aircraft_id = ? AND reason = ? AND status = 'OPEN';

-- name: insert_conflict
INSERT INTO conflicts (conflict_id, aircraft_id, reason, status, opened_at)
VALUES (?, ?, ?, 'OPEN', ?);

-- name: select_all_conflicts
SELECT conflict_id, aircraft_id, reason, status, opened_at, resolved_at
FROM conflicts
ORDER BY rowid;

-- name: select_conflicts_by_status
SELECT conflict_id, aircraft_id, reason, status, opened_at, resolved_at
FROM conflicts
WHERE status = ?
ORDER BY rowid;

-- name: select_latest_flight_conflict
SELECT status
FROM conflicts
WHERE aircraft_id = ?
  AND reason = ?
  AND opened_at > COALESCE((SELECT departed_at FROM departures WHERE aircraft_id = ?), '')
ORDER BY rowid DESC
LIMIT 1;

-- name: upsert_departure
INSERT OR REPLACE INTO departures (aircraft_id, departed_at)
VALUES (?, ?);

-- name: resolve_conflict
UPDATE conflicts
SET status = 'RESOLVED', resolved_at = ?
WHERE conflict_id = ? AND aircraft_id = ? AND status = 'OPEN';

-- name: insert_runway_timer
INSERT OR IGNORE INTO runway_timers (timer_key, aircraft_id, runway_id, request, assigned_at)
VALUES (?, ?, ?, ?, ?);

-- name: select_due_runway_timers
SELECT timer_key, aircraft_id, runway_id, request, assigned_at
FROM runway_timers
WHERE done = 0 AND assigned_at <= ?
ORDER BY assigned_at, rowid;

-- name: mark_runway_timer_done
UPDATE runway_timers
SET done = 1
WHERE timer_key = ?;

-- REQ-RAD-022: emergencies (hijacking, sick passenger). Same shape and workflow as conflicts.
-- name: create_emergencies_table
CREATE TABLE IF NOT EXISTS emergencies (
    emergency_id TEXT PRIMARY KEY,
    aircraft_id TEXT,
    reason TEXT,
    status TEXT CHECK(status IN ('OPEN', 'RESOLVED')),
    opened_at TEXT,
    resolved_at TEXT
);

-- name: check_open_emergency_by_reason
SELECT 1
FROM emergencies
WHERE aircraft_id = ? AND reason = ? AND status = 'OPEN';

-- name: insert_emergency
INSERT INTO emergencies (emergency_id, aircraft_id, reason, status, opened_at)
VALUES (?, ?, ?, 'OPEN', ?);

-- name: select_all_emergencies
SELECT emergency_id, aircraft_id, reason, status, opened_at, resolved_at
FROM emergencies
ORDER BY rowid;

-- name: select_emergencies_by_status
SELECT emergency_id, aircraft_id, reason, status, opened_at, resolved_at
FROM emergencies
WHERE status = ?
ORDER BY rowid;

-- name: select_latest_flight_emergency
SELECT status
FROM emergencies
WHERE aircraft_id = ?
  AND reason = ?
  AND opened_at > COALESCE((SELECT departed_at FROM departures WHERE aircraft_id = ?), '')
ORDER BY rowid DESC
LIMIT 1;

-- name: resolve_emergency
UPDATE emergencies
SET status = 'RESOLVED', resolved_at = ?
WHERE emergency_id = ? AND aircraft_id = ? AND status = 'OPEN';

----|                                 [END]                                 |-->
