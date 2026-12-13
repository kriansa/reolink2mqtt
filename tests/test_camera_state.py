from reolink2mqtt.camera_state import CameraState
from reolink2mqtt.config import CameraConfig
from reolink2mqtt.events import parse_alarm_events
from tests import samples


def snapshot(xml: str):
    [result] = parse_alarm_events(xml)
    return result


def published(messages):
    return [(m.topic, m.payload, m.retain) for m in messages]


DOORBELL = CameraConfig("doorbell", "192.0.2.1", ("motion", "person", "vehicle", "visitor"))


def test_first_report_publishes_every_configured_state():
    state = CameraState(DOORBELL)
    assert published(state.update(snapshot(samples.MOTION))) == [
        ("reolink2mqtt/doorbell/state/motion", "on", True),
        ("reolink2mqtt/doorbell/state/person", "off", True),
        ("reolink2mqtt/doorbell/state/vehicle", "off", True),
    ]


def test_only_changes_are_published_afterwards():
    state = CameraState(DOORBELL)
    state.update(snapshot(samples.MOTION))
    assert state.update(snapshot(samples.MOTION)) == []
    assert published(state.update(snapshot(samples.MOTION_AND_VEHICLE))) == [
        ("reolink2mqtt/doorbell/state/vehicle", "on", True),
    ]
    assert published(state.update(snapshot(samples.NOTHING))) == [
        ("reolink2mqtt/doorbell/state/motion", "off", True),
        ("reolink2mqtt/doorbell/state/vehicle", "off", True),
    ]


def test_detections_not_configured_are_not_published():
    gate = CameraState(CameraConfig("gate", "192.0.2.2", ("motion",)))
    messages = gate.update(snapshot(samples.PERSON_AND_VEHICLE_WITHOUT_MOTION))
    assert published(messages) == [("reolink2mqtt/gate/state/motion", "off", True)]


def test_a_press_is_published_once_when_the_doorbell_becomes_pressed():
    state = CameraState(DOORBELL)
    state.update(snapshot(samples.NOTHING))

    press = ("reolink2mqtt/doorbell/event/visitor", "ring", False)
    assert press in published(state.update(snapshot(samples.VISITOR)))
    # Still pressed in the next report: the same press, not a new one.
    assert press not in published(state.update(snapshot(samples.VISITOR)))
    state.update(snapshot(samples.NOTHING))
    assert press in published(state.update(snapshot(samples.VISITOR)))


def test_the_first_report_never_counts_as_a_press():
    state = CameraState(DOORBELL)
    topics = [m.topic for m in state.update(snapshot(samples.VISITOR))]
    assert "reolink2mqtt/doorbell/event/visitor" not in topics


def test_presses_are_ignored_when_visitor_is_not_configured():
    state = CameraState(CameraConfig("doorbell", "192.0.2.1", ("motion",)))
    state.update(snapshot(samples.NOTHING))
    assert published(state.update(snapshot(samples.VISITOR))) == [
        ("reolink2mqtt/doorbell/state/motion", "on", True),
    ]


def test_unknown_types_are_logged_once(caplog):
    state = CameraState(DOORBELL)
    state.update(snapshot(samples.alarm_event("none", "cry")))
    state.update(snapshot(samples.alarm_event("none", "cry")))
    assert [r.getMessage() for r in caplog.records] == [
        "doorbell reported an object type this bridge does not know: 'cry'"
    ]
