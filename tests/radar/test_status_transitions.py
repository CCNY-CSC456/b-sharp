# REQ-RAD-021
# Automated tests for the airplane status transitions:
#   Flight --(landing runway assigned)--> Landing --(30s)--> Parked
#   Parked --(takeoff runway assigned)--> Departing --(30s)--> Flight
# CI runs these with: pytest tests/radar

import json
import sqlite3
from datetime import datetime, timedelta

import pytest

from src.radar.airplane import arg_cli as cli
from src.radar.airplane.aircraft_repo import QUERIES, create_aircraft, get_aircraft, init_db
from src.radar.airplane.models import AircraftTelemetry
from src.radar.airplane.monitor import tick
from src.radar.airplane.runway_requests import request_landing, request_takeoff
from src.radar.airplane.status import STATUS_CHANGED, change_status
from src.tower.messaging import db as tower_db

MEM = ":memory:"
OLD_TIME = datetime(2026, 1, 1, 12, 0, 0)
T0 = datetime(2026, 11, 19, 14, 0, 0)


def at(seconds):
    return lambda: T0 + timedelta(seconds=seconds)


def plane(aircraft_id="AA123", status="Flight", altitude=3000):
    return AircraftTelemetry(aircraft_id=aircraft_id, latitude=40.7, longitude=-73.8, altitude=altitude,
                             status=status, timestamp=OLD_TIME)


def setup(*planes):
    conn = init_db(MEM)
    for p in planes or (plane(),):
        create_aircraft(conn, p)
    return conn


def assigned(request, aircraft_id="AA123", runway_id="1", request_timestamp="2026-11-19T13:59:59"):
    return {"sender": "tower", "recipient": "radar", "content": json.dumps(
        {"type": "RUNWAY_ASSIGNED", "aircraft_id": aircraft_id, "runway_id": runway_id,
         "request": request, "request_timestamp": request_timestamp})}


def messages(sent, kind=None):
    parsed = [json.loads(raw) for raw in sent]
    return [m for m in parsed if kind is None or m["type"] == kind]


# --- the new status ---

def test_flight_is_a_status():
    assert plane(status="Flight").status == "Flight"


def test_flight_can_be_saved():
    conn = setup()
    assert get_aircraft(conn, "AA123").status == "Flight"


def test_an_old_radar_db_is_upgraded_to_allow_flight(tmp_path):
    # radar.db files made before this change refuse "Flight" (their CHECK only lists 3 statuses).
    path = str(tmp_path / "radar.db")
    old = sqlite3.connect(path)
    old_schema = QUERIES.create_aircraft_table.replace("'Flight', ", "")
    assert "'Flight'" not in old_schema
    old.execute(old_schema)
    old.execute(QUERIES.insert_aircraft, ("OLD1", 40.0, 70.0, 0, "Parked", "2026-01-01T12:00:00", "R1"))
    old.commit()
    old.close()
    conn = init_db(path)
    assert get_aircraft(conn, "OLD1").runway_id == "R1"            # data kept
    create_aircraft(conn, plane("NEW1"))                            # Flight now allowed
    assert get_aircraft(conn, "NEW1").status == "Flight"
    with pytest.raises(sqlite3.IntegrityError):                     # still refuses nonsense
        conn.execute(QUERIES.update_aircraft_status, ("Hovering", "2026-01-01T12:00:00", "OLD1"))


def test_upgrading_twice_changes_nothing(tmp_path):
    path = str(tmp_path / "radar.db")
    conn = init_db(path)
    create_aircraft(conn, plane())
    conn.close()
    assert get_aircraft(init_db(path), "AA123").status == "Flight"


# --- who may ask for a runway ---

def test_only_a_plane_in_flight_can_request_landing():
    conn = setup(plane("F1", "Flight"), plane("L1", "Landing"), plane("P1", "Parked", 0))
    request_landing(conn, "F1", send=lambda raw: None)
    request_landing(conn, "L1", send=lambda raw: None)   # already Landing: asking again is fine (e.g. after NO_RUNWAY)
    with pytest.raises(ValueError, match="P1 is Parked; only a plane in Flight can request landing"):
        request_landing(conn, "P1", send=lambda raw: None)


def test_only_a_parked_plane_can_request_takeoff():
    conn = setup(plane("F1", "Flight"), plane("D1", "Departing", 0), plane("P1", "Parked", 0))
    request_takeoff(conn, "P1", send=lambda raw: None)
    request_takeoff(conn, "D1", send=lambda raw: None)   # already Departing: asking again is fine
    with pytest.raises(ValueError, match="F1 is Flight; only a Parked plane can request takeoff"):
        request_takeoff(conn, "F1", send=lambda raw: None)


# --- change_status ---

def test_change_status_saves_tells_tower_and_says_what_happened():
    conn = setup()
    sent = []
    line = change_status(conn, "AA123", "Landing", send=sent.append, clock=at(0), runway_id="1", ends_at=at(30)())
    assert line == "AA123: status Flight -> Landing (runway 1, until 14:00:30)"
    assert get_aircraft(conn, "AA123").status == "Landing"
    assert messages(sent)[0] == {"type": STATUS_CHANGED, "aircraft_id": "AA123", "old_status": "Flight",
                                 "new_status": "Landing", "runway_id": "1",
                                 "transition_ends_at": "2026-11-19T14:00:30", "timestamp": "2026-11-19T14:00:00"}


def test_change_status_to_the_same_status_does_nothing():
    conn = setup()
    sent = []
    assert change_status(conn, "AA123", "Flight", send=sent.append, clock=at(0)) is None
    assert sent == []


# --- the full cycles, through radar's run loop ---

def test_landing_cycle_flight_landing_parked():
    conn = setup()
    request_landing(conn, "AA123", send=lambda raw: None)
    inbox = [assigned("REQUEST_LANDING")]
    sent = []
    results = tick(conn, get=lambda: inbox, send=sent.append, clock=at(0))
    assert "AA123: status Flight -> Landing (runway 1, until 14:00:30)" in results
    assert get_aircraft(conn, "AA123").status == "Landing"
    assert [m["type"] for m in messages(sent)] == [STATUS_CHANGED, "AIRCRAFT_INFO"]
    assert messages(sent, "AIRCRAFT_INFO")[0]["status"] == "Landing"   # command's map colors it as arriving

    sent.clear()
    tick(conn, get=lambda: inbox, send=sent.append, clock=at(29))
    assert get_aircraft(conn, "AA123").status == "Landing"              # still in the 30s window

    results = tick(conn, get=lambda: inbox, send=sent.append, clock=at(30))
    assert "AA123: status Landing -> Parked" in results
    assert [m["type"] for m in messages(sent)] == ["LANDED", "PARKED", STATUS_CHANGED, "AIRCRAFT_INFO"]
    landed = get_aircraft(conn, "AA123")
    assert (landed.status, landed.altitude, landed.runway_id) == ("Parked", 0, None)


def test_departing_cycle_parked_departing_flight():
    conn = setup(plane(status="Parked", altitude=0))
    request_takeoff(conn, "AA123", send=lambda raw: None)
    inbox = [assigned("REQUEST_TAKEOFF")]
    sent = []
    results = tick(conn, get=lambda: inbox, send=sent.append, clock=at(0))
    assert "AA123: status Parked -> Departing (runway 1, until 14:00:30)" in results
    assert [m["type"] for m in messages(sent)] == [STATUS_CHANGED, "AIRCRAFT_INFO"]

    sent.clear()
    results = tick(conn, get=lambda: inbox, send=sent.append, clock=at(30))
    assert "AA123: status Departing -> Flight" in results
    # No AIRCRAFT_INFO after DEPARTED: tower has just taken the plane off its map.
    assert [m["type"] for m in messages(sent)] == ["DEPARTED", STATUS_CHANGED]
    flying = get_aircraft(conn, "AA123")
    assert (flying.status, flying.runway_id) == ("Flight", None)


def test_full_round_trip_flight_to_flight():
    conn = setup()
    inbox = []
    request_landing(conn, "AA123", send=lambda raw: None)
    inbox.append(assigned("REQUEST_LANDING", request_timestamp="2026-11-19T13:59:00"))
    for second in (0, 30):
        tick(conn, get=lambda: inbox, send=lambda raw: None, clock=at(second))
    request_takeoff(conn, "AA123", send=lambda raw: None)
    inbox.append(assigned("REQUEST_TAKEOFF", request_timestamp="2026-11-19T14:00:40"))
    seen = []
    for second in (40, 70):
        tick(conn, get=lambda: inbox, send=lambda raw: None, clock=at(second))
        seen.append(get_aircraft(conn, "AA123").status)
    assert seen == ["Departing", "Flight"]


# --- the CLI: create offers every status, and runway requests check it ---

class _NonClosingConnection:
    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def close(self):
        pass


def _wire(monkeypatch, tmp_path):
    conn = _NonClosingConnection(init_db(MEM))
    monkeypatch.setattr(tower_db, "DB", str(tmp_path / "messages.db"))
    monkeypatch.setattr(cli, "init_db", lambda _path: conn)
    return conn


@pytest.mark.parametrize("typed, saved", [("flight", "Flight"), ("Flight", "Flight"), ("landing", "Landing"),
                                          ("parked", "Parked"), ("departing", "Departing")])
def test_create_command_accepts_all_four_statuses(tmp_path, monkeypatch, typed, saved):
    conn = _wire(monkeypatch, tmp_path)
    cli.main(["shim", "create", "F9", "40.6", "-73.7", "3000", typed])
    assert get_aircraft(conn, "F9").status == saved


def test_create_command_still_refuses_other_statuses(tmp_path, monkeypatch, capsys):
    conn = _wire(monkeypatch, tmp_path)
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["shim", "create", "F9", "40.6", "-73.7", "3000", "hovering"])
    assert exc_info.value.code == 2
    assert "Expected one of: Flight, Landing, Parked, Departing" in capsys.readouterr().err
    assert get_aircraft(conn, "F9") is None


def test_cli_refuses_a_runway_request_from_the_wrong_status(tmp_path, monkeypatch, capsys):
    conn = _wire(monkeypatch, tmp_path)
    create_aircraft(conn, plane("P1", "Parked", 0))
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["shim", "request-landing", "P1"])
    assert exc_info.value.code == 1
    assert "P1 is Parked; only a plane in Flight can request landing" in capsys.readouterr().out
    tower_db.init_db()
    assert tower_db.get_messages("tower") == []                 # nothing was sent


def test_a_plane_created_landing_can_land_and_one_created_departing_can_depart():
    conn = setup(plane("L1", "Landing"), plane("D1", "Departing", 0))
    inbox = [assigned("REQUEST_LANDING", "L1", "1"), assigned("REQUEST_TAKEOFF", "D1", "2")]
    request_landing(conn, "L1", send=lambda raw: None)
    request_takeoff(conn, "D1", send=lambda raw: None)
    tick(conn, get=lambda: inbox, send=lambda raw: None, clock=at(0))
    tick(conn, get=lambda: inbox, send=lambda raw: None, clock=at(30))
    assert get_aircraft(conn, "L1").status == "Parked"
    assert get_aircraft(conn, "D1").status == "Flight"
