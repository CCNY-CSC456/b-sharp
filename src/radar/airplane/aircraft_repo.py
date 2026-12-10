# REQ-RAD-012
# aircraft_repo.py — the ONLY radar file that talks to the database.
# It can save a new airplane, look one up, set its runway (REQ-RAD-013),
# delete it (REQ-RAD-014), change its altitude (REQ-RAD-015), and keep the R2 tables
# (handled tower messages, conflicts, runway timers: REQ-RAD-017, REQ-RAD-018, REQ-RAD-019)
# and emergencies (REQ-RAD-022).
#
# How to use it:
#   conn = init_db("radar.db")     # open the database once
#   create_aircraft(conn, plane)   # pass conn in
#   get_aircraft(conn, "AA123")    # returns the plane, or None if there isn't one
#   conn.close()                   # close it when you're done

import sqlite3
from datetime import datetime

from src.radar.airplane.models import AircraftTelemetry
from src.radar.query_loader.query_fetch import load_queries

# Timestamps are stored as text that looks like "2026-10-08T14:30:00".
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"


QUERIES = load_queries("radar_queries.sql")

CONFLICT_COLUMNS = ("conflict_id", "aircraft_id", "reason", "status", "opened_at", "resolved_at")
EMERGENCY_COLUMNS = ("emergency_id", "aircraft_id", "reason", "status", "opened_at", "resolved_at")
TIMER_COLUMNS = ("timer_key", "aircraft_id", "runway_id", "request", "assigned_at")


def now():
    """The current time, cut to whole seconds so it fits TIME_FORMAT exactly."""
    return datetime.now().replace(microsecond=0)


def changed_one_row(cursor, aircraft_id):
    if cursor.rowcount == 0:
        raise ValueError(f"aircraft {aircraft_id} does not exist")


def init_r2_tables(conn):
    conn.executescript(
        "\n".join(
            (
                QUERIES.create_handled_messages_table,
                QUERIES.create_conflicts_table,
                QUERIES.create_runway_timers_table,
                QUERIES.create_departures_table,
                QUERIES.create_emergencies_table,
            )
        )
    )
    conn.commit()


def upgrade_aircraft_table(conn):
    """REQ-RAD-021: rebuild an aircraft table made before "Flight" existed, keeping every row.

    SQLite can't change a CHECK, so the old table is renamed, recreated with Flight allowed, and copied back.
    Does nothing for a new database or one that already allows Flight.
    """
    row = conn.execute(QUERIES.select_aircraft_table_sql).fetchone()
    if row is None or "'Flight'" in row[0]:
        return
    with conn:  # all or nothing
        conn.execute(QUERIES.rename_aircraft_table_before_flight)
        conn.execute(QUERIES.create_aircraft_table)
        conn.execute(QUERIES.copy_aircraft_from_before_flight)
        conn.execute(QUERIES.drop_aircraft_before_flight)


def init_db(db_path="radar.db"):
    """Open the database, create the aircraft table if needed, and return the connection.

    Tests pass ":memory:" to get a throwaway database that lives only in RAM.
    The caller is responsible for calling conn.close() when finished.
    """
    conn = sqlite3.connect(db_path)
    upgrade_aircraft_table(conn)   # REQ-RAD-021: an old radar.db learns "Flight", keeping its planes
    # PRIMARY KEY = no two planes can share an aircraft_id.
    # CHECK = the database itself refuses any other status (a second safety net).
    conn.execute(QUERIES.create_aircraft_table)
    init_r2_tables(conn)
    conn.commit()
    return conn


def create_aircraft(conn, plane):
    """Save a new plane (an AircraftTelemetry). Raises ValueError if that aircraft_id already exists."""
    try:
        # The ? marks are placeholders. SQLite fills them in safely with the values,
        # so nobody can sneak SQL commands in through the data (SQL injection).
        conn.execute(
            QUERIES.insert_aircraft,
            (
                plane.aircraft_id,
                plane.latitude,
                plane.longitude,
                plane.altitude,
                plane.status,
                plane.timestamp.strftime(TIME_FORMAT),
                plane.runway_id,
            ),
        )
    except sqlite3.IntegrityError:
        # The PRIMARY KEY rule blocked a duplicate ID. Nothing was overwritten.
        raise ValueError(f"aircraft {plane.aircraft_id} already exists")
    conn.commit()


def get_aircraft(conn, aircraft_id):
    """Return the plane with this ID as an AircraftTelemetry, or None if there isn't one."""
    row = conn.execute(QUERIES.select_aircraft_by_id, (aircraft_id,)).fetchone()
    if row is None:
        return None
    aircraft_id, latitude, longitude, altitude, status, timestamp, runway_id = row
    return AircraftTelemetry(
        aircraft_id=aircraft_id,
        latitude=latitude,
        longitude=longitude,
        altitude=altitude,
        status=status,
        timestamp=datetime.strptime(timestamp, TIME_FORMAT),
        runway_id=runway_id,
    )


def update_runway(conn, aircraft_id, runway_id):
    """Set the plane's runway and refresh its timestamp to now.

    Raises ValueError if there is no plane with this ID.
    """
    cursor = conn.execute(
        QUERIES.update_aircraft_runway,
        (runway_id, now().strftime(TIME_FORMAT), aircraft_id),
    )
    if cursor.rowcount == 0:
        raise ValueError(f"aircraft {aircraft_id} does not exist")
    conn.commit()


# REQ-RAD-014
def delete_aircraft(conn, aircraft_id):
    """Remove the plane with this ID. Raises ValueError if there is no plane with this ID."""
    cursor = conn.execute(QUERIES.delete_aircraft_by_id, (aircraft_id,))
    if cursor.rowcount == 0:
        raise ValueError(f"aircraft {aircraft_id} does not exist")
    conn.commit()


# REQ-RAD-015
def update_altitude(conn, aircraft_id, altitude):
    """Set the plane's altitude (feet) and refresh its timestamp to now.

    Raises ValueError if the altitude is negative or there is no plane with this ID.
    """
    if altitude < 0:
        raise ValueError("altitude can't be negative")
    cursor = conn.execute(
        QUERIES.update_aircraft_altitude,
        (altitude, now().strftime(TIME_FORMAT), aircraft_id),
    )
    if cursor.rowcount == 0:
        raise ValueError(f"aircraft {aircraft_id} does not exist")
    conn.commit()


# REQ-RAD-017, REQ-RAD-020
def update_position(conn, aircraft_id, latitude, longitude, clock=now):
    """Set the plane's latitude and longitude and refresh its timestamp.

    Raises ValueError if the position is off the globe or there's no such plane.
    """
    if not -90 <= latitude <= 90:
        raise ValueError("latitude must be between -90 and 90")
    if not -180 <= longitude <= 180:
        raise ValueError("longitude must be between -180 and 180")
    cursor = conn.execute(
        QUERIES.update_aircraft_position,
        (latitude, longitude, clock().strftime(TIME_FORMAT), aircraft_id),
    )
    changed_one_row(cursor, aircraft_id)
    conn.commit()


# REQ-RAD-019
def update_landed(conn, aircraft_id, clock=now):
    """The plane is on the ground and parked: status Parked, altitude 0, no runway."""
    cursor = conn.execute(
        QUERIES.update_aircraft_landed,
        (clock().strftime(TIME_FORMAT), aircraft_id),
    )
    changed_one_row(cursor, aircraft_id)
    conn.commit()


def clear_runway(conn, aircraft_id, clock=now):
    """The plane has left its runway."""
    cursor = conn.execute(
        QUERIES.clear_aircraft_runway,
        (clock().strftime(TIME_FORMAT), aircraft_id),
    )
    changed_one_row(cursor, aircraft_id)
    conn.commit()


# REQ-RAD-018
def update_status(conn, aircraft_id, status, clock=now):
    """REQ-RAD-021: set the plane's status and refresh its timestamp. ValueError if there's no such plane."""
    cursor = conn.execute(QUERIES.update_aircraft_status, (status, clock().strftime(TIME_FORMAT), aircraft_id))
    changed_one_row(cursor, aircraft_id)
    conn.commit()


def touch_aircraft(conn, aircraft_id, clock=now):
    """Refresh the plane's timestamp (its data was just updated)."""
    cursor = conn.execute(
        QUERIES.touch_aircraft_timestamp,
        (clock().strftime(TIME_FORMAT), aircraft_id),
    )
    changed_one_row(cursor, aircraft_id)
    conn.commit()


# --- handled tower messages ---

def is_handled(conn, message_key):
    return (
        conn.execute(QUERIES.check_message_handled, (message_key,)).fetchone()
        is not None
    )


def mark_handled(conn, message_key):
    conn.execute(QUERIES.mark_message_handled, (message_key,))
    conn.commit()


# --- conflicts (REQ-RAD-018) ---

def insert_conflict(conn, conflict_id, aircraft_id, reason, opened_at):
    """Save a new OPEN conflict. ValueError if this plane already has this reason open."""
    if conn.execute(
        QUERIES.check_open_conflict_by_reason,
        (aircraft_id, reason),
    ).fetchone():
        raise ValueError(f"aircraft {aircraft_id} already has an open {reason} conflict")
    try:
        conn.execute(
            QUERIES.insert_conflict,
            (conflict_id, aircraft_id, reason, opened_at),
        )
    except sqlite3.IntegrityError:
        raise ValueError(f"conflict {conflict_id} already exists")
    conn.commit()


def select_conflicts(conn, status=None):
    """Every conflict (or only those with this status) as dicts, oldest first."""
    if status:
        rows = conn.execute(QUERIES.select_conflicts_by_status, (status,))
    else:
        rows = conn.execute(QUERIES.select_all_conflicts)
    return [dict(zip(CONFLICT_COLUMNS, row)) for row in rows]


def latest_flight_conflict(conn, aircraft_id, reason):
    """The status of this plane's newest conflict with this reason since it last departed, or None."""
    row = conn.execute(
        QUERIES.select_latest_flight_conflict,
        (aircraft_id, reason, aircraft_id),
    ).fetchone()
    return row[0] if row else None


def record_departure(conn, aircraft_id, departed_at):
    conn.execute(QUERIES.upsert_departure, (aircraft_id, departed_at))
    conn.commit()


def close_conflict(conn, conflict_id, aircraft_id, resolved_at):
    """OPEN -> RESOLVED. Returns True if it was open (and belongs to this plane)."""
    cursor = conn.execute(
        QUERIES.resolve_conflict,
        (resolved_at, conflict_id, aircraft_id),
    )
    conn.commit()
    return cursor.rowcount == 1


# --- emergencies (REQ-RAD-022): same workflow as conflicts ---

def insert_emergency(conn, emergency_id, aircraft_id, reason, opened_at):
    """Save a new OPEN emergency. ValueError if this plane already has this reason open."""
    if conn.execute(QUERIES.check_open_emergency_by_reason, (aircraft_id, reason)).fetchone():
        raise ValueError(f"aircraft {aircraft_id} already has an open {reason} emergency")
    try:
        conn.execute(QUERIES.insert_emergency, (emergency_id, aircraft_id, reason, opened_at))
    except sqlite3.IntegrityError:
        raise ValueError(f"emergency {emergency_id} already exists")
    conn.commit()


def select_emergencies(conn, status=None):
    """Every emergency (or only those with this status) as dicts, oldest first."""
    if status:
        rows = conn.execute(QUERIES.select_emergencies_by_status, (status,))
    else:
        rows = conn.execute(QUERIES.select_all_emergencies)
    return [dict(zip(EMERGENCY_COLUMNS, row)) for row in rows]


def latest_flight_emergency(conn, aircraft_id, reason):
    """The status of this plane's newest emergency with this reason since it last departed, or None."""
    row = conn.execute(QUERIES.select_latest_flight_emergency, (aircraft_id, reason, aircraft_id)).fetchone()
    return row[0] if row else None


def close_emergency(conn, emergency_id, aircraft_id, resolved_at):
    """OPEN -> RESOLVED. Returns True if it was open (and belongs to this plane)."""
    cursor = conn.execute(QUERIES.resolve_emergency, (resolved_at, emergency_id, aircraft_id))
    conn.commit()
    return cursor.rowcount == 1


# --- runway timers (REQ-RAD-019) ---

def insert_runway_timer(conn, timer_key, aircraft_id, runway_id, request, assigned_at):
    """Start a wait. Returns False if this assignment already has one."""
    cursor = conn.execute(
        QUERIES.insert_runway_timer,
        (timer_key, aircraft_id, runway_id, request, assigned_at),
    )
    conn.commit()
    return cursor.rowcount == 1


def select_due_timers(conn, assigned_before):
    """Unfinished waits that started at or before `assigned_before` (TIME_FORMAT text sorts by time)."""
    rows = conn.execute(QUERIES.select_due_runway_timers, (assigned_before,))
    return [dict(zip(TIMER_COLUMNS, row)) for row in rows]


def finish_runway_timer(conn, timer_key):
    conn.execute(QUERIES.mark_runway_timer_done, (timer_key,))
    conn.commit()