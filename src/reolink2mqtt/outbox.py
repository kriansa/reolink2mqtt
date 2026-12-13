"""Holds the messages on their way to the broker, including while it cannot be reached."""

import asyncio
import time
from collections.abc import Iterable

from reolink2mqtt.topics import Message

# How long a doorbell press may wait for the broker. A ring announced minutes after it happened
# would send someone to an empty door, so an older one is dropped instead.
EVENT_MAX_AGE = 30.0


class Outbox:
    """A queue in front of the broker connection.

    A retained topic only ever needs its latest value, so the outbox also keeps that per topic. A
    new connection publishes those first, which brings every topic up to date at once, however much
    changed while the broker was away.
    """

    def __init__(self) -> None:
        self._latest: dict[str, Message] = {}
        self._queue: asyncio.Queue[Message] = asyncio.Queue()

    def put(self, message: Message) -> None:
        if message.retain:
            self._latest[message.topic] = message
        self._queue.put_nowait(message)

    def put_all(self, messages: Iterable[Message]) -> None:
        for message in messages:
            self.put(message)

    def take_backlog(self, now: float | None = None) -> list[Message]:
        """Empty the queue, and return what a fresh connection has to publish: the latest value of
        every retained topic, then the doorbell presses that are still recent enough to matter."""
        now = time.monotonic() if now is None else now
        events = []
        while not self._queue.empty():
            message = self._queue.get_nowait()
            if not message.retain and now - message.created <= EVENT_MAX_AGE:
                events.append(message)
        return [*self._latest.values(), *events]

    async def next(self) -> Message:
        return await self._queue.get()
