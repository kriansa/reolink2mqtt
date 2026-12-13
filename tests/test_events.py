from reolink2mqtt.events import parse_alarm_events
from tests import samples


def only(xml: str):
    [snapshot] = parse_alarm_events(xml)
    return snapshot


def test_nothing_happening():
    snapshot = only(samples.NOTHING)
    assert snapshot.channel == 0
    assert not snapshot.motion
    assert not snapshot.visitor
    assert snapshot.objects == frozenset()


def test_motion_alone():
    snapshot = only(samples.MOTION)
    assert snapshot.motion
    assert snapshot.objects == frozenset()


def test_objects_are_independent_of_motion():
    # Seen on the doorbell: a person and a vehicle still reported after motion had ended.
    snapshot = only(samples.PERSON_AND_VEHICLE_WITHOUT_MOTION)
    assert not snapshot.motion
    assert snapshot.objects == {"person", "vehicle"}


def test_camera_names_become_published_names():
    snapshot = only(samples.alarm_event("none", "people,vehicle,dog_cat,face,package"))
    assert snapshot.objects == {"person", "vehicle", "pet", "face", "package"}
    assert snapshot.unknown_types == frozenset()


def test_visitor():
    snapshot = only(samples.VISITOR)
    assert snapshot.visitor
    assert snapshot.motion
    assert snapshot.objects == {"person"}


def test_other_type_counts_as_motion():
    snapshot = only(samples.alarm_event("none", "other"))
    assert snapshot.motion
    assert snapshot.objects == frozenset()
    assert snapshot.unknown_types == frozenset()


def test_unknown_types_are_kept_apart():
    snapshot = only(samples.alarm_event("none", "people,cry"))
    assert snapshot.objects == {"person"}
    assert snapshot.unknown_types == {"cry"}


def test_empty_and_missing_lists():
    xml = "<body><AlarmEventList><AlarmEvent><channelId>0</channelId><AItype/></AlarmEvent>"
    xml += "</AlarmEventList></body>"
    snapshot = only(xml)
    assert not snapshot.motion
    assert snapshot.objects == frozenset()


def test_one_snapshot_per_channel_and_events_without_a_channel_are_skipped():
    xml = (
        "<body><AlarmEventList>"
        "<AlarmEvent><channelId>0</channelId><status>MD</status></AlarmEvent>"
        "<AlarmEvent><status>MD</status></AlarmEvent>"
        "<AlarmEvent><channelId>1</channelId><status>none</status></AlarmEvent>"
        "</AlarmEventList></body>"
    )
    snapshots = parse_alarm_events(xml)
    assert [(s.channel, s.motion) for s in snapshots] == [(0, True), (1, False)]


def test_other_message_kinds_give_nothing():
    xml = "<body><DayNightEventList><DayNightEvent><channelId>0</channelId>"
    xml += "<mode>day</mode></DayNightEvent></DayNightEventList></body>"
    assert parse_alarm_events(xml) == []
