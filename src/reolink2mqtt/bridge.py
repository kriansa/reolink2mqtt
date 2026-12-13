"""Connects every camera to the broker."""

import asyncio

from reolink2mqtt import topics
from reolink2mqtt.camera import CameraLink
from reolink2mqtt.camera_state import CameraState
from reolink2mqtt.config import Config
from reolink2mqtt.mqtt import run_mqtt
from reolink2mqtt.outbox import Outbox


async def run_bridge(config: Config, version: str) -> None:
    """Run until cancelled. Ends with an exception only on a fault the bridge cannot recover from;
    an unreachable camera or broker is retried instead."""
    outbox = Outbox()
    discovery = [topics.discovery(camera, version) for camera in config.cameras]

    links = []
    for camera in config.cameras:
        state = CameraState(camera)
        # Every camera starts out offline, until its connection says otherwise.
        outbox.put(topics.camera_status(camera.name, False))
        links.append(
            CameraLink(
                camera,
                config.camera_username,
                config.camera_password,
                on_snapshot=lambda snapshot, state=state: outbox.put_all(state.update(snapshot)),
                on_status=lambda online, name=camera.name: outbox.put(
                    topics.camera_status(name, online)
                ),
            )
        )

    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(run_mqtt(config.mqtt, outbox, discovery))
        for link in links:
            tasks.create_task(link.run())
