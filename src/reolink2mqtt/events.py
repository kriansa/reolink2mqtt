"""Reads the event messages a camera pushes over port 9000.

A camera sends one of these whenever anything it watches for starts or stops. Each message carries
the camera's complete current state, not just what changed, for example:

    <AlarmEvent>
      <channelId>0</channelId>
      <status>MD</status>
      <AItype>people,vehicle</AItype>
    </AlarmEvent>

So one message alone is enough to know what is on and what is off.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass

# The camera's name for each kind of object it recognises, mapped to the name the bridge publishes.
OBJECT_TYPES = {
    "people": "person",
    "vehicle": "vehicle",
    "dog_cat": "pet",
    "face": "face",
    "package": "package",
}

# What the camera writes in a list that has nothing in it.
_EMPTY = {"", "none"}

# Some firmware reports plain motion as an object type called "other", instead of in <status>.
_PLAIN_MOTION_TYPE = "other"


@dataclass(frozen=True)
class Snapshot:
    """Everything one camera reported in one message."""

    channel: int
    motion: bool
    # True while someone is pressing, or has just pressed, the doorbell button.
    visitor: bool
    # The published names of the objects currently seen: person, vehicle, pet, face, package.
    objects: frozenset[str]
    # Object types this bridge does not know yet, kept so they can be logged rather than lost.
    unknown_types: frozenset[str]


def parse_alarm_events(xml: str) -> list[Snapshot]:
    """Return one snapshot per channel in an event message. A camera with one lens has channel 0."""
    snapshots = []
    for event in ET.fromstring(xml).iter("AlarmEvent"):
        channel = event.findtext("channelId")
        if channel is None:
            continue

        # <status> is searched as text, the same way reolink_aio does, rather than split into
        # values: no message carrying a doorbell press has been captured yet, so how the camera
        # separates "visitor" from "MD" in it is unknown. <AItype> is comma-separated, as seen in
        # captured messages such as "people,vehicle".
        status = event.findtext("status") or ""
        types = _split(event.findtext("AItype"))
        snapshots.append(
            Snapshot(
                channel=int(channel),
                motion="MD" in status or _PLAIN_MOTION_TYPE in types,
                visitor="visitor" in status,
                objects=frozenset(OBJECT_TYPES[t] for t in types if t in OBJECT_TYPES),
                unknown_types=frozenset(types - OBJECT_TYPES.keys() - {_PLAIN_MOTION_TYPE}),
            )
        )
    return snapshots


def _split(text: str | None) -> set[str]:
    return {part.strip() for part in (text or "").split(",")} - _EMPTY
