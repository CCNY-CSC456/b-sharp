# REQ-OPS-009: R3 Emergency Alerting

**Owning Team:** Command

Command shall notify the operator of emergencies and rank alerts by severity.

## Acceptance criteria

- Alerts are ranked by severity: emergency is severity 0, unsafe separation is severity 1, conflicts are severity 2.
- Hijacking and Sick Passenger are emergencies.
- A matching resolution from Tower clears the emergency.
- An active emergency is titled Emergency, shown as a solid red card, and marks the affected aircraft.
- Sound and operator actions behave as they do for other Tower alerts (REQ-OPS-007).
- Tower messages name emergencies in plain words.

## Workflow

Emergencies follow the same workflow as conflicts. Tower sends `CONFLICT` and later `CONFLICT_RESOLVED`. A conflict whose reason is Hijacking or Sick Passenger, or whose severity is 0, is an emergency.

Command also accepts `EMERGENCY` and `EMERGENCY_RESOLVED` messages with `emergency_id`, `aircraft_id`, `reason` and `timestamp`. These are always severity 0.

## Verification

`tests/command/test_emergency_alerts.py` and `tests/command/message-wording.test.cjs`
