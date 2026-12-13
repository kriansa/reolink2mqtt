import json

from reolink2mqtt import topics
from reolink2mqtt.config import CameraConfig


def test_status_state_and_event_messages():
    assert topics.bridge_status(True) == topics.Message(
        "reolink2mqtt/bridge/status", "online", True
    )
    assert topics.camera_status("gate", False) == topics.Message(
        "reolink2mqtt/gate/status", "offline", True
    )
    assert topics.state("gate", "motion", True) == topics.Message(
        "reolink2mqtt/gate/state/motion", "on", True
    )
    assert topics.doorbell_ring("doorbell") == topics.Message(
        "reolink2mqtt/doorbell/event/visitor", "ring", False
    )


def test_discovery_describes_one_device_with_an_entity_per_detection():
    camera = CameraConfig(
        "doorbell", "192.0.2.1", ("motion", "person", "visitor"), display_name="Front door"
    )
    message = topics.discovery(camera, "1.2.3")

    # The bridge's name sits where Home Assistant expects a node id, which is what lets the broker
    # confine the account to homeassistant/+/reolink2mqtt/#.
    assert message.topic == "homeassistant/device/reolink2mqtt/doorbell/config"
    assert message.retain

    payload = json.loads(message.payload)
    assert payload["device"]["identifiers"] == ["reolink2mqtt_doorbell"]
    assert payload["device"]["name"] == "Front door"
    assert payload["origin"]["sw_version"] == "1.2.3"
    assert payload["availability"] == [
        {"topic": "reolink2mqtt/bridge/status"},
        {"topic": "reolink2mqtt/doorbell/status"},
    ]
    assert payload["availability_mode"] == "all"
    assert list(payload["components"]) == ["motion", "person", "visitor"]

    motion = payload["components"]["motion"]
    assert motion["platform"] == "binary_sensor"
    assert motion["device_class"] == "motion"
    assert motion["state_topic"] == "reolink2mqtt/doorbell/state/motion"
    assert (motion["payload_on"], motion["payload_off"]) == ("on", "off")
    assert motion["unique_id"] == "reolink2mqtt_doorbell_motion"
    # From the camera's name, not its display name, so ids match the topics.
    assert motion["default_entity_id"] == "binary_sensor.doorbell_motion"

    assert payload["components"]["person"]["icon"] == "mdi:walk"

    visitor = payload["components"]["visitor"]
    assert visitor["platform"] == "event"
    assert visitor["device_class"] == "doorbell"
    # Home Assistant requires the standard `ring` event type on doorbell event entities.
    assert visitor["event_types"] == ["ring"]
    assert visitor["state_topic"] == "reolink2mqtt/doorbell/event/visitor"
    assert visitor["default_entity_id"] == "event.doorbell_visitor"


def test_the_display_name_defaults_to_the_camera_name():
    payload = json.loads(topics.discovery(CameraConfig("gate", "x", ("motion",)), "0").payload)
    assert payload["device"]["name"] == "gate"


def test_unique_ids_differ_between_cameras():
    ids = set()
    for name in ("gate", "doorbell"):
        payload = json.loads(topics.discovery(CameraConfig(name, "x", ("motion",)), "0").payload)
        ids.add(payload["components"]["motion"]["unique_id"])
    assert len(ids) == 2
