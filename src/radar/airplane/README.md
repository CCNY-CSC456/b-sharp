# Airplane commands (REQ-RAD-012 to REQ-RAD-020)

Run everything from the repo root (the `b-sharp` folder), with the venv on:
```
source venv/bin/activate
```

## Airplanes (radar)
```
python -m src.radar.airplane create              # asks ID, latitude, longitude, altitude, status
python -m src.radar.airplane list                # table of every plane in radar.db
python -m src.radar.airplane set-altitude        # asks ID and new altitude (feet), sends the update to tower
python -m src.radar.airplane set-position        # asks ID, new latitude and longitude, sends the update to tower
python -m src.radar.airplane send-info           # asks ID, sends that plane's current data to tower
```

## Runways (radar <-> tower)
```
python -m src.radar.airplane request-landing     # ask tower for a runway to land
python -m src.radar.airplane request-takeoff     # ask tower for a runway to take off
python -m src.radar.airplane fake-tower-reply    # TESTING: answer as tower (empty runway = no runway)
python -m src.radar.airplane check-replies       # read tower's answers, save any runway
```

## Done with the runway (REQ-RAD-014)
```
python -m src.radar.airplane report-landed       # tell tower the plane landed (plane stays in radar.db)
python -m src.radar.airplane report-departed     # tell tower the plane left (plane stays in radar.db)
```
- Both ask for the aircraft ID. Tower uses these to free the plane's runway.
- If radar has no plane with that ID, you get `Not sent: aircraft a1 does not exist` and nothing is sent.

## R2: the run loop (REQ-RAD-017, REQ-RAD-018, REQ-RAD-019)
```
python -m src.radar.airplane run                 # every 1s until Ctrl+C: does all of the below
python -m src.radar.airplane run --once          # one pass, then stop
python -m src.radar.airplane report-conflict     # asks ID and reason (1 LATE_2H, 2 LATE_4H, 3 LOW_FUEL)
                                                 #   sent as CONFLICT "Late by +2 hour" / "Late by +4 hour" / "Low on Gas"
python -m src.radar.airplane conflicts           # table of every conflict, OPEN or RESOLVED
python -m src.radar.airplane report-parked       # tell tower a landed plane parked (frees its runway)
python -m src.radar.airplane fake-unsafe-separation   # TESTING: be tower, tell radar to move a plane
python -m src.radar.airplane fake-conflict-resolved   # TESTING: be tower, resolve a conflict
```
Each pass of `run`:
1. **Unsafe separation:** moves every plane tower said is too close to the spot tower sent, then sends
   `UNSAFE_SEPARATION_RESOLVED` and the plane's new position. Each event is handled once.
2. **Conflict resolved:** closes conflicts tower answered with `CONFLICT_RESOLVED` (same plane and reason).
3. **Runway assigned:** saves the runway and starts a 30 second wait.
4. **30 seconds up:** a landing plane sends `LANDED` then `PARKED` (now Parked, altitude 0, no runway);
   a departing plane sends `DEPARTED`. Tower frees the runway.
5. **Conflict signals:** sends one `CONFLICT` (tower's exact reason text, plus a `warning` sentence) for every
   conflict still OPEN. Tower moves the plane up its runway queue once and answers `CONFLICT_RESOLVED`.

A reason can be reported once per flight (tower counts plane + reason as one conflict until the plane departs).

The inbox is read once per pass for every plane, and nothing waits on one plane, so many planes work at once.

## Statuses (REQ-RAD-021)
```
Flight  --(tower assigns a landing runway)-->  Landing    --(30s: LANDED + PARKED)-->  Parked
Parked  --(tower assigns a takeoff runway)-->  Departing  --(30s: DEPARTED)-------->  Flight
```
- A new plane can start in any of the four: `shim create f1 40.70 -73.80 3000 Flight`.
- Only a plane in `Flight` (or already `Landing`) can request landing; only a `Parked` (or already `Departing`)
  plane can request takeoff. Anything else prints `Error: p1 is Parked; only a plane in Flight can request landing`.
- `shim run` makes each change when tower assigns the runway, and again 30 seconds later, and prints it, e.g.
  `f1: status Flight -> Landing (runway R1, until 14:00:30)`. (`check-replies` only saves the runway.)
- Each change is sent to tower as `STATUS_CHANGED` (old_status, new_status, runway_id, transition_ends_at).
- An old `radar.db` is upgraded automatically to allow `Flight` (its planes are kept).

## R3: emergencies (REQ-RAD-022)
Same workflow as conflicts, but sent as `EMERGENCY` (before any conflicts) every second until tower answers
`EMERGENCY_RESOLVED`.
```
python -m src.radar.airplane shim report-emergency b2 1       # 1 HIJACKING, 2 SICK_PASSENGER (or the name)
python -m src.radar.airplane shim emergencies                 # table of every emergency, OPEN or RESOLVED
python -m src.radar.airplane shim run                         # "!!! sent 1 EMERGENCY signal(s): b2 Hijacking" every 1s
python -m src.radar.airplane.fake_cli fake-emergency-resolved <emergency-id>   # TESTING: be tower, resolve it
python -m src.radar.airplane shim run --once                  # "b2: emergency HIJACKING resolved by tower"
```

## Walkthrough: R2 without tower running
```
python -m src.radar.airplane create              # b2, 40.70, -73.80, 3000, Landing
python -m src.radar.airplane report-conflict     # b2, 3  ->  Conflict LOW_FUEL opened for b2
python -m src.radar.airplane fake-unsafe-separation   # b2, 40.81, -73.80
python -m src.radar.airplane run                 # b2 moved; "sent 1 conflict signal(s)" every second. Ctrl+C
python -m src.radar.airplane fake-conflict-resolved   # paste the conflict ID it shows
python -m src.radar.airplane run --once          # b2: conflict LOW_FUEL resolved by tower
python -m src.radar.airplane request-landing     # b2
python -m src.radar.airplane fake-tower-reply    # b2, R1
python -m src.radar.airplane run                 # "landing in 30s" ... 30s later "landed ... and parked"
```
With tower running instead, use `python -m src.tower.airport answer-requests` in place of the fake commands.

## Messages (tower's messaging)
```
python -m src.tower.messaging send               # asks sender, recipient, message
python -m src.tower.messaging inbox              # asks whose inbox, then lists it
```

## Full walkthrough
```
python -m src.radar.airplane create              # e.g. a1, 40.77, -73.87, 2000, Landing
python -m src.radar.airplane request-landing     # a1
python -m src.tower.messaging inbox              # tower -> see REQUEST_LANDING
python -m src.radar.airplane fake-tower-reply    # a1, R1
python -m src.radar.airplane check-replies       # a1: runway R1 assigned
python -m src.radar.airplane list                # Runway column shows R1
```

## Walkthrough: land, then depart (REQ-RAD-014)
```
python -m src.radar.airplane create              # a1, 40.77, -73.87, 2000, Landing
python -m src.radar.airplane request-landing     # a1
python -m src.radar.airplane fake-tower-reply    # a1, R1
python -m src.radar.airplane check-replies       # a1: runway R1 assigned
python -m src.radar.airplane report-landed       # a1  ->  Told tower a1 has landed.
python -m src.tower.messaging inbox              # tower -> last message is LANDED
python -m src.radar.airplane list                # a1 is still there
python -m src.radar.airplane report-departed     # a1  ->  Told tower a1 has departed.
python -m src.tower.messaging inbox              # tower -> last message is DEPARTED
python -m src.radar.airplane list                # a1 is still there, runway R1
python -m src.radar.airplane check-replies       # a1: already on runway R1
```
The last step shows the old "R1" reply is harmless: it just sets the same runway again.

## Viewing the databases
Nice formatting:
```
python -m src.radar.airplane list                # radar.db: every plane (with runway)
python -m src.tower.messaging inbox              # messages.db: one inbox (radar, tower, or command)
```

Raw rows, everything at once (read-only, changes nothing):
```
python -c "import sqlite3; [print(r) for r in sqlite3.connect('file:radar.db?mode=ro', uri=True).execute('SELECT * FROM aircraft')]"
python -c "import sqlite3; [print(r) for r in sqlite3.connect('file:messages.db?mode=ro', uri=True).execute('SELECT * FROM messages')]"
```
- `mode=ro` opens the file read-only: it can't change anything, and if the database doesn't exist yet
  it gives an error instead of creating an empty file.
- The messages one shows every message (sender, recipient, content), not just one inbox.

## Tests
```
pytest tests/radar -v
pytest tests/radar/test_landed_departed.py -v   # just the LANDED/DEPARTED tests
pytest tests/tower -v
```

## Good to know
- IDs must match exactly: `a1` and `A1` are different planes.
- Fresh start: `rm radar.db messages.db` (both git-ignored; recreated automatically).
- After pulling the runway update, delete your old `radar.db` once. It has no `runway_id` column.
- The R2 tables (handled_messages, conflicts, runway_timers) are added to an existing `radar.db` automatically.
- Radar remembers which tower messages it already handled in `radar.db`. If you delete `radar.db`,
  delete `messages.db` too, or old tower messages will be handled again for planes with the same IDs.
- Replying by hand without the helper: `python -m src.tower.messaging send`, with sender `tower`,
  recipient `radar`, and message `{"type": "RUNWAY_ASSIGNED", "aircraft_id": "a1", "runway_id": "R1"}`.
- `python -m src.radar.airplane.demo B45` still works: it creates a plane and prints both databases.
