# REQ-TOW-016

The tower subsystem shall only clear an airplane to land when it is over or near the airport.

- The landing zone is the airport's box (calculate_bounds: each side perimeter / 8 metres from the airport's
  center) widened by APPROACH_MARGIN_M (18520 m, 10 nautical miles) on every side. Its edge counts as inside.
- The airplane's position is the newest one radar sent (create message, AIRCRAFT_INFO, or the spot of a confirmed
  UNSAFE_SEPARATION move), the same positions REQ-TOW-013 uses.
- A REQUEST_LANDING from an airplane that holds no runway and is outside the landing zone shall not get a runway.
  It stays in the runway queue (REQ-TOW-014) and gets a runway as soon as radar reports it inside the zone;
  radar doesn't have to ask again. It shall never stop tower from serving the airplanes behind it.
- Tower shall tell radar and command once per request:
  `{"type": "TOO_FAR_TO_LAND", "aircraft_id": "A1", "reason": "A1 is too far from the airport to land",
  "landing_zone": {"lat_min": ..., "lat_max": ..., "lon_min": ..., "lon_max": ...},
  "request": "REQUEST_LANDING", "request_timestamp": "..."}`
  It is not also told NO_RUNWAY while it is too far.
- REQUEST_TAKEOFF is not checked. An airplane tower has no position for is not held back (radar's create message
  always carries one, so this only happens with hand-made inboxes).
