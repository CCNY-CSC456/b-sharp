


##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->


### NOTE previous the contents of "poll_loop"

# these aren't used for or by anything... yet

RESOUCE_HANDLE       = None;
EVENT_LOOP_INTERVAL  = None;
LIVENESS_INTERVAL    = None;
POLL_ACTION_QUEUE    = None; # queries or query functions
CONSECUTIVE_FAILURES = None;
MAX_FAIL_REPEAT      = None;
CURRENT_STATE        = None; # IDLE, POLLING / WAIT, HELD / BUSY, RELEASED, GOT_LOCK / NOT_LOCK, ?

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->

### NOTE from db.py

DB = "messages.db" # cmon make this more than two letters so the syntax highlighting triggers on it

# these are for a yet implemented refactor
BLOB = 0
JSON = 1
DATA = 2 # of a kind with (???)

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->



### NOTE From runway_requests

REQUEST_LANDING = "REQUEST_LANDING"
REQUEST_TAKEOFF = "REQUEST_TAKEOFF"
LANDED          = "LANDED"
DEPARTED        = "DEPARTED"
PARKED          = "PARKED"           # radar -> tower: the plane has parked, so it's off its runway
RUNWAY_ASSIGNED = "RUNWAY_ASSIGNED"
NO_RUNWAY       = "NO_RUNWAY"
REQUEST_REFUSED = "REQUEST_REFUSED"  # tower -> radar: the request doesn't fit the plane's phase (REQ-TOW-011)
FREED           = "FREED"

MEDEVAC         = "EMERGENCY"
HIJACKED        = "EMERGENCY"


# REQ-TOW-009: plane positions, radar -> tower -> command.
AIRCRAFT_INFO     = "AIRCRAFT_INFO"      # radar -> tower (radar's create message is the same data, with no type)
AIRCRAFT_POSITION = "AIRCRAFT_POSITION"  # tower -> command: a plane's latest position
AIRCRAFT_REMOVED  = "AIRCRAFT_REMOVED"   # tower -> command: the plane departed (its runway is already freed)
AIRCRAFT_PARKED   = "AIRCRAFT_PARKED"    # tower -> command: the plane parked (its runway is already freed)
AIRCRAFT_LANDED   = "AIRCRAFT_LANDED"    # tower -> command: the plane landed (still on its runway)
POSITION_FIELDS   = ("aircraft_id", "latitude", "longitude", "altitude", "status", "timestamp")

# Radar's lifecycle events and what tower tells command, once tower has handled them.
FORWARDED_EVENTS  = {LANDED: AIRCRAFT_LANDED, PARKED: AIRCRAFT_PARKED, DEPARTED: AIRCRAFT_REMOVED}

# The phase stored in runway_assignments (command shows it on the runway).
LANDING_ASSIGNED  = "LANDING_ASSIGNED"
LANDED_PHASE      = "LANDED"
TAKEOFF_ASSIGNED  = "TAKEOFF_ASSIGNED"

# Runway messages: only each plane's newest one is answered (see newest_per_plane).
# Position updates are NOT in here, so an update can never hide a runway request that's waiting.
RADAR_MESSAGES = (REQUEST_LANDING, REQUEST_TAKEOFF, LANDED, PARKED, DEPARTED, MEDEVAC, HIJACKED)

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->

### NOTE from airport repo
TIME_FORMAT  = "%Y-%m-%dT%H:%M:%S"
RUNWAY_COUNT = 10
AVAILABLE    = "Available"

# Allowed changes to a runway assignment's phase (REQ-TOW-011). None = the plane holds no runway yet.
# PARKED and DEPARTED aren't phases: they free the runway, which deletes the assignment.
VALID_TRANSITIONS = {
    (None, LANDING_ASSIGNED),               # first landing clearance
    (None, TAKEOFF_ASSIGNED),               # first takeoff clearance (plane starts on the ground)
    (LANDING_ASSIGNED, LANDING_ASSIGNED),   # landing clearance asked for again
    (LANDING_ASSIGNED,     LANDED_PHASE),   # plane touches down
    (LANDED_PHASE,         LANDED_PHASE),   # landing reported again
    (LANDED_PHASE,     TAKEOFF_ASSIGNED),   # plane asks to take off after landing
    (TAKEOFF_ASSIGNED, TAKEOFF_ASSIGNED),   # takeoff clearance asked for again
}
# Not sure that's right but will have to check hence ugly comment out

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->
### NOTE from scheduler
# --- REQ-TOW-015: conflicts, exactly as radar sends them ---
CONFLICT          = "CONFLICT"           # radar -> tower (every second until resolved); tower -> command (once)
CONFLICT_RESOLVED = "CONFLICT_RESOLVED"  # tower -> radar (so it stops sending) and tower -> command (once each)
CONFLICT_SEVERITY = 2                    # command ranks unsafe separation (1) above conflicts (2)

LATE_2_HOURS = "Late by +2 hour"
LATE_4_HOURS = "Late by +4 hour"
LOW_ON_GAS   = "Low on Gas"

# How many places a conflict moves the plane up the queue.
CONFLICT_SPOTS = {LATE_2_HOURS: 1, LATE_4_HOURS: 2, LOW_ON_GAS: 3} # CONFLICT_SPOTS: Dict[str, int]
# Being late doesn't add up: "Late by +4 hour" after "Late by +2 hour" only moves the plane 1 more place (2 in total).
LATE_REASONS = (LATE_2_HOURS, LATE_4_HOURS)

PENDING, RESOLVED = "PENDING", "RESOLVED"

# --- REQ-TOW-017: emergencies, exactly as radar sends them (radar's REQ-RAD-022) ---
EMERGENCY          = "EMERGENCY"            # radar -> tower (every second until resolved)
EMERGENCY_RESOLVED = "EMERGENCY_RESOLVED"   # tower -> radar (so it stops sending)
EMERGENCY_SEVERITY = 0                      # command ranks emergencies (0) above everything (REQ-OPS-009)

HIJACKING      = "Hijacking"
SICK_PASSENGER = "Sick Passenger"
EMERGENCY_REASONS = (HIJACKING, SICK_PASSENGER)
# Command hears about emergencies as CONFLICT / CONFLICT_RESOLVED with severity 0, and emergencies are rows in the
# conflicts table, so a conflict_id is never shared by a conflict and an emergency.

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->

### NOTE From Separation
# Two airborne planes are too close when they are closer than ALL THREE of these.
SEPARATION_DEGREES = 0.10   # latitude and longitude (0.10 degrees of latitude is about 11 km)
SEPARATION_FEET    = 1000   # altitude, in feet (what radar sends)

# Where a plane is sent: this far from the plane that stays, just past SEPARATION_DEGREES.
# If nothing is clear at that distance, tower tries twice as far.
MOVE_DEGREES = 0.11
MOVE_RINGS   = (MOVE_DEGREES, 2 * MOVE_DEGREES)
DECIMALS     = 4            # coordinates sent to radar are rounded to this (about 11 m)

# The 8 spots around the plane that stays, tried in this order when two are equally close.
DIRECTIONS = (("N", 1, 0), ("NE", 1, 1), ("E", 0, 1), ("SE", -1, 1),
              ("S", -1, 0), ("SW", -1, -1), ("W", 0, -1), ("NW", 1, -1))

# Messages (see REQ-TOW-013 for their exact fields).
UNSAFE_SEPARATION          = "UNSAFE_SEPARATION"           # tower -> radar and tower -> command
UNSAFE_SEPARATION_RESOLVED = "UNSAFE_SEPARATION_RESOLVED"  # radar -> tower and tower -> command
SEVERITY = 1                                               # command ranks unsafe separation first

# The status column of the separations table.
WAITING, OPEN, RESOLVED, CANCELLED = "WAITING", "OPEN", "RESOLVED", "CANCELLED"
UNFINISHED = (WAITING, OPEN)

PARKED_STATUS = "Parked"    # radar's status for a parked plane

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->

### NOTE from coordinates / scheduler (REQ-TOW-016: only land when over or near the airport)

# How far past the airport's own box (coordinates.calculate_bounds) a plane may be and still get a landing runway.
# 10 nautical miles, about where a real final approach starts. It also keeps a plane that REQ-TOW-013 moved one
# ring away (MOVE_DEGREES, about 12 km) able to land.
APPROACH_MARGIN_M = 18520.0

# tower -> radar and tower -> command, once per request: the plane is too far away to be cleared to land yet.
# It stays in the queue and gets a runway as soon as radar reports it inside "landing_zone".
TOO_FAR_TO_LAND = "TOO_FAR_TO_LAND"

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->

### NOTE from __main__

AIRPORT_ID = "DEMO-001"
HARD_CODED_TOWER_DB = "tower.db"

##--|======[1]======[2]======[3]======[>X<]======[5]======[6]======[7]======|-->



