| ID | Team | Description | Code | Tests | Metrics |
|----|----|----|----|----|----|
| REQ-TOW-005 | Tower | Message Sending Utility | src/tower/messaging/ | tests/tower/test_messaging.py | |
| REQ-RAD-012 | Radar | Create Airplane | src/radar/airplane/ | tests/radar/test_aircraft_repo.py | |
| REQ-TOW-006 | Tower | Create Airport | src/tower/airport/ | tests/tower/test_airport_repo.py | |
| REQ-OPS-001 | Command | Unified airport visibility dashboard | src/command/dashboard.py, src/command/airport.py | tests/command/test_airport.py, tests/command/test_dashboard.py | |
| REQ-OPS-002 | Command | Tower messaging in the dashboard | src/command/dashboard.py, src/command/dashboard.html | tests/command/test_dashboard.py, tests/command/message-wording.test.cjs | |
| REQ-RAD-013 | Radar | Integration with Tower | src/radar/airplane/runway_requests.py | tests/radar/test_runway_requests.py | |
| REQ-TOW-007 | Tower | Assign Runway | src/tower/airport/airport_repo.py | tests/tower/test_assign_runway.py | |
| REQ-TOW-008 | Tower | Answer Radar Runway Requests | src/tower/airport/runway_requests.py, src/tower/airport/__main__.py | tests/tower/test_answer_requests.py | |
| REQ-RAD-014 | Radar | Report Landed/Departed to Tower | src/radar/airplane/runway_requests.py, src/radar/airplane/aircraft_repo.py | tests/radar/test_landed_departed.py | |
| REQ-TOW-010 | Tower | Free Runway | src/tower/airport/airport_repo.py | tests/tower/test_free_runway.py | |
| REQ-TOW-011 | Tower | Takeoff Clearance and Departures | src/tower/airport/runway_requests.py, src/tower/airport/__main__.py | tests/tower/test_departures.py | |
| REQ-OPS-003 | Command | Airfield color palette | src/command/dashboard.html, src/command/dashboard.py | tests/command/test_palette.py | |
| REQ-OPS-004 | Command | Dashboard layout: header row and three panels | src/command/dashboard.html, src/command/dashboard.py | tests/command/test_layout.py | |
| REQ-OPS-005 | Command | Read local Tower state and display assigned aircraft | src/command/airport.py, src/command/messages.py, src/command/dashboard.py, src/command/dashboard.html | tests/command/test_airport.py, tests/command/test_dashboard.py | |
| REQ-OPS-006 | Command | Recorded aircraft coordinates around a centered runway schematic | src/command/aircraft.py, src/command/dashboard.py, src/command/dashboard.html | tests/command/test_aircraft.py | |
| REQ-RAD-015 | Radar | Change Aircraft Altitude | src/radar/airplane/aircraft_repo.py, src/radar/airplane/__main__.py | tests/radar/test_altitude.py | |
| REQ-RAD-016 | Radar | Send Aircraft Info to Tower | src/radar/airplane/runway_requests.py, src/radar/airplane/__main__.py | tests/radar/test_aircraft_info.py | |
| REQ-TOW-009 | Tower | Forward Plane Positions to Command | src/tower/airport/runway_requests.py, src/tower/airport/__main__.py | tests/tower/test_forward_positions.py | |
| REQ-TOW-012 | Tower | Runway Status and Refusals to Command | src/tower/airport/runway_status.py, src/tower/airport/runway_requests.py, src/tower/airport/__main__.py | tests/tower/test_runway_status.py | |
| REQ-TOW-013 | Tower | Unsafe Separation | src/tower/airport/separation.py, src/tower/airport/airport_repo.py, src/tower/airport/__main__.py | tests/tower/test_separation.py | |
| REQ-OPS-007 | Command | R2 severity-ranked Tower alerts, aircraft highlighting, configurable sound and operator actions | src/command/alerts.py, src/command/dashboard.py, src/command/dashboard.html, src/command/alert-controls.js | tests/command/test_alerts.py, tests/command/browser_alerts.cjs, tests/command/alert-controls.test.cjs | |
| REQ-OPS-008 | Command | R3 incident support, independent feeds, record freshness and operator guidance | src/command/dashboard.html, src/command/dashboard.py, src/command/incidents.py | tests/command/test_incidents.py, tests/command/browser_incidents.cjs, tests/command/team-lights.test.cjs | |
| REQ-OPS-009 | Command | R3 emergency alerts ranked as severity 0 above other Tower alerts | src/command/alerts.py, src/command/dashboard.html | tests/command/test_emergency_alerts.py, tests/command/message-wording.test.cjs | |
| REQ-TOW-014 | Tower | Runway Queue | src/tower/airport/scheduler.py, src/tower/airport/airport_repo.py | tests/tower/test_scheduler.py, tests/tower/test_post_hoc_scheduler.py | |
| REQ-TOW-015 | Tower | Conflicts Reorder the Queue | src/tower/airport/scheduler.py, src/tower/airport/airport_repo.py | tests/tower/test_scheduler.py, tests/tower/test_post_hoc_scheduler.py | |
| REQ-RAD-017 | Radar | Handle Unsafe Separation from Tower | src/radar/airplane/separation.py, src/radar/airplane/monitor.py | tests/radar/test_unsafe_separation.py, tests/radar/test_monitor.py | |
| REQ-RAD-018 | Radar | Conflict Signals to Tower | src/radar/airplane/conflicts.py, src/radar/airplane/monitor.py | tests/radar/test_conflicts.py, tests/radar/test_monitor.py | |
| REQ-RAD-019 | Radar | 30s Runway Delay before LANDED/PARKED or DEPARTED | src/radar/airplane/runway_delay.py, src/radar/airplane/monitor.py | tests/radar/test_runway_delay.py, tests/radar/test_monitor.py | |
| REQ-RAD-020 | Radar | Change Aircraft Position | src/radar/airplane/aircraft_repo.py, src/radar/airplane/__main__.py | tests/radar/test_set_position.py | |
| REQ-RAD-021 | Radar | Airplane Status Transitions (Flight, Landing, Parked, Departing) | src/radar/airplane/status.py, src/radar/airplane/runway_delay.py, src/radar/airplane/runway_requests.py | tests/radar/test_status_transitions.py, tests/radar/test_runway_delay.py | |
| REQ-RAD-022 | Radar | Emergency Signals to Tower (Hijacking, Sick Passenger) | src/radar/airplane/emergencies.py, src/radar/airplane/monitor.py, src/radar/airplane/arg_cli.py | tests/radar/test_emergencies.py | |
| REQ-TOW-016 | Tower | Land Only Over or Near the Airport | src/tower/airport/coordinates.py, src/tower/airport/scheduler.py, src/tower/airport/airport_repo.py | tests/tower/test_landing_zone.py | |
| REQ-TOW-017 | Tower | Emergencies Go to the Top of the Landing Queue | src/tower/airport/scheduler.py, src/tower/module/constants.py, src/tower/airport/__main__.py | tests/tower/test_emergencies.py | |
