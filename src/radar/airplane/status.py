# REQ-RAD-021
# status.py — an airplane's status, and telling tower every time it changes.
#
#   Flight  --(tower assigns a landing runway)-->  Landing    --(30s, LANDED + PARKED)-->  Parked
#   Parked  --(tower assigns a takeoff runway)-->  Departing  --(30s, DEPARTED)-------->  Flight
#
# Landing and Departing are the 30 second runway window (REQ-RAD-019). runway_delay.py makes the changes;
# this file saves each one and tells tower:
# radar -> tower:  {"type": "STATUS_CHANGED", "aircraft_id": "B2", "old_status": "Flight", "new_status": "Landing",
#                   "runway_id": "1", "transition_ends_at": "...", "timestamp": "..."}
#                  transition_ends_at is when the 30 seconds are up (null when the plane isn't on a runway),
#                  so command can later show the window. Tower ignores this type for now.

import json

from src.radar.airplane.aircraft_repo import TIME_FORMAT, get_aircraft, now, update_status
from src.radar.airplane.runway_requests import send_to_tower

STATUS_CHANGED = "STATUS_CHANGED"   # radar -> tower

FLIGHT, LANDING, PARKED, DEPARTING = "Flight", "Landing", "Parked", "Departing"


def change_status(conn, aircraft_id, new_status, send=send_to_tower, clock=now, runway_id=None, ends_at=None):
    """Save the plane's new status and send tower STATUS_CHANGED. Returns one line saying what changed,
    or None if the plane already had that status (nothing is saved or sent). ValueError if there's no such plane.
    """
    plane = get_aircraft(conn, aircraft_id)
    if plane is None:
        raise ValueError(f"aircraft {aircraft_id} does not exist")
    if plane.status == new_status:
        return None
    update_status(conn, aircraft_id, new_status, clock=clock)
    send(json.dumps({
        "type": STATUS_CHANGED, "aircraft_id": aircraft_id, "old_status": plane.status, "new_status": new_status,
        "runway_id": runway_id, "transition_ends_at": ends_at.strftime(TIME_FORMAT) if ends_at else None,
        "timestamp": clock().strftime(TIME_FORMAT),
    }))
    line = f"{aircraft_id}: status {plane.status} -> {new_status}"
    if runway_id is not None and ends_at is not None:
        line += f" (runway {runway_id}, until {ends_at:%H:%M:%S})"
    return line
