"""Every MQTT message the bridge publishes, and the topics they go to.

    reolink2mqtt/bridge/status              online | offline   retained; also the bridge's Last Will
    reolink2mqtt/{camera}/status            online | offline   retained
    reolink2mqtt/{camera}/state/{detection} on | off           retained
    reolink2mqtt/{camera}/event/visitor     ring               never retained

plus one retained Home Assistant discovery message per camera, which turns those topics into a
device with one entity per detection.
"""

import json
import time
from dataclasses import dataclass, field

from reolink2mqtt.config import VISITOR, CameraConfig

ROOT = "reolink2mqtt"
DISCOVERY_PREFIX = "homeassistant"
# Home Assistant announces `online` here when it starts, which is the cue to send discovery again.
HOME_ASSISTANT_STATUS = f"{DISCOVERY_PREFIX}/status"
BRIDGE_STATUS = f"{ROOT}/bridge/status"

ONLINE, OFFLINE = "online", "offline"
ON, OFF = "on", "off"
# Home Assistant's standard event type for a doorbell. Its doorbell event entities must report it.
RING = "ring"

SUPPORT_URL = "https://github.com/kriansa/reolink2mqtt"

_ENTITY_NAMES = {
    "motion": "Motion",
    "person": "Person",
    "vehicle": "Vehicle",
    "pet": "Pet",
    "face": "Face",
    "package": "Package",
    VISITOR: "Visitor",
}
# Home Assistant has no device class for these, so they get an icon instead.
_ICONS = {
    "person": "mdi:walk",
    "vehicle": "mdi:car",
    "pet": "mdi:dog-side",
    "face": "mdi:face-recognition",
    "package": "mdi:package-variant-closed",
}


@dataclass(frozen=True)
class Message:
    topic: str
    payload: str
    retain: bool
    # When the message was made, so one that waited out a broker outage can be judged too old.
    created: float = field(default_factory=time.monotonic, compare=False)


def bridge_status(online: bool) -> Message:
    return Message(BRIDGE_STATUS, ONLINE if online else OFFLINE, retain=True)


def camera_status(camera: str, online: bool) -> Message:
    return Message(_camera_status_topic(camera), ONLINE if online else OFFLINE, retain=True)


def state(camera: str, detection: str, on: bool) -> Message:
    return Message(_state_topic(camera, detection), ON if on else OFF, retain=True)


def doorbell_ring(camera: str) -> Message:
    # Never retained: a retained ring would reach every later subscriber as a new one.
    return Message(_event_topic(camera, VISITOR), RING, retain=False)


def discovery(camera: CameraConfig, version: str) -> Message:
    """The message that makes Home Assistant create the camera's device and its entities.

    It uses Home Assistant's device discovery, one message for the whole camera. The topic carries
    the bridge's name where Home Assistant expects a node id, which it ignores, so that the broker
    can confine this account to homeassistant/+/reolink2mqtt/# instead of the whole prefix.
    """
    components = {}
    for detection in camera.detections:
        common = {
            "name": _ENTITY_NAMES[detection],
            "unique_id": f"{ROOT}_{camera.name}_{detection}",
        }
        if detection == VISITOR:
            component = {
                "platform": "event",
                **common,
                # Home Assistant's own doorbell triggers, such as "Doorbell rang", only react to
                # event entities of this class that report the standard `ring` event type.
                "device_class": "doorbell",
                "event_types": [RING],
                "state_topic": _event_topic(camera.name, detection),
                # The topic carries plain text; Home Assistant's event entity wants JSON.
                "value_template": '{"event_type": "{{ value }}"}',
            }
        else:
            component = {
                "platform": "binary_sensor",
                **common,
                "state_topic": _state_topic(camera.name, detection),
                "payload_on": ON,
                "payload_off": OFF,
            }
            if detection == "motion":
                component["device_class"] = "motion"
            else:
                component["icon"] = _ICONS[detection]

        # Without this, Home Assistant would make the entity id from the display name, so renaming
        # a camera's display name before it is first discovered would change every id. Tying it to
        # `name` keeps ids predictable and the same as the topics: binary_sensor.doorbell_motion.
        # Home Assistant only uses it when the entity is first created, so it never overrides an
        # id renamed in the UI.
        component["default_entity_id"] = f"{component['platform']}.{camera.name}_{detection}"
        components[detection] = component

    payload = {
        "device": {
            "identifiers": [f"{ROOT}_{camera.name}"],
            "name": camera.display_name,
            "manufacturer": "Reolink",
        },
        "origin": {"name": ROOT, "sw_version": version, "support_url": SUPPORT_URL},
        # An entity is only available while both the bridge and its camera are. The camera's own
        # status cannot cover the bridge: it is retained, so it would still say `online` after the
        # bridge died.
        "availability": [{"topic": BRIDGE_STATUS}, {"topic": _camera_status_topic(camera.name)}],
        "availability_mode": "all",
        "qos": 1,
        "components": components,
    }
    topic = f"{DISCOVERY_PREFIX}/device/{ROOT}/{camera.name}/config"
    return Message(topic, json.dumps(payload, separators=(",", ":")), retain=True)


def _camera_status_topic(camera: str) -> str:
    return f"{ROOT}/{camera}/status"


def _state_topic(camera: str, detection: str) -> str:
    return f"{ROOT}/{camera}/state/{detection}"


def _event_topic(camera: str, name: str) -> str:
    return f"{ROOT}/{camera}/event/{name}"
