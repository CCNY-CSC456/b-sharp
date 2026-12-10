# REQ-RAD-021

The radar subsystem shall track whether an airplane is in the air, on a runway, or parked, and tell tower every
time that changes.

- An airplane's status is one of Flight, Landing, Parked, Departing:
  - Flight -> Landing when tower assigns it a landing runway (RUNWAY_ASSIGNED for REQUEST_LANDING).
  - Landing -> Parked when its 30 seconds on the runway are up (REQ-RAD-019: LANDED, then PARKED).
  - Parked -> Departing when tower assigns it a takeoff runway (RUNWAY_ASSIGNED for REQUEST_TAKEOFF).
  - Departing -> Flight when its 30 seconds on the runway are up (REQ-RAD-019: DEPARTED).
- A new airplane may be created with any of the four statuses. One created Landing or Departing is treated as
  already on its way in or out: it may request its runway, and moves on from there as above.
- Only an airplane in Flight (or already Landing, e.g. asking again after NO_RUNWAY) may request landing.
  Only a Parked airplane (or one already Departing) may request takeoff. Otherwise nothing is sent.
- Every change shall be saved and sent to tower:
  `{"type": "STATUS_CHANGED", "aircraft_id": "B2", "old_status": "Flight", "new_status": "Landing",
  "runway_id": "1", "transition_ends_at": "2026-11-19T14:00:30", "timestamp": "2026-11-19T14:00:00"}`
  transition_ends_at is when the 30 second runway window ends (null for Parked and Flight), so command can show it.
  The airplane's data (AIRCRAFT_INFO) shall be sent too, except after DEPARTED (tower has removed the airplane).
- Radar's run loop shall print each change, e.g. `B2: status Flight -> Landing (runway 1, until 14:00:30)`.
- An existing radar.db that only allows the old three statuses shall be upgraded automatically, keeping its airplanes.
