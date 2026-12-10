# REQ-RAD-022
# Automated tests for radar's emergency signals (hijacking, sick passenger). CI runs these with: pytest tests/radar
# Same workflow as conflicts (test_conflicts.py). Every test uses an in-memory database and fake messaging,
# so tower doesn't need to run.

import json
from datetime import datetime, timedelta

import pytest

from src.radar.airplane import arg_cli as cli
from src.radar.airplane.aircraft_repo import create_aircraft, get_aircraft, init_db
from src.radar.airplane.conflicts import open_conflict
from src.radar.airplane.emergencies import (
    EMERGENCY_REASONS, REASON_TEXT, apply_emergency_resolutions, get_emergencies, open_emergency,
    send_open_emergencies,
)
from src.radar.airplane.mocking_radar import fake_emergency_resolved
from src.radar.airplane.models import AircraftTelemetry
from src.radar.airplane.monitor import tick
from src.radar.airplane.runway_requests import report_departed
from src.tower.messaging import db as tower_db

MEM = ":memory:"
OLD_TIME = datetime(2026, 1, 1, 12, 0, 0)
NOW = datetime(2026, 12, 10, 14, 0, 0)


def plane(aircraft_id="AA123"):
    return AircraftTelemetry(aircraft_id=aircraft_id, latitude=40.77, longitude=-73.87, altitude=2000,
                             status="Landing", timestamp=OLD_TIME)


def setup(*ids):
    conn = init_db(MEM)
    for aircraft_id in ids or ("AA123",):
        create_aircraft(conn, plane(aircraft_id))
    return conn


def from_tower(payload):
    return {"sender": "tower", "recipient": "radar", "content": json.dumps(payload)}


def resolved(reason="Hijacking", aircraft_id="AA123", emergency_id=7, timestamp="2026-12-10T14:00:05"):
    return from_tower({"type": "EMERGENCY_RESOLVED", "emergency_id": emergency_id, "aircraft_id": aircraft_id,
                       "reason": reason, "timestamp": timestamp})


# --- opening an emergency ---

def test_the_two_emergencies_and_the_text_sent_to_tower():
    assert set(EMERGENCY_REASONS) == {"HIJACKING", "SICK_PASSENGER"}
    assert REASON_TEXT == {"HIJACKING": "Hijacking", "SICK_PASSENGER": "Sick Passenger"}


def test_open_emergency_records_it():
    conn = setup()
    emergency = open_emergency(conn, "AA123", "HIJACKING", clock=lambda: NOW)
    assert emergency["aircraft_id"] == "AA123"
    assert emergency["reason"] == "HIJACKING"
    assert emergency["status"] == "OPEN"
    assert get_emergencies(conn) == [emergency]


def test_open_emergency_rejects_unknown_plane_and_reason():
    conn = setup()
    with pytest.raises(ValueError, match="does not exist"):
        open_emergency(conn, "NOPE", "HIJACKING")
    with pytest.raises(ValueError, match="reason"):
        open_emergency(conn, "AA123", "LOW_FUEL")   # a conflict, not an emergency
    assert get_emergencies(conn) == []


def test_same_emergency_twice_while_open_is_refused():
    conn = setup()
    open_emergency(conn, "AA123", "SICK_PASSENGER", clock=lambda: NOW)
    with pytest.raises(ValueError, match="already has an open"):
        open_emergency(conn, "AA123", "SICK_PASSENGER", clock=lambda: NOW)


def test_same_emergency_again_this_flight_is_refused_but_allowed_after_departing():
    conn = setup()
    open_emergency(conn, "AA123", "HIJACKING", clock=lambda: NOW)
    apply_emergency_resolutions(conn, [resolved()], send=lambda raw: None, clock=lambda: NOW)
    with pytest.raises(ValueError, match="already reported HIJACKING for this flight"):
        open_emergency(conn, "AA123", "HIJACKING", clock=lambda: NOW + timedelta(seconds=5))
    report_departed(conn, "AA123", send=lambda raw: None, clock=lambda: NOW + timedelta(seconds=10))
    again = open_emergency(conn, "AA123", "HIJACKING", clock=lambda: NOW + timedelta(seconds=20))
    assert again["status"] == "OPEN"


# --- sending (once per call; the run loop calls it every second) ---

def test_send_matches_the_emergency_message_and_includes_a_warning():
    conn = setup()
    open_emergency(conn, "AA123", "SICK_PASSENGER", clock=lambda: OLD_TIME)
    sent = []
    send_open_emergencies(conn, send=sent.append, clock=lambda: NOW)
    message = json.loads(sent[0])
    assert message == {
        "type": "EMERGENCY", "aircraft_id": "AA123", "reason": "Sick Passenger",
        "timestamp": "2026-12-10T14:00:00",
        "warning": "EMERGENCY: AA123 has a sick passenger who needs medical help",   # never just a flag
    }


def test_send_repeats_every_call_until_resolved():
    conn = setup()
    open_emergency(conn, "AA123", "HIJACKING", clock=lambda: NOW)
    sent = []
    for second in range(3):
        send_open_emergencies(conn, send=sent.append, clock=lambda: NOW + timedelta(seconds=second))
    assert [json.loads(raw)["timestamp"] for raw in sent] == [
        "2026-12-10T14:00:00", "2026-12-10T14:00:01", "2026-12-10T14:00:02"]
    apply_emergency_resolutions(conn, [resolved()], send=lambda raw: None, clock=lambda: NOW)
    send_open_emergencies(conn, send=sent.append, clock=lambda: NOW)
    assert len(sent) == 3   # stopped


def test_send_one_message_per_open_emergency_for_many_planes():
    ids = [f"P{n}" for n in range(50)]
    conn = setup(*ids)
    for aircraft_id in ids:
        open_emergency(conn, aircraft_id, "SICK_PASSENGER", clock=lambda: NOW)
    sent = []
    send_open_emergencies(conn, send=sent.append, clock=lambda: NOW)
    assert sorted(json.loads(raw)["aircraft_id"] for raw in sent) == sorted(ids)


# --- tower's EMERGENCY_RESOLVED ---

def test_resolution_closes_the_emergency_and_updates_the_plane():
    conn = setup()
    open_emergency(conn, "AA123", "HIJACKING", clock=lambda: OLD_TIME)
    sent = []
    results = apply_emergency_resolutions(conn, [resolved()], send=sent.append, clock=lambda: NOW)
    assert results == ["AA123: emergency HIJACKING resolved by tower"]
    [closed] = get_emergencies(conn)
    assert closed["status"] == "RESOLVED"
    assert closed["resolved_at"] == "2026-12-10T14:00:00"
    assert get_aircraft(conn, "AA123").timestamp == NOW       # "Update Aircraft data"
    assert json.loads(sent[0])["type"] == "AIRCRAFT_INFO"     # tower gets the updated plane


def test_resolution_only_closes_the_matching_reason():
    conn = setup()
    open_emergency(conn, "AA123", "HIJACKING", clock=lambda: NOW)
    open_emergency(conn, "AA123", "SICK_PASSENGER", clock=lambda: NOW)
    apply_emergency_resolutions(conn, [resolved("Sick Passenger")], send=lambda raw: None, clock=lambda: NOW)
    assert [e["reason"] for e in get_emergencies(conn, status="OPEN")] == ["HIJACKING"]


def test_each_resolution_is_applied_once():
    conn = setup()
    open_emergency(conn, "AA123", "HIJACKING", clock=lambda: NOW)
    inbox = [resolved()]
    apply_emergency_resolutions(conn, inbox, send=lambda raw: None, clock=lambda: NOW)
    assert apply_emergency_resolutions(conn, inbox, send=lambda raw: None, clock=lambda: NOW) == []


def test_resolution_ignores_bad_or_mismatched_messages():
    conn = setup("AA123", "BB456")
    open_emergency(conn, "AA123", "HIJACKING", clock=lambda: NOW)
    inbox = [
        resolved(aircraft_id="BB456"),                     # wrong plane
        resolved(reason="Sick Passenger"),                 # wrong reason
        resolved(reason="HIJACKING"),                      # radar's code, not the message text
        {**resolved(), "sender": "command"},               # only tower resolves
        from_tower({"type": "CONFLICT_RESOLVED", "aircraft_id": "AA123", "reason": "Hijacking"}),  # wrong type
        {"sender": "tower", "recipient": "radar", "content": "hello"},
    ]
    assert apply_emergency_resolutions(conn, inbox, send=lambda raw: None, clock=lambda: NOW) == []
    assert get_emergencies(conn)[0]["status"] == "OPEN"


def test_fake_resolution_is_understood_by_radar():
    conn = setup()
    emergency = open_emergency(conn, "AA123", "SICK_PASSENGER", clock=lambda: NOW)
    inbox = []
    fake_emergency_resolved(emergency, send=lambda raw: inbox.append(
        {"sender": "tower", "recipient": "radar", "content": raw}), clock=lambda: NOW)
    assert apply_emergency_resolutions(conn, inbox, send=lambda raw: None, clock=lambda: NOW) == [
        "AA123: emergency SICK_PASSENGER resolved by tower"]


# --- the run loop ---

def test_tick_sends_emergencies_before_conflicts_and_stops_after_resolution():
    conn = setup()
    open_conflict(conn, "AA123", "LOW_FUEL", clock=lambda: NOW)
    open_emergency(conn, "AA123", "HIJACKING", clock=lambda: NOW)
    inbox, sent = [], []
    results = tick(conn, get=lambda: inbox, send=sent.append, clock=lambda: NOW)
    assert [json.loads(raw)["type"] for raw in sent] == ["EMERGENCY", "CONFLICT"]
    assert results == ["!!! sent 1 EMERGENCY signal(s): AA123 Hijacking",
                       "sent 1 conflict signal(s): AA123 Low on Gas"]

    inbox.append(resolved(timestamp="2026-12-10T14:00:01"))
    sent.clear()
    results = tick(conn, get=lambda: inbox, send=sent.append, clock=lambda: NOW + timedelta(seconds=1))
    assert results[0] == "AA123: emergency HIJACKING resolved by tower"
    assert "EMERGENCY" not in [json.loads(raw)["type"] for raw in sent]


# --- the CLI ---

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
    create_aircraft(conn, plane())
    return conn


@pytest.mark.parametrize("typed, code", [
    ("1", "HIJACKING"), ("2", "SICK_PASSENGER"), ("hijacking", "HIJACKING"),
    ("sick passenger", "SICK_PASSENGER"), ("Sick-Passenger", "SICK_PASSENGER"),
])
def test_cli_report_emergency_accepts_number_or_name(tmp_path, monkeypatch, capsys, typed, code):
    conn = _wire(monkeypatch, tmp_path)
    cli.main(["shim", "report-emergency", "AA123", typed])
    assert [e["reason"] for e in get_emergencies(conn)] == [code]
    out = capsys.readouterr().out
    assert f"!!! EMERGENCY: {code} on AA123 !!!" in out


def test_cli_report_emergency_with_flags_then_list(tmp_path, monkeypatch, capsys):
    _wire(monkeypatch, tmp_path)
    cli.main(["shim", "emergencies"])
    assert "No emergencies" in capsys.readouterr().out
    cli.main(["shim", "report-emergency", "--aircraft-id", "AA123", "--reason", "hijacking"])
    assert "AA123 has been hijacked" in capsys.readouterr().out
    cli.main(["shim", "emergencies"])
    out = capsys.readouterr().out
    assert "HIJACKING" in out and "OPEN" in out


def test_cli_report_emergency_errors(tmp_path, monkeypatch, capsys):
    _wire(monkeypatch, tmp_path)
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["shim", "report-emergency", "NOPE", "1"])
    assert exc_info.value.code == 1
    assert "does not exist" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc_info:   # argparse rejects an unknown reason
        cli.main(["shim", "report-emergency", "AA123", "3"])
    assert exc_info.value.code == 2
