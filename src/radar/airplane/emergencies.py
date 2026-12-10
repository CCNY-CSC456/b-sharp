# REQ-RAD-022
# emergencies.py — tell tower a plane has an emergency (hijacking, sick passenger), every second, until tower
# resolves it. Same workflow as conflicts (conflicts.py, REQ-RAD-018), with its own message types so tower and
# command can treat an emergency as more urgent than a conflict.
#
# radar -> tower:  {"type": "EMERGENCY", "aircraft_id": "A1", "reason": "Hijacking", "timestamp": "...",
#                   "warning": "EMERGENCY: A1 has been hijacked"}
#                  sent once per second (by the run loop, monitor.py) while the emergency is OPEN.
#                  The warning sentence means the signal is never just a flag.
# tower -> radar:  {"type": "EMERGENCY_RESOLVED", "emergency_id": 7, "aircraft_id": "A1", "reason": "Hijacking",
#                   "timestamp": "..."}
#                  radar marks its OPEN emergency for that plane + reason RESOLVED, updates the plane,
#                  sends tower AIRCRAFT_INFO, and stops sending.
#
# Like conflicts, plane + reason counts as ONE emergency until the plane departs.
# Opening an emergency does not block: it is saved in radar.db, so many planes can have emergencies at once.

import json

from src.radar.airplane.aircraft_repo import (
    TIME_FORMAT, close_emergency, get_aircraft, insert_emergency, is_handled, latest_flight_emergency, mark_handled,
    now, select_emergencies, touch_aircraft,
)
from src.radar.airplane.runway_requests import send_aircraft_info, send_to_tower
from src.radar.airplane.tower_inbox import from_tower

EMERGENCY = "EMERGENCY"                    # radar -> tower
EMERGENCY_RESOLVED = "EMERGENCY_RESOLVED"  # tower -> radar

# reason code (what radar stores and the CLI shows) -> the warning sentence.
EMERGENCY_REASONS = {
    "HIJACKING":      "has been hijacked",
    "SICK_PASSENGER": "has a sick passenger who needs medical help",
}

# reason code -> the text sent to tower.
REASON_TEXT = {
    "HIJACKING":      "Hijacking",
    "SICK_PASSENGER": "Sick Passenger",
}
REASON_CODE = {text: code for code, text in REASON_TEXT.items()}


def open_emergency(conn, aircraft_id, reason, clock=now):
    """Start sending an emergency for this plane. Returns it as a dict.

    Raises ValueError for an unknown plane or reason, or a reason already reported this flight.
    """
    if reason not in EMERGENCY_REASONS:
        raise ValueError(f"unknown emergency reason {reason!r}, use one of: {', '.join(EMERGENCY_REASONS)}")
    if get_aircraft(conn, aircraft_id) is None:
        raise ValueError(f"aircraft {aircraft_id} does not exist")
    status = latest_flight_emergency(conn, aircraft_id, reason)
    if status == "OPEN":
        raise ValueError(f"aircraft {aircraft_id} already has an open {reason} emergency")
    if status == "RESOLVED":
        raise ValueError(f"aircraft {aircraft_id} already reported {reason} for this flight "
                         "(it counts once until the plane departs)")
    opened_at = clock().strftime(TIME_FORMAT)
    emergency_id = f"{aircraft_id}-{reason}-{opened_at}"   # radar's own ID, e.g. "AA123-HIJACKING-2026-12-10T14:00:00"
    insert_emergency(conn, emergency_id, aircraft_id, reason, opened_at)
    return get_emergency(conn, emergency_id)


def get_emergency(conn, emergency_id):
    return next((e for e in select_emergencies(conn) if e["emergency_id"] == emergency_id), None)


def get_emergencies(conn, status=None):
    """Every emergency, or only "OPEN" / "RESOLVED" ones, oldest first."""
    return select_emergencies(conn, status)


def emergency_message(emergency, clock=now):
    return {"type": EMERGENCY, "aircraft_id": emergency["aircraft_id"], "reason": REASON_TEXT[emergency["reason"]],
            "timestamp": clock().strftime(TIME_FORMAT),
            "warning": f"EMERGENCY: {emergency['aircraft_id']} {EMERGENCY_REASONS[emergency['reason']]}"}


def send_open_emergencies(conn, send=send_to_tower, clock=now):
    """Send one EMERGENCY for every OPEN emergency. Returns the messages sent, as dicts."""
    sent = []
    for emergency in get_emergencies(conn, "OPEN"):
        message = emergency_message(emergency, clock)
        send(json.dumps(message))
        sent.append(message)
    return sent


def apply_emergency_resolutions(conn, inbox, send=send_to_tower, clock=now):
    """Close the OPEN emergency each new EMERGENCY_RESOLVED names (plane + reason). Returns what happened, as text.

    Each tower message is used once, even if nothing matched, so an old reply still in the inbox
    can never close an emergency opened later.
    """
    results = []
    for data in from_tower(inbox, EMERGENCY_RESOLVED):
        aircraft_id, code = data.get("aircraft_id"), REASON_CODE.get(data.get("reason"))
        if not isinstance(aircraft_id, str) or code is None:
            continue
        key = f"{EMERGENCY_RESOLVED}:{data.get('emergency_id')}:{aircraft_id}:{data.get('reason')}:{data.get('timestamp')}"
        if is_handled(conn, key):
            continue
        mark_handled(conn, key)
        emergency = next((e for e in get_emergencies(conn, "OPEN")
                          if e["aircraft_id"] == aircraft_id and e["reason"] == code), None)
        if emergency is None or not close_emergency(conn, emergency["emergency_id"], aircraft_id,
                                                    clock().strftime(TIME_FORMAT)):
            continue
        if get_aircraft(conn, aircraft_id) is not None:   # the plane may have been deleted since
            touch_aircraft(conn, aircraft_id, clock=clock)
            send_aircraft_info(conn, aircraft_id, send=send)
        results.append(f"{aircraft_id}: emergency {code} resolved by tower")
    return results
