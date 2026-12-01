# REQ-TOW-014, REQ-TOW-015
import json
import sqlite3


import pytest
from contextlib import contextmanager

from src.tower.airport import airport_repo
from src.tower.airport.runway_requests import (
    DEPARTED,
    NO_RUNWAY,
    REQUEST_LANDING,
    REQUEST_TAKEOFF,
    RUNWAY_ASSIGNED,
)
from src.tower.airport.scheduler import (
    CONFLICT,
    CONFLICT_RESOLVED,
    LATE_2_HOURS,
    LATE_4_HOURS,
    LOW_ON_GAS,
    TowerScheduler,
)

from src.tower.messaging.query_fetch import load_queries, load_schema

# these are just here so LLM's know these exist
QUERIES         = load_queries("queries.sql")
BASE_SCHEMA_SQL = load_schema("schema.sql")
# (one duplicated them inline here before for no real reason)


def radar_msg(payload: dict) -> dict:
    return {"sender": "radar", "content": json.dumps(payload)}


def request_msg(req_type: str, aircraft_id: str, timestamp: str) -> dict:
    return radar_msg({"type": req_type, "aircraft_id": aircraft_id, "timestamp": timestamp})


def conflict_msg(aircraft_id: str, reason: str, timestamp: str) -> dict:
    """Radar's CONFLICT message, exactly as radar's conflict_signals.py sends it."""
    return radar_msg({"type": CONFLICT, "aircraft_id": aircraft_id, "reason": reason, "timestamp": timestamp})


def decode_msgs(raw_messages: list[str], msg_type: str | None = None) -> list[dict]:
    decoded = [json.loads(raw) for raw in raw_messages]
    if msg_type is None:
        return decoded
    return [msg for msg in decoded if msg.get("type") == msg_type]



@contextmanager
def db_connection(target):
    conn = sqlite3.connect(target)
    try:
        yield conn
    finally:
        conn.close()

@pytest.fixture
def db_conn():
    with db_connection(":memory:") as conn:
        assert airport_repo.create_tables(conn) is True
        assert airport_repo.create_airport(conn, "KJFK", 21000, 40.6413, -73.7781) is True
        yield conn

@pytest.fixture
def single_runway(monkeypatch):
    monkeypatch.setattr("src.tower.airport.airport_repo.RUNWAY_COUNT", 1)


def test_airport_repo_request_and_response_queue_persistence(db_conn):
    items = [
        {
            "aircraft_id": "AAL1",
            "req_type": REQUEST_LANDING,
            "req_timestamp": "2026-11-19T14:00:00",
            "msg_key": "AAL1:REQUEST_LANDING:2026-11-19T14:00:00",
        },
        {
            "aircraft_id": "DAL2",
            "req_type": REQUEST_TAKEOFF,
            "req_timestamp": "2026-11-19T14:00:05",
            "msg_key": "DAL2:REQUEST_TAKEOFF:2026-11-19T14:00:05",
        },
    ]
    airport_repo.save_request_queue(db_conn, "KJFK", items)
    loaded_req = airport_repo.get_request_queue(db_conn, "KJFK")
    assert [r["aircraft_id"] for r in loaded_req] == ["AAL1", "DAL2"]
    assert [r["position"] for r in loaded_req] == [0, 1]

    airport_repo.remove_queued_request(db_conn, "KJFK", "AAL1")
    remaining_req = airport_repo.get_request_queue(db_conn, "KJFK")
    assert [r["aircraft_id"] for r in remaining_req] == ["DAL2"]

    resp_id = airport_repo.enqueue_response(
        db_conn,
        "KJFK",
        "radar",
        {"type": RUNWAY_ASSIGNED, "aircraft_id": "DAL2", "runway_id": 1},
    )
    queued_resp = airport_repo.get_response_queue(db_conn, "KJFK")
    assert len(queued_resp) == 1
    assert queued_resp[0]["response_id"] == resp_id
    assert queued_resp[0]["target"] == "radar"
    assert queued_resp[0]["payload"]["aircraft_id"] == "DAL2"

    airport_repo.remove_queued_response(db_conn, "KJFK", resp_id)
    assert airport_repo.get_response_queue(db_conn, "KJFK") == []


def test_conflicts_shift_planes_by_spots_and_clamps_at_front(db_conn, single_runway):
    # Occupy all 10 runways so P1-P5 have no free runway to take.
    for idx in range(1, 11):
        airport_repo.assign_runway(db_conn, "KJFK", f"BLOCKER_{idx}", "LANDING_ASSIGNED")

    # Initial queue order: P1 (0), P2 (1), P3 (2), P4 (3), P5 (4)
    initial_inbox = [
        request_msg(REQUEST_LANDING, plane_id, "t1")
        for plane_id in ("P1", "P2", "P3", "P4", "P5")
    ]

    radar_out = []
    cmd_out = []
    scheduler1 = TowerScheduler(
        db_conn,
        "KJFK",
        get_inbox=lambda: initial_inbox,
        to_radar=radar_out.append,
        to_command=cmd_out.append,
    )
    summary1 = scheduler1.run_cycle()
    assert summary1.queued_requests == ["P1", "P2", "P3", "P4", "P5"]
    # No runway is free, so each waiting plane is told NO_RUNWAY once.
    assert [m["type"] for m in decode_msgs(radar_out)] == [NO_RUNWAY] * 5
    radar_out.clear()

    # Next cycle:
    # - P4 is Late by +2 hour (1 spot): index 3 -> 2  => [P1, P2, P4, P3, P5]
    # - P5 is Late by +4 hour (2 spots): index 4 -> 2 => [P1, P2, P5, P4, P3]
    # - P3 is Low on Gas (3 spots): index 4 -> 1      => [P1, P3, P2, P5, P4]
    priority_inbox = initial_inbox + [
        conflict_msg("P4", LATE_2_HOURS, "t2"),
        conflict_msg("P5", LATE_4_HOURS, "t2"),
        conflict_msg("P3", LOW_ON_GAS, "t2"),
    ]

    # Simulate a restart with a brand-new TowerScheduler instance on the same DB.
    scheduler2 = TowerScheduler(
        db_conn,
        "KJFK",
        get_inbox=lambda: priority_inbox,
        to_radar=radar_out.append,
        to_command=cmd_out.append,
    )
    summary2 = scheduler2.run_cycle()
    assert summary2.queued_requests == ["P1", "P3", "P2", "P5", "P4"]
    resolved = decode_msgs(radar_out, CONFLICT_RESOLVED)
    assert [m["aircraft_id"] for m in resolved] == ["P4", "P5", "P3"]  # radar can stop sending

    # Clamp test: P2 (now at index 2) is Low on Gas (3 spots) -> clamped to index 0.
    clamp_inbox = priority_inbox + [conflict_msg("P2", LOW_ON_GAS, "t3")]
    scheduler3 = TowerScheduler(
        db_conn,
        "KJFK",
        get_inbox=lambda: clamp_inbox,
        to_radar=radar_out.append,
        to_command=cmd_out.append,
    )
    summary3 = scheduler3.run_cycle()
    assert summary3.queued_requests == ["P2", "P1", "P3", "P5", "P4"]


def test_queued_responses_and_request_queue_survive_file_restart(tmp_path, single_runway):
    db_path = tmp_path / "tower_restart.db"

    with db_connection(db_path) as conn1:
        airport_repo.create_tables(conn1)
        airport_repo.create_airport(conn1, "KJFK", 21000, 40.6413, -73.7781)

        radar_sent_1 = []
        cmd_sent_1 = []
        inbox_1 = [
            request_msg(REQUEST_LANDING, "FIRST", "2026-11-19T14:10:00"),
            request_msg(REQUEST_TAKEOFF, "SECOND", "2026-11-19T14:10:01"),
        ]
        sched_1 = TowerScheduler(
            conn1,
            "KJFK",
            get_inbox=lambda: inbox_1,
            to_radar=radar_sent_1.append,
            to_command=cmd_sent_1.append,
        )
        res_1 = sched_1.run_cycle()

        # FIRST gets runway 1; SECOND stays queued because all runways are taken (and is told NO_RUNWAY).
        sent_1 = decode_msgs(radar_sent_1)
        assert [(m["type"], m["aircraft_id"]) for m in sent_1] == [(RUNWAY_ASSIGNED, "FIRST"), (NO_RUNWAY, "SECOND")]
        assert res_1.queued_requests == ["SECOND"]

    # Reopen DB after restart: SECOND should still be queued, and freeing FIRST's runway
    # should assign runway 1 to SECOND and flush the response to radar.
    with db_connection(db_path) as conn2:
        radar_sent_2 = []
        cmd_sent_2 = []
        inbox_2 = [
            request_msg(DEPARTED, "FIRST", "2026-11-19T14:12:00"),
        ]
        sched_2 = TowerScheduler(
            conn2,
            "KJFK",
            get_inbox=lambda: inbox_2,
            to_radar=radar_sent_2.append,
            to_command=cmd_sent_2.append,
        )
        res_2 = sched_2.run_cycle()

        assert res_2.queued_requests == []
        assigned_msgs = decode_msgs(radar_sent_2, RUNWAY_ASSIGNED)
        assert len(assigned_msgs) == 1
        assert assigned_msgs[0]["aircraft_id"] == "SECOND"
        assert assigned_msgs[0]["runway_id"] == 1
