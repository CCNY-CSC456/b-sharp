# REQ-OPS-008 · R3 Incident Support

Command keeps the unified dashboard visible during partial outages, identifies affected data and guides the operator through recovery.

- The four existing reads start independently every second by default. The operator can change the refresh interval in Alert settings. Each feed has at most one outstanding request and a two-second timeout. A delayed feed does not gate the rendering or next poll of a healthy feed.
- The current tab retains its last successful runway, aircraft, inbox and alert data on a read failure. Cold starts show unavailable data until a read succeeds. Feed details distinguish Command's read time from the original record times. A readable, empty inbox is valid.
- Command warns about overdue non-parked aircraft records using Radar's stored timestamp. The default local warning threshold is 15 seconds, configurable with a positive whole number in COMMAND_STALE_SECONDS. Legacy timestamps use the shared host's local time. Invalid or future timestamps show an unverified time. Parked records do not require periodic updates. A successful database read alone cannot clear an overdue record.
- Active incidents identify the feed or aircraft, the first observation and a response. A recurring failed poll updates one incident. Healthy reads automatically replace stale data. A successful read does not clear a failed outbound message, which requires a successful send. The ten most recent recoveries or closures stay visible for the tab session.
- A status request prepares a draft in the existing Tower message form. An existing draft is preserved. Only the operator sends it. R2 conflict/separation ranking, sounds and Tower-controlled resolutions continue independently.
- Radar owns its reporting cadence, stream isolation and recovery. Tower owns emergency decisions. A locally overdue record is advisory. The combined system's under-three-second delivery target must be measured from producer event to browser display using the live teams' implementations.
- The header shows a status light for Radar, Tower and Command: receiving, quiet, or can't read. The lights describe the data Command can read and do not prove that a team's program is running.

API tests for record freshness, partial outages and recovery are in tests/command/test_incidents.py. Dashboard timing, outage and recovery checks are in tests/command/browser_incidents.cjs.
