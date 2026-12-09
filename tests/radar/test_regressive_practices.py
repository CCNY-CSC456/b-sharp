##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->

# fresh new slop

# from src.radar.airplane.regressive_mocking import fake_unsafe_separation as fake_separation
# import src.radar.airplane.regressive_mocking as MOCK

### from test_set_position

# REQ-RAD-020
# Automated tests for changing a plane's position by hand. CI runs these with: pytest tests/radar
# Imagine testing this by hand in 12026 HE

import json
from datetime import datetime

import argparse # HACK
from contextlib import contextmanager

import pytest

from src.radar.airplane import fake_cli as fcli
from src.radar.airplane.aircraft_repo import (
  create_aircraft,
  get_aircraft,
  init_db,
  update_position
)
from src.radar.airplane.models import AircraftTelemetry
from src.tower.messaging import db as tower_db




OLD_TIME = datetime(2026, 1, 1, 12, 0, 0)



##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->
### from test_monitor

import json
import time
from datetime import datetime, timedelta

from src.radar.airplane import arg_cli as cli
from src.radar.airplane.aircraft_repo import create_aircraft, get_aircraft, init_db
from src.radar.airplane.conflicts import get_conflicts, open_conflict
from src.radar.airplane.models import AircraftTelemetry
from src.radar.airplane.monitor import run, tick
from src.tower.messaging import db as tower_db

MEM = ":memory:"
OLD_TIME = datetime(2026, 1, 1, 12, 0, 0)
T0 = datetime(2026, 11, 19, 14, 0, 0)


# def SHITTY_PLANE_MACRO(aircraft_id, status="Landing", latitude=40.7):
#     return AircraftTelemetry(
#       aircraft_id=aircraft_id,
#       latitude=latitude,
#       longitude=-73.8,
#       altitude=3000,
#       status=status,
#       timestamp=OLD_TIME
#     )

# nothing used the fact that status and latitude could be passed as parameters
def SHITTY_PLANE_MACRO(aircraft_id):
    return AircraftTelemetry(
      aircraft_id=aircraft_id,
      latitude=40.7,
      longitude=-73.8,
      altitude=3000,
      status="Landing",
      timestamp=OLD_TIME
    )


##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->

# def _open_seeded_db(db_path: Path, *planes: AircraftTelemetry):
#   conn = init_db(str(db_path))
#   try:
#     for plane in planes:
#       create_aircraft(conn, plane)
#   finally:
#     conn.close()

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->


@pytest.fixture
def db_conn():
    conn = init_db(MEM)
    try:
      yield conn
    finally:
      conn.close()

@pytest.fixture
def seeded_db_conn(db_conn):
    create_aircraft(db_conn, SHITTY_PLANE_MACRO("AA123"))
    return db_conn


@pytest.fixture
def radar_db_path(tmp_path):
    db_path = tmp_path / "radar.db"
    conn = init_db(str(db_path))
    try:
      yield db_path
    finally:
      conn.close()

@pytest.fixture
def tower_db_path(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(tower_db, "DB", str(db_path))
    return db_path



@contextmanager
def open_db(db_path):
    conn = init_db(str(db_path))
    try:
        yield conn
    finally:
        conn.close()

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->


### from test_monitor


def test_main_conflicts_output(radar_db_path, capsys):
    with open_db(radar_db_path) as conn:
        create_aircraft(conn, SHITTY_PLANE_MACRO("AA123"))
        open_conflict(conn, "AA123", "LATE_4H", clock=lambda: T0)

    cli.main(["--db", str(radar_db_path), "shim", "conflicts"])
    out = capsys.readouterr().out
    assert "AA123" in out
    assert "LATE_4H" in out
    assert "OPEN" in out

def test_get_conflicts_empty_and_open(db_conn):
    assert get_conflicts(db_conn) == []
    create_aircraft(db_conn, SHITTY_PLANE_MACRO("AA123"))
    conflict  = open_conflict(db_conn, "AA123", "LATE_4H", clock=lambda: T0)
    conflicts = get_conflicts(db_conn)
    assert len(conflicts) == 1
    assert conflicts[0]["conflict_id"] == conflict["conflict_id"]
    assert conflicts[0]["reason"] == "LATE_4H"
    assert conflicts[0]["status"] == "OPEN"


def test_tick_applies_unsafe_separation_and_conflict_resolved(tower_db_path, seeded_db_conn):
    conflict = open_conflict(seeded_db_conn, "AA123", "LOW_FUEL", clock=lambda: T0)

    fcli.fake_unsafe_separation("AA123", 41.0, -74.0)
    fcli.fake_conflict_resolved(conflict)

    from src.radar.airplane.runway_requests import read_radar_inbox, send_to_tower

    tick(seeded_db_conn, get=read_radar_inbox, send=send_to_tower, clock=lambda: T0)

    assert get_aircraft(seeded_db_conn, "AA123").latitude == 41.0
    assert get_conflicts(seeded_db_conn)[0]["status"] == "RESOLVED"


def test_fake_cli_handlers_accept_explicit_args(tower_db_path, capsys, seeded_db_conn):
    conflict = open_conflict(seeded_db_conn, "AA123", "LOW_FUEL", clock=lambda: T0)

    sep_args = argparse.Namespace(
        command="fake-unsafe-separation",
        json_payload=None,
        interactive=False,
        aircraft_id="AA123",
        pos_aircraft_id=None,
        latitude=41.0,
        pos_latitude=None,
        longitude=-74.0,
        pos_longitude=None,
    )
    fcli.cmd_fake_unsafe_separation(seeded_db_conn, sep_args)

    resolved_args = argparse.Namespace(
        command="fake-conflict-resolved",
        json_payload=None,
        interactive=False,
        conflict_id=conflict["conflict_id"],
        pos_conflict_id=None,
    )
    fcli.cmd_fake_conflict_resolved(seeded_db_conn, resolved_args)

    out = capsys.readouterr().out
    assert "move AA123 to (41.0, -74.0)" in out
    assert f"resolved {conflict['conflict_id']}" in out


##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->

def test_run_stops_cleanly_on_ctrl_c(db_conn):
    lines = []

    def sleep(seconds):
        raise KeyboardInterrupt

    run(db_conn, get=lambda: [], send=lambda raw: None, clock=lambda: T0, sleep=sleep, out=lines.append)
    assert lines[-1] == "Radar stopped."

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->

### Domain & Validation Tests

# @pytest.mark.parametrize(
#     ("run_case", "match_pattern"),
#     [
#         (
#             lambda conn: update_position(conn, "NOPE", 40.0, 70.0),
#             "aircraft NOPE does not exist",
#         ),
#         (
#             lambda conn: (
#                 create_aircraft(conn, SHITTY_PLANE_MACRO("AA123")),
#                 update_position(conn, "AA123", 100.0, 70.0),
#             ),
#             "latitude must be between -90 and 90",
#         ),
#         (
#             lambda conn: open_conflict(conn, "NOPE", "LOW_FUEL"),
#             "aircraft NOPE does not exist",
#         ),
#     ],
#     ids=[
#         "update_position_unknown_aircraft",
#         "update_position_out_of_range_latitude",
#         "open_conflict_unknown_aircraft",
#     ],
# )
# def test_domain_value_errors(db_conn, run_case, match_pattern):
#     with pytest.raises(ValueError, match=match_pattern):
#         run_case(db_conn)


## NOTE: the above jankier looking parameterization is ostentiably the same as these
def test_update_position_rejects_unknown_aircraft(db_conn):
    with pytest.raises(ValueError, match="aircraft NOPE does not exist"):
        update_position(db_conn, "NOPE", 40.0, 70.0)


def test_update_position_rejects_out_of_range_latitude(seeded_db_conn):
    with pytest.raises(ValueError, match="latitude must be between -90 and 90"):
        update_position(seeded_db_conn, "AA123", 100.0, 70.0)


def test_open_conflict_rejects_unknown_aircraft(db_conn):
    with pytest.raises(ValueError, match="aircraft NOPE does not exist"):
        open_conflict(db_conn, "NOPE", "LOW_FUEL")
## where these are less lines and I guess better... bur wait, did the original
# versions of these tests use the update_position & open_conflict directly?
# eh, whatever

def test_resolve_params_missing_required_field():
    spec = cli._COMMAND_SPEC_BY_NAME["report-conflict"]
    args = argparse.Namespace(
        command="report-conflict",
        json_payload=None,
        aircraft_id=None,
        pos_aircraft_id=None,
        reason="1",
        pos_reason=None,
    )
    with pytest.raises(ValueError, match="Missing required value"):
        cli.resolve_param_sets(args, spec)

### Focused cli.main() Entry-Point & Exit-Code Tests

def test_main_set_position_updates_db_and_notifies_tower(radar_db_path, tower_db_path, capsys):
    with open_db(radar_db_path) as conn:
        create_aircraft(conn, SHITTY_PLANE_MACRO("AA123"))

    cli.main(["--db", str(radar_db_path), "shim", "set-position", "AA123", "40.5", "-73.25"])

    with open_db(radar_db_path) as check_conn:
        plane = get_aircraft(check_conn, "AA123")

    assert (plane.latitude, plane.longitude) == (40.5, -73.25)
    assert plane.timestamp > OLD_TIME
    assert "Moved AA123 to (40.5, -73.25) and sent the update to tower." in capsys.readouterr().out

def test_main_exits_1_on_domain_value_error(radar_db_path, tower_db_path, capsys):
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--db", str(radar_db_path), "shim", "set-position", "NOPE", "40", "70"])

    assert exc_info.value.code == 1
    assert "aircraft NOPE does not exist" in capsys.readouterr().out




##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->