# REQ-TOW-017
# Automated tests for emergencies: a plane with a hijacking or a sick passenger goes to the top of the landing queue.
# These use the real schema / queries and the real messaging service on a throwaway messages.db.

import json
import sqlite3

import pytest

from src.tower.module.constants import (
    CONFLICT, CONFLICT_RESOLVED, DEPARTED, EMERGENCY, EMERGENCY_RESOLVED, HIJACKING, LANDED, LATE_4_HOURS,
    LOW_ON_GAS, REQUEST_LANDING, REQUEST_TAKEOFF, RUNWAY_COUNT, SICK_PASSENGER,
)
from src.tower.airport.__main__ import describe_conflict
from src.tower.airport.airport_repo import create_airport, create_tables, get_conflicts
from src.tower.airport.scheduler import TowerScheduler
from src.tower.messaging import db as tower_db


@pytest.fixture(autouse=True)
def throwaway_messages(tmp_path, monkeypatch):
    monkeypatch.setattr(tower_db, "DB", str(tmp_path / "messages.db"))
    tower_db.init_db()


@pytest.fixture
def tower():
    conn = sqlite3.connect(":memory:")
    create_tables(conn)
    create_airport(conn, "JFK", 21000, 40.6413, -73.7781)
    return conn


def radar_sends(message_type, aircraft_id, timestamp, **extra):
    tower_db.save_message("radar", "tower", json.dumps(
        {"type": message_type, "aircraft_id": aircraft_id, "timestamp": timestamp, **extra}))


def emergency(aircraft_id, reason, timestamp):
    """Radar's EMERGENCY message, exactly as radar's emergencies.py (REQ-RAD-022) sends it."""
    radar_sends(EMERGENCY, aircraft_id, timestamp, reason=reason, warning=f"EMERGENCY: {aircraft_id} ...")


def conflict(aircraft_id, reason, timestamp):
    radar_sends(CONFLICT, aircraft_id, timestamp, reason=reason)


def cycle(conn):
    return TowerScheduler(conn, "JFK").run_cycle()


def of_type(recipient, kind):
    return [m for m in (json.loads(m["content"]) for m in tower_db.get_messages(recipient)) if m.get("type") == kind]


def queue_with(conn, *planes, timestamp="2026-11-19T09:00:00"):
    """Every runway taken, then these planes wait to land, in this order."""
    for n in range(RUNWAY_COUNT):
        radar_sends(REQUEST_LANDING, f"R{n}", "2026-11-19T08:00:00")
    cycle(conn)
    for plane in planes:
        radar_sends(REQUEST_LANDING, plane, timestamp)
    return cycle(conn).queued_requests


@pytest.mark.parametrize("reason", [HIJACKING, SICK_PASSENGER])
def test_emergency_goes_from_the_back_to_the_top_in_the_same_cycle(tower, reason):
    queue_with(tower, "Q1", "Q2", "Q3", "Q4", "Q5")
    emergency("Q5", reason, "2026-11-19T09:10:00")
    assert cycle(tower).queued_requests == ["Q5", "Q1", "Q2", "Q3", "Q4"]


def test_emergency_plane_gets_the_next_free_runway(tower):
    queue_with(tower, "Q1", "Q2", "Q3")
    emergency("Q3", HIJACKING, "2026-11-19T09:10:00")
    cycle(tower)
    radar_sends(LANDED, "R0", "2026-11-19T09:20:00")
    radar_sends("PARKED", "R0", "2026-11-19T09:21:00")
    summary = cycle(tower)
    assert summary.queued_requests == ["Q1", "Q2"]
    assert any(r.get("aircraft_id") == "Q3" and r["type"] == "RUNWAY_ASSIGNED" for r in summary.request_replies)


def test_emergencies_keep_their_order_at_the_top(tower):
    queue_with(tower, "Q1", "Q2", "Q3", "Q4", "Q5")
    emergency("Q4", SICK_PASSENGER, "2026-11-19T09:10:00")
    cycle(tower)
    emergency("Q5", HIJACKING, "2026-11-19T09:11:00")   # later: goes behind Q4, not in front of it
    assert cycle(tower).queued_requests == ["Q4", "Q5", "Q1", "Q2", "Q3"]


def test_two_emergencies_in_one_cycle_keep_the_order_radar_reported_them(tower):
    queue_with(tower, "Q1", "Q2", "Q3", "Q4", "Q5")
    emergency("Q5", HIJACKING, "2026-11-19T09:10:00")
    emergency("Q3", SICK_PASSENGER, "2026-11-19T09:10:01")
    assert cycle(tower).queued_requests == ["Q5", "Q3", "Q1", "Q2", "Q4"]


def test_a_conflict_never_moves_a_plane_above_an_emergency(tower):
    queue_with(tower, "Q1", "Q2", "Q3")
    emergency("Q1", HIJACKING, "2026-11-19T09:10:00")   # Q1 is already first: it stays there
    cycle(tower)
    conflict("Q3", LOW_ON_GAS, "2026-11-19T09:11:00")   # 3 places would take it to the very front
    assert cycle(tower).queued_requests == ["Q1", "Q3", "Q2"]


def test_conflict_and_emergency_in_the_same_cycle(tower):
    queue_with(tower, "Q1", "Q2", "Q3", "Q4", "Q5")
    conflict("Q4", LOW_ON_GAS, "2026-11-19T09:10:00")
    emergency("Q5", HIJACKING, "2026-11-19T09:10:00")
    assert cycle(tower).queued_requests == ["Q5", "Q4", "Q1", "Q2", "Q3"]


def test_second_emergency_for_a_plane_at_the_top_does_not_move_it_again(tower):
    queue_with(tower, "Q1", "Q2", "Q3")
    emergency("Q2", HIJACKING, "2026-11-19T09:10:00")
    emergency("Q3", HIJACKING, "2026-11-19T09:10:01")
    cycle(tower)
    emergency("Q2", SICK_PASSENGER, "2026-11-19T09:12:00")  # would put Q2 behind Q3 if it were moved again
    assert cycle(tower).queued_requests == ["Q2", "Q3", "Q1"]
    assert len(get_conflicts(tower, "JFK")) == 3


def test_repeats_every_second_count_once(tower):
    queue_with(tower, "Q1", "Q2", "Q3")
    for second in range(5):  # radar sends it every second until it hears EMERGENCY_RESOLVED
        emergency("Q3", HIJACKING, f"2026-11-19T09:10:0{second}")
        cycle(tower)
    assert len(get_conflicts(tower, "JFK")) == 1
    assert len(of_type("radar", EMERGENCY_RESOLVED)) == 1
    assert len(of_type("command", CONFLICT)) == 1


def test_radar_and_command_get_the_messages_they_expect(tower):
    queue_with(tower, "Q1", "Q2")
    emergency("Q2", SICK_PASSENGER, "2026-11-19T09:10:00")
    cycle(tower)
    [alert] = of_type("command", CONFLICT)
    assert alert == {"type": CONFLICT, "conflict_id": 1, "severity": 0, "aircraft_id": "Q2",
                     "reason": SICK_PASSENGER, "timestamp": "2026-11-19T09:10:00"}
    [to_radar] = of_type("radar", EMERGENCY_RESOLVED)
    assert {k: v for k, v in to_radar.items() if k != "timestamp"} == {
        "type": EMERGENCY_RESOLVED, "emergency_id": 1, "aircraft_id": "Q2", "reason": SICK_PASSENGER,
        "queue_position": 1}
    [cleared] = of_type("command", CONFLICT_RESOLVED)
    assert cleared == {"type": CONFLICT_RESOLVED, "conflict_id": 1, "severity": 0, "aircraft_id": "Q2",
                       "reason": SICK_PASSENGER, "queue_position": 1, "timestamp": to_radar["timestamp"]}
    assert of_type("radar", CONFLICT_RESOLVED) == []  # radar only listens for EMERGENCY_RESOLVED


def test_emergencies_and_conflicts_never_share_an_id(tower):
    queue_with(tower, "Q1", "Q2", "Q3")
    conflict("Q2", LATE_4_HOURS, "2026-11-19T09:10:00")
    emergency("Q3", HIJACKING, "2026-11-19T09:10:00")
    cycle(tower)
    ids = [m["conflict_id"] for m in of_type("command", CONFLICT)]
    assert sorted(ids) == [1, 2]


def test_emergency_before_the_plane_asks_waits_until_it_joins_the_queue(tower):
    queue_with(tower, "Q1", "Q2")
    emergency("Q3", HIJACKING, "2026-11-19T09:10:00")
    cycle(tower)
    assert of_type("radar", EMERGENCY_RESOLVED) == []          # not resolved yet: radar keeps sending
    assert [c["status"] for c in get_conflicts(tower, "JFK")] == ["PENDING"]
    radar_sends(REQUEST_LANDING, "Q3", "2026-11-19T09:20:00")
    assert cycle(tower).queued_requests == ["Q3", "Q1", "Q2"]
    assert [m["queue_position"] for m in of_type("radar", EMERGENCY_RESOLVED)] == [1]


def test_emergency_for_a_plane_with_a_runway_has_nothing_to_move(tower):
    radar_sends(REQUEST_LANDING, "A1", "2026-11-19T10:00:00")
    cycle(tower)
    emergency("A1", HIJACKING, "2026-11-19T10:01:00")
    cycle(tower)
    [resolved] = of_type("radar", EMERGENCY_RESOLVED)
    assert resolved["queue_position"] is None


def test_plane_queued_to_take_off_is_not_moved(tower):
    queue_with(tower, "Q1")
    radar_sends(LANDED, "R0", "2026-11-19T09:05:00")   # R0 landed but every runway is still taken
    radar_sends(REQUEST_TAKEOFF, "R0", "2026-11-19T09:06:00")
    cycle(tower)
    emergency("R0", SICK_PASSENGER, "2026-11-19T09:07:00")
    cycle(tower)
    assert len(of_type("radar", EMERGENCY_RESOLVED)) == 1  # resolved, so radar stops sending


def test_same_reason_on_a_later_flight_is_a_new_emergency(tower):
    queue_with(tower, "Q1", "Q2")
    emergency("Q2", HIJACKING, "2026-11-19T09:10:00")
    cycle(tower)
    radar_sends(DEPARTED, "Q2", "2026-11-19T09:30:00")
    cycle(tower)
    radar_sends(REQUEST_LANDING, "Q2", "2026-11-19T12:00:00")
    emergency("Q2", HIJACKING, "2026-11-19T12:01:00")
    cycle(tower)
    assert [c["first_reported_at"] for c in get_conflicts(tower, "JFK")] == ["2026-11-19T09:10:00",
                                                                           "2026-11-19T12:01:00"]


def test_an_old_flights_emergency_does_not_hold_the_top(tower):
    queue_with(tower, "Q1", "Q2")
    emergency("Q2", HIJACKING, "2026-11-19T09:10:00")
    cycle(tower)
    radar_sends(DEPARTED, "Q2", "2026-11-19T09:30:00")
    cycle(tower)
    radar_sends(REQUEST_LANDING, "Q2", "2026-11-19T12:00:00")   # new flight, no emergency: back of the queue
    radar_sends(REQUEST_LANDING, "Q3", "2026-11-19T12:00:01")
    cycle(tower)
    conflict("Q3", LOW_ON_GAS, "2026-11-19T12:01:00")
    assert cycle(tower).queued_requests == ["Q3", "Q1", "Q2"]


def test_unknown_reasons_are_ignored(tower):
    queue_with(tower, "Q1", "Q2")
    emergency("Q2", "hijacking", "2026-11-19T09:10:00")        # radar's exact strings only
    emergency("Q2", "Bird Strike", "2026-11-19T09:10:00")
    assert cycle(tower).queued_requests == ["Q1", "Q2"]
    assert get_conflicts(tower, "JFK") == []


def test_tower_terminal_shows_the_emergency(tower):
    queue_with(tower, "Q1", "Q2")
    emergency("Q2", HIJACKING, "2026-11-19T09:10:00")
    lines = [describe_conflict(change) for change in cycle(tower).conflict_changes]
    assert lines[0] == "!!! EMERGENCY 1: Q2 Hijacking, goes to the top of the landing queue (told command)"
    assert lines[1].startswith("!!! EMERGENCY 1: Q2 Hijacking resolved, now #1 in the queue")
