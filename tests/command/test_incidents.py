"""REQ-OPS-008: record freshness and independent feed recovery."""
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from src.command.dashboard import app
from src.command.incidents import add_freshness
from src.radar.airplane.aircraft_repo import init_db, now, touch_aircraft
from src.radar.airplane.create_airplane import create_airplane
from src.tower.messaging import db


NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize("seconds,status,expected", [
    (14, "Landing", "recent"), (15, "Landing", "old"), (90, "Departing", "old"),
    (200, "Parked", "parked"), (-30, "Landing", "unknown"), (None, "Landing", "unknown"),
])
def test_source_time_independent_of_new_read(seconds, status, expected, monkeypatch):
    monkeypatch.delenv("COMMAND_STALE_SECONDS", raising=False)
    stamp = (NOW - timedelta(seconds=seconds)).isoformat() if seconds is not None else "bad-time"
    plane = dict(status=status, timestamp=stamp)
    snapshot = add_freshness(dict(observed_at=NOW.isoformat(), aircraft=[plane]), NOW)
    assert plane["record_freshness"] == expected
    assert plane["timestamp"] == stamp
    assert snapshot["stale_after_seconds"] == 15


def test_legacy_clock_and_custom_limit(monkeypatch):
    monkeypatch.setenv("COMMAND_STALE_SECONDS", "5")
    stamp = (NOW - timedelta(seconds=6)).astimezone().replace(tzinfo=None).isoformat()
    plane = dict(timestamp=stamp, status="Landing")
    assert add_freshness(dict(aircraft=[plane]), NOW)["stale_after_seconds"] == 5
    assert plane["record_freshness"] == "old"
    monkeypatch.setenv("COMMAND_STALE_SECONDS", "bad")
    assert add_freshness(dict(aircraft=[plane]), NOW)["stale_after_seconds"] == 15
    assert plane["record_freshness"] == "recent"


def test_partial_radar_outage_and_recovery(assignments_database, tmp_path, monkeypatch):
    radar_path = tmp_path / "radar.db"
    monkeypatch.setenv("COMMAND_RADAR_DB", str(radar_path))
    monkeypatch.setenv("COMMAND_STALE_SECONDS", "15")
    monkeypatch.setattr(db, "DB", str(tmp_path / "messages.db"))

    with closing(init_db(radar_path)) as radar, TestClient(app) as client:
        create_airplane(radar, "AA123", 40.66, -73.80, 3000, "Landing")
        create_airplane(radar, "BA456", 40.67, -73.81, 3500, "Landing")
        touch_aircraft(radar, "AA123", clock=lambda: now() - timedelta(seconds=30))

        def freshness():
            response = client.get("/api/aircraft")
            assert response.status_code == 200
            return {p["aircraft_id"]: p["record_freshness"] for p in response.json()["aircraft"]}

        assert freshness() == {"AA123": "old", "BA456": "recent"}
        missing = tmp_path / "unavailable.db"
        monkeypatch.setenv("COMMAND_RADAR_DB", str(missing))
        assert client.get("/api/aircraft").status_code == 503
        assert not missing.exists()
        assert client.get("/").status_code == 200
        runways = client.get("/api/airport").json()["runways"]
        assert any(row["aircraft_id"] == "AA123" for row in runways)
        assert client.get("/api/alerts").status_code == 200
        note = dict(sender="command", recipient="tower", content="Confirm position for AA123")
        assert client.post("/messages", json=note).status_code == 200
        assert note in db.get_messages("tower")
        db.save_message("tower", "command", "Checking AA123")
        assert any(message["content"] == "Checking AA123" for message in client.get("/api/command-messages").json())

        monkeypatch.setenv("COMMAND_RADAR_DB", str(radar_path))
        assert freshness()["AA123"] == "old"
        touch_aircraft(radar, "AA123")
        assert freshness() == {"AA123": "recent", "BA456": "recent"}
