# REQ-RAD-017, REQ-RAD-018, REQ-RAD-019, REQ-RAD-021, REQ-RAD-022
# monitor.py — radar's run loop. Once every second, for every plane at once:
#   1. move planes tower said are too close, and tell tower they moved   (separation.py,   REQ-RAD-017)
#   2. close conflicts tower resolved                                     (conflicts.py,    REQ-RAD-018)
#   3. save new runway assignments and start their 30 second wait;        (runway_delay.py, REQ-RAD-019)
#      the plane goes Flight -> Landing or Parked -> Departing            (status.py,       REQ-RAD-021)
#   4. land/park or depart planes whose 30 seconds are up;                (runway_delay.py, REQ-RAD-019)
#      the plane goes Landing -> Parked or Departing -> Flight            (status.py,       REQ-RAD-021)
#   5. send CONFLICT for every conflict that is still open                (conflicts.py,    REQ-RAD-018)
#   Emergencies (hijacking, sick passenger) follow the conflict steps, but go first:
#   2a. close emergencies tower resolved                                  (emergencies.py,  REQ-RAD-022)
#   5a. send EMERGENCY for every emergency that is still open             (emergencies.py,  REQ-RAD-022)
#
# The inbox is read ONCE per tick and shared by every step, so more planes means more rows to look at,
# not more trips to the messages database. Run it with:  python -m src.radar.airplane run

import time

from src.radar.airplane.aircraft_repo import now
from src.radar.airplane.conflicts import apply_conflict_resolutions, send_open_conflicts
from src.radar.airplane.emergencies import apply_emergency_resolutions, send_open_emergencies
from src.radar.airplane.runway_delay import apply_runway_assignments, finish_due_runways
from src.radar.airplane.runway_requests import read_radar_inbox, send_to_tower
from src.radar.airplane.separation import handle_unsafe_separation

TICK_SECONDS = 1.0   # "Send a Conflict message to Tower every (1) sec until resolved"


def tick(conn, get=read_radar_inbox, send=send_to_tower, clock=now):
    """Do steps 1-5 once. Returns what happened, as text (signals are counted, not listed one by one)."""
    inbox = get()
    results = []
    results += handle_unsafe_separation(conn, inbox, send=send, clock=clock)
    results += apply_emergency_resolutions(conn, inbox, send=send, clock=clock)
    results += apply_conflict_resolutions(conn, inbox, send=send, clock=clock)
    results += apply_runway_assignments(conn, inbox, send=send, clock=clock)
    results += finish_due_runways(conn, send=send, clock=clock)
    emergencies = send_open_emergencies(conn, send=send, clock=clock)
    if emergencies:
        results.append(f"!!! sent {len(emergencies)} EMERGENCY signal(s): "
                       + ", ".join(f"{e['aircraft_id']} {e['reason']}" for e in emergencies))
    signals = send_open_conflicts(conn, send=send, clock=clock)
    if signals:
        results.append(f"sent {len(signals)} conflict signal(s): "
                       + ", ".join(f"{s['aircraft_id']} {s['reason']}" for s in signals))
    return results


def run(conn, get=read_radar_inbox, send=send_to_tower, clock=now, sleep=time.sleep, ticks=None, out=print):
    """Tick every TICK_SECONDS until Ctrl+C (or `ticks` times, for tests and `run --once`)."""
    out(f"Radar running: checking tower every {TICK_SECONDS:g}s. Press Ctrl+C to stop.")
    done = 0
    try:
        while ticks is None or done < ticks:
            for line in tick(conn, get=get, send=send, clock=clock):
                out(f"[{clock():%H:%M:%S}] {line}")
            done += 1
            sleep(TICK_SECONDS)
    except KeyboardInterrupt:
        pass
    out("Radar stopped.")
