"""REQ-OPS-009: emergencies rank as severity 0."""
import json

import pytest
from src.command.alerts import project_alerts

SEPARATION = dict(type='UNSAFE_SEPARATION', separation_id=1, aircraft_id='B2', other_aircraft_id='C3')
FUEL = dict(type='CONFLICT', conflict_id=1, severity=2, aircraft_id='D4', reason='Low on Gas')


def projection(*events):
    return project_alerts([(i, json.dumps(e)) for i, e in enumerate(events, 1)])


@pytest.mark.parametrize('reason', ['Hijacking', 'Sick Passenger', 'SICK_PASSENGER'])
def test_emergency_reason_ranks_above_other_alerts(reason):
    emergency = dict(type='CONFLICT', conflict_id=2, severity=2, aircraft_id='A1', reason=reason)
    active = projection(FUEL, SEPARATION, emergency)['active']
    assert [a['severity'] for a in active] == [0, 1, 2]
    assert active[0]['aircraft_id'] == 'A1'


def test_severity_zero_conflict_is_an_emergency():
    state = projection(dict(type='CONFLICT', conflict_id=3, severity=0, aircraft_id='A1', reason='Other'))
    assert state['active'][0]['severity'] == 0


def test_matching_resolution_clears_the_emergency():
    opening = dict(type='CONFLICT', conflict_id=4, aircraft_id='A1', reason='Hijacking')
    state = projection(opening, {**opening, 'type': 'CONFLICT_RESOLVED'})
    assert state['active'] == []
    assert state['recent'][0]['severity'] == 0


def test_ordinary_conflict_stays_severity_two():
    assert projection(FUEL)['active'][0]['severity'] == 2


def test_emergency_message_type_is_also_accepted():
    opening = dict(type='EMERGENCY', emergency_id=5, aircraft_id='A1', reason='Hijacking')
    assert projection(FUEL, opening)['active'][0]['severity'] == 0
    assert projection(opening, {**opening, 'type': 'EMERGENCY_RESOLVED'})['active'] == []
