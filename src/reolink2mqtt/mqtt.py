"""The connection to the MQTT broker."""

import asyncio
import contextlib
import logging
import ssl
from collections.abc import Iterable

import aiomqtt

from reolink2mqtt import topics
from reolink2mqtt.config import MqttConfig
from reolink2mqtt.outbox import Outbox
from reolink2mqtt.topics import Message

_LOGGER = logging.getLogger(__name__)

RECONNECT_MIN_DELAY = 1.0
RECONNECT_MAX_DELAY = 60.0


async def run_mqtt(config: MqttConfig, outbox: Outbox, discovery: list[Message]) -> None:
    """Stay connected to the broker and publish whatever reaches the outbox, until cancelled."""
    # The broker publishes this for the bridge if the connection drops without a goodbye, which is
    # what marks every entity unavailable in Home Assistant when the bridge crashes.
    will = aiomqtt.Will(topics.BRIDGE_STATUS, topics.OFFLINE, qos=1, retain=True)
    tls_context = ssl.create_default_context() if config.tls else None

    delay = RECONNECT_MIN_DELAY
    while True:
        try:
            async with aiomqtt.Client(
                config.host,
                config.port,
                username=config.username,
                password=config.password,
                identifier=topics.ROOT,
                will=will,
                tls_context=tls_context,
            ) as client:
                _LOGGER.info("connected to the MQTT broker at %s:%d", config.host, config.port)
                delay = RECONNECT_MIN_DELAY
                try:
                    await _session(client, outbox, discovery)
                except asyncio.CancelledError:
                    await _say_goodbye(client)
                    raise
        except* aiomqtt.MqttError as errors:
            _LOGGER.warning(
                "MQTT broker at %s:%d unreachable or disconnected (%s); retrying in %d s",
                config.host,
                config.port,
                errors.exceptions[0],
                delay,
            )
        await asyncio.sleep(delay)
        delay = min(delay * 2, RECONNECT_MAX_DELAY)


async def _session(client: aiomqtt.Client, outbox: Outbox, discovery: list[Message]) -> None:
    await client.subscribe(topics.HOME_ASSISTANT_STATUS, qos=1)
    await _publish(client, topics.bridge_status(True))
    await _publish_all(client, discovery)
    await _publish_all(client, outbox.take_backlog())
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(_forward(client, outbox))
        tasks.create_task(_resend_discovery_when_home_assistant_starts(client, discovery))


async def _forward(client: aiomqtt.Client, outbox: Outbox) -> None:
    while True:
        message = await outbox.next()
        try:
            await _publish(client, message)
        except aiomqtt.MqttError:
            # A retained topic is republished from the outbox's latest values on reconnect anyway,
            # but a doorbell press exists only in the queue, so it goes back in.
            if not message.retain:
                outbox.put(message)
            raise


async def _resend_discovery_when_home_assistant_starts(
    client: aiomqtt.Client, discovery: list[Message]
) -> None:
    # Discovery messages are retained, so a restarted Home Assistant reads them from the broker by
    # itself. Sending them again when it announces itself is what Home Assistant recommends, and
    # covers a broker that lost its retained messages.
    async for message in client.messages:
        if message.topic.matches(topics.HOME_ASSISTANT_STATUS) and message.payload in (
            topics.ONLINE,
            topics.ONLINE.encode(),
        ):
            _LOGGER.info("Home Assistant started; sending discovery again")
            await _publish_all(client, discovery)


async def _say_goodbye(client: aiomqtt.Client) -> None:
    # The broker only publishes the Last Will when a connection drops without warning, so a clean
    # shutdown has to announce `offline` itself.
    with contextlib.suppress(aiomqtt.MqttError, TimeoutError):
        async with asyncio.timeout(3):
            await _publish(client, topics.bridge_status(False))


async def _publish(client: aiomqtt.Client, message: Message) -> None:
    await client.publish(message.topic, message.payload, qos=1, retain=message.retain)


async def _publish_all(client: aiomqtt.Client, messages: Iterable[Message]) -> None:
    for message in messages:
        await _publish(client, message)
