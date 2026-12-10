# REQ-RAD-022

The radar subsystem shall send tower an emergency signal every second until tower resolves it, following the same
workflow as conflict signals (REQ-RAD-018).

- An emergency has an airplane and one of these reasons:

  | Reason (radar)  | Sent as            | Warning                                            |
  |-----------------|--------------------|----------------------------------------------------|
  | HIJACKING       | "Hijacking"        | "EMERGENCY: AA123 has been hijacked"               |
  | SICK_PASSENGER  | "Sick Passenger"   | "EMERGENCY: AA123 has a sick passenger who needs medical help" |

- Opening an emergency shall be refused for an airplane radar does not have or an unknown reason. An airplane may
  have both emergencies, and conflicts, open at once.
- An airplane + reason counts as one emergency until the airplane departs: radar shall refuse a reason that is
  already open, or already resolved, for the airplane's current flight.
- Opening an emergency shall show a boxed `!!! EMERGENCY !!!` alert in the terminal.
- While an emergency is OPEN, radar shall send tower once per second, before any conflict signals:
  `{"type": "EMERGENCY", "aircraft_id": "AA123", "reason": "Hijacking", "timestamp": "...",
  "warning": "EMERGENCY: AA123 has been hijacked"}`
- Tower answers once with
  `{"type": "EMERGENCY_RESOLVED", "emergency_id": 7, "aircraft_id": "AA123", "reason": "Hijacking",
  "timestamp": "..."}`
  Radar shall then mark its OPEN emergency for that airplane and reason RESOLVED (with the time), refresh the
  airplane's timestamp, send tower the airplane's data (AIRCRAFT_INFO), and stop sending it.
- Each EMERGENCY_RESOLVED shall be used once, even if it matched nothing. Only tower can resolve an emergency.
- Every airplane's emergencies shall be sent in the same one-second pass; opening one never blocks radar.
