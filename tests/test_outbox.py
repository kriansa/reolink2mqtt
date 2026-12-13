import asyncio

from reolink2mqtt.outbox import EVENT_MAX_AGE, Outbox
from reolink2mqtt.topics import Message


def test_backlog_has_the_latest_value_of_each_retained_topic_then_recent_events():
    outbox = Outbox()
    outbox.put(Message("a/state", "on", retain=True, created=0))
    outbox.put(Message("b/state", "on", retain=True, created=0))
    outbox.put(Message("a/state", "off", retain=True, created=1))
    outbox.put(Message("a/event", "ring", retain=False, created=100))

    backlog = outbox.take_backlog(now=100 + EVENT_MAX_AGE)
    assert [(m.topic, m.payload) for m in backlog] == [
        ("a/state", "off"),
        ("b/state", "on"),
        ("a/event", "ring"),
    ]


def test_events_that_waited_too_long_are_dropped():
    outbox = Outbox()
    outbox.put(Message("a/event", "ring", retain=False, created=0))
    assert outbox.take_backlog(now=EVENT_MAX_AGE + 1) == []


def test_backlog_empties_the_queue_but_keeps_the_latest_values():
    outbox = Outbox()
    outbox.put(Message("a/state", "on", retain=True, created=0))
    outbox.put(Message("a/event", "ring", retain=False, created=0))
    outbox.take_backlog(now=0)

    assert [m.topic for m in outbox.take_backlog(now=0)] == ["a/state"]


def test_next_returns_messages_in_order():
    async def scenario():
        outbox = Outbox()
        outbox.put_all([Message("a", "1", retain=True), Message("b", "2", retain=False)])
        return [(await outbox.next()).topic, (await outbox.next()).topic]

    assert asyncio.run(scenario()) == ["a", "b"]
