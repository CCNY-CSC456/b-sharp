
## from separation
UNSAFE_SEPARATION          = "UNSAFE_SEPARATION"           # tower -> radar
UNSAFE_SEPARATION_RESOLVED = "UNSAFE_SEPARATION_RESOLVED"  # radar -> tower


## from runway_delay
RUNWAY_DELAY_SECONDS = 30


## from monitor
TICK_SECONDS = 1.0   # "Send a Conflict message to Tower every (1) sec until resolved"


## from aircraft_repo
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"


QUERIES = load_queries("radar_queries.sql")

CONFLICT_COLUMNS = ("conflict_id", "aircraft_id", "reason", "status", "opened_at", "resolved_at")
TIMER_COLUMNS = ("timer_key", "aircraft_id", "runway_id", "request", "assigned_at")


## from runway_requests
# The message types, all in one place. If tower wants different names, change them here.
REQUEST_LANDING = "REQUEST_LANDING"    # radar -> tower
REQUEST_TAKEOFF = "REQUEST_TAKEOFF"    # radar -> tower
RUNWAY_ASSIGNED = "RUNWAY_ASSIGNED"    # tower -> radar, includes "runway_id"
NO_RUNWAY = "NO_RUNWAY"                # tower -> radar
LANDED = "LANDED"                      # radar -> tower, plane is off the runway (REQ-RAD-014)
DEPARTED = "DEPARTED"                  # radar -> tower, plane has left (REQ-RAD-014)
PARKED = "PARKED"                      # radar -> tower, landed plane is off its runway (REQ-RAD-019)
AIRCRAFT_INFO = "AIRCRAFT_INFO"        # radar -> tower, a plane's current data (REQ-RAD-016)


## from conflicts
CONFLICT = "CONFLICT"                    # radar -> tower
CONFLICT_RESOLVED = "CONFLICT_RESOLVED"  # tower -> radar









