# REQ-TOW-016
# Automated tests: a plane only gets a landing runway when it is over or near the airport.
# These use the real schema / queries and the real messaging service on a throwaway messages.db.

import json
import sqlite3

import pytest

from src.tower.airport.airport_repo import create_airport, create_tables, get_airport, get_assigned_runway
from src.tower.airport.coordinates import MAGIC_CONVERSION_CONSTANT, in_bounds, landing_zone
from src.tower.airport.scheduler import TowerScheduler
from src.tower.messaging import db as tower_db
from src.tower.module.constants import (
    AIRCRAFT_INFO, APPROACH_MARGIN_M, NO_RUNWAY, REQUEST_LANDING, REQUEST_TAKEOFF,
    RUNWAY_ASSIGNED, TOO_FAR_TO_LAND,
)

JFK_LAT, JFK_LON, PERIMETER = 40.6413, -73.7781, 21000


@pytest.fixture(autouse=True)
def throwaway_messages(tmp_path, monkeypatch):
    monkeypatch.setattr(tower_db, "DB", str(tmp_path / "messages.db"))
    tower_db.init_db()


@pytest.fixture
def tower():
    conn = sqlite3.connect(":memory:")
    create_tables(conn)
    create_airport(conn, "JFK", PERIMETER, JFK_LAT, JFK_LON)
    return conn


def radar_sends(message_type, aircraft_id, timestamp, **extra):
    tower_db.save_message("radar", "tower", json.dumps(
        {"type": message_type, "aircraft_id": aircraft_id, "timestamp": timestamp, **extra}))


def plane_at(aircraft_id, latitude, longitude, timestamp="2026-12-09T09:00:00", altitude=3000):
    radar_sends(AIRCRAFT_INFO, aircraft_id, timestamp, latitude=latitude, longitude=longitude,
                altitude=altitude, status="Approaching")


def cycle(conn):
    return TowerScheduler(conn, "JFK").run_cycle()


def of_type(recipient, kind):
    return [m for m in (json.loads(x["content"]) for x in tower_db.get_messages(recipient)) if m.get("type") == kind]


# --- the zone itself (no database) ---

def test_airport_center_is_in_its_landing_zone():
    assert in_bounds(landing_zone(PERIMETER, JFK_LAT, JFK_LON), JFK_LAT, JFK_LON)


def test_landing_zone_reaches_the_approach_margin_past_the_airport():
    zone = landing_zone(PERIMETER, JFK_LAT, JFK_LON)
    half_side_m = PERIMETER / 8 + APPROACH_MARGIN_M
    assert zone["lat_max"] - JFK_LAT == pytest.approx(half_side_m / MAGIC_CONVERSION_CONSTANT)
    assert zone["lat_min"] < JFK_LAT < zone["lat_max"]
    assert zone["lon_min"] < JFK_LON < zone["lon_max"]


def test_point_far_from_the_airport_is_outside_the_zone():
    zone = landing_zone(PERIMETER, JFK_LAT, JFK_LON)
    assert not in_bounds(zone, JFK_LAT + 1.0, JFK_LON)
    assert not in_bounds(zone, JFK_LAT, JFK_LON - 1.0)


def test_zone_edge_counts_as_inside():
    zone = landing_zone(PERIMETER, JFK_LAT, JFK_LON)
    assert in_bounds(zone, zone["lat_max"], zone["lon_min"])


def test_get_airport_returns_its_center_and_perimeter(tower):
    assert get_airport(tower, "JFK") == {"airport_id": "JFK", "perimeter": PERIMETER,
                                          "latitude": JFK_LAT, "longitude": JFK_LON}
    assert get_airport(tower, "NOPE") is None


# --- the scheduler ---

def test_plane_over_the_airport_is_cleared_to_land(tower):
    plane_at("A1", JFK_LAT, JFK_LON)
    radar_sends(REQUEST_LANDING, "A1", "2026-12-09T09:00:01")
    cycle(tower)
    assert get_assigned_runway(tower, "JFK", "A1") is not None
    assert of_type("radar", TOO_FAR_TO_LAND) == []


def test_plane_far_away_is_not_given_a_landing_runway(tower):
    plane_at("A1", JFK_LAT + 1.0, JFK_LON)  # about 111 km north
    radar_sends(REQUEST_LANDING, "A1", "2026-12-09T09:00:01")
    summary = cycle(tower)
    assert get_assigned_runway(tower, "JFK", "A1") is None
    assert of_type("radar", RUNWAY_ASSIGNED) == []
    assert summary.queued_requests == ["A1"]  # it waits in the queue; radar doesn't have to ask again


def test_far_plane_is_told_once_to_radar_and_command(tower):
    plane_at("A1", JFK_LAT + 1.0, JFK_LON)
    radar_sends(REQUEST_LANDING, "A1", "2026-12-09T09:00:01")
    cycle(tower)
    cycle(tower)
    for recipient in ("radar", "command"):
        told = of_type(recipient, TOO_FAR_TO_LAND)
        assert len(told) == 1
        assert told[0]["aircraft_id"] == "A1"
        assert told[0]["request"] == REQUEST_LANDING
        assert told[0]["request_timestamp"] == "2026-12-09T09:00:01"
        assert told[0]["landing_zone"] == landing_zone(PERIMETER, JFK_LAT, JFK_LON)
    assert of_type("radar", NO_RUNWAY) == []  # it isn't waiting for a runway, it's waiting to get close


def test_far_plane_is_cleared_once_it_moves_into_the_zone(tower):
    plane_at("A1", JFK_LAT + 1.0, JFK_LON)
    radar_sends(REQUEST_LANDING, "A1", "2026-12-09T09:00:01")
    cycle(tower)
    plane_at("A1", JFK_LAT + 0.05, JFK_LON, timestamp="2026-12-09T09:05:00")  # radar set-position
    summary = cycle(tower)
    assert get_assigned_runway(tower, "JFK", "A1") is not None
    assert summary.queued_requests == []


def test_far_plane_does_not_hold_up_a_near_plane_behind_it(tower):
    plane_at("FAR", JFK_LAT + 1.0, JFK_LON)
    plane_at("NEAR", JFK_LAT, JFK_LON)
    radar_sends(REQUEST_LANDING, "FAR", "2026-12-09T09:00:01")
    radar_sends(REQUEST_LANDING, "NEAR", "2026-12-09T09:00:02")
    cycle(tower)
    assert get_assigned_runway(tower, "JFK", "NEAR") is not None
    assert get_assigned_runway(tower, "JFK", "FAR") is None


def test_plane_moved_one_separation_ring_away_can_still_land(tower):
    plane_at("A1", JFK_LAT + 0.11, JFK_LON + 0.11)  # where REQ-TOW-013 sends a plane first (MOVE_DEGREES)
    radar_sends(REQUEST_LANDING, "A1", "2026-12-09T09:00:01")
    cycle(tower)
    assert get_assigned_runway(tower, "JFK", "A1") is not None


def test_takeoff_is_not_checked(tower):
    plane_at("A1", JFK_LAT + 1.0, JFK_LON, altitude=0)
    radar_sends(REQUEST_TAKEOFF, "A1", "2026-12-09T09:00:01")
    cycle(tower)
    assert get_assigned_runway(tower, "JFK", "A1") is not None


def test_plane_with_no_known_position_is_still_cleared(tower):
    """Radar's create message always carries a position, so this only happens with hand-made inboxes."""
    radar_sends(REQUEST_LANDING, "A1", "2026-12-09T09:00:01")
    cycle(tower)
    assert get_assigned_runway(tower, "JFK", "A1") is not None


def test_terminal_describes_a_too_far_plane(tower):
    from src.tower.airport.__main__ import describe_result
    plane_at("A1", JFK_LAT + 1.0, JFK_LON)
    radar_sends(REQUEST_LANDING, "A1", "2026-12-09T09:00:01")
    (reply,) = cycle(tower).request_replies
    assert describe_result(reply) == "A1: too far from the airport to land, waiting until it gets closer (told radar and command)"
