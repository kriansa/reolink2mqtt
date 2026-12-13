"""Turns each report from a camera into the messages that bring its topics up to date."""

import logging

from reolink2mqtt import topics
from reolink2mqtt.config import STATE_DETECTIONS, VISITOR, CameraConfig
from reolink2mqtt.events import Snapshot
from reolink2mqtt.topics import Message

_LOGGER = logging.getLogger(__name__)


class CameraState:
    """Remembers what one camera last reported, so only what changed gets published."""

    def __init__(self, camera: CameraConfig) -> None:
        self._camera = camera
        self._states = [d for d in camera.detections if d in STATE_DETECTIONS]
        self._publishes_visitor = VISITOR in camera.detections
        self._last: Snapshot | None = None
        self._logged_unknown: set[str] = set()

    def update(self, snapshot: Snapshot) -> list[Message]:
        for kind in sorted(snapshot.unknown_types - self._logged_unknown):
            self._logged_unknown.add(kind)
            _LOGGER.warning(
                "%s reported an object type this bridge does not know: %r", self._camera.name, kind
            )

        messages = []
        for detection in self._states:
            now = _is_on(snapshot, detection)
            if self._last is None or _is_on(self._last, detection) != now:
                messages.append(topics.state(self._camera.name, detection, now))

        # A press is published when the doorbell goes from not pressed to pressed. The first report
        # after the bridge starts has nothing to compare against, so it never counts as a press:
        # a ring announced just because the bridge restarted would be worse than one missed.
        newly_pressed = self._last is not None and snapshot.visitor and not self._last.visitor
        if self._publishes_visitor and newly_pressed:
            messages.append(topics.doorbell_ring(self._camera.name))

        self._last = snapshot
        return messages


def _is_on(snapshot: Snapshot, detection: str) -> bool:
    return snapshot.motion if detection == "motion" else detection in snapshot.objects
