# REQ-TOW-017

The tower subsystem shall give an airplane with an emergency top priority: it moves to the top of the landing
queue, following the same workflow as conflicts (REQ-TOW-015).

- Radar sends, every second until resolved (radar's REQ-RAD-022):
  `{"type": "EMERGENCY", "aircraft_id": "A1", "reason": "Hijacking", "timestamp": "...", "warning": "..."}`
  The reason shall be exactly "Hijacking" or "Sick Passenger". Anything else is ignored.
- The repeats are one emergency: an emergency is the airplane, the reason, and the timestamp of its first message.
  After the airplane departs, the same reason is a new emergency.
- Tower shall move an airplane waiting to land to the top of the queue, in the same cycle, behind airplanes already
  moved there for an emergency (so emergencies keep the order tower moved them in). A second emergency for an
  airplane already at the top does not move it again. A conflict never moves an airplane above one at the top for an
  emergency. An airplane queued to take off is not moved.
- If the airplane hasn't asked for a runway yet, the emergency waits (PENDING) and is applied when it joins the queue.
  If it already holds a runway, or has departed, there is nothing to move and the emergency is resolved as it is.
  Tower does not take a runway away from another airplane.
- Every emergency is a row in the conflicts table, so its ID is never the same as a conflict's.
- Tower to command, once, when the emergency is first reported (command's REQ-OPS-009 ranks severity 0 first):
  `{"type": "CONFLICT", "conflict_id": 3, "severity": 0, "aircraft_id": "A1", "reason": "Hijacking", "timestamp": "..."}`
- Tower to radar, once, when it is resolved (so radar stops sending):
  `{"type": "EMERGENCY_RESOLVED", "emergency_id": 3, "aircraft_id": "A1", "reason": "Hijacking", "queue_position": 1,
  "timestamp": "..."}`
  and to command: `{"type": "CONFLICT_RESOLVED", "conflict_id": 3, "severity": 0, ...}` with the same fields.
  queue_position is null if the airplane isn't queued.
- The tower terminal shows each emergency as a `!!! EMERGENCY` line.
