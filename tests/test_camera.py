"""Checks the parts of reolink_aio the bridge depends on but the library does not promise to keep.

If any of these fail after upgrading reolink-aio, read camera.py before changing anything: the
failure means a private attribute moved, and the bridge could silently stop receiving events, or
lose its guarantee that it never switches a camera's ports on.
"""

import asyncio

import pytest
from reolink_aio.api import Host
from reolink_aio.baichuan import Baichuan

from reolink2mqtt.camera import PortChangeRefusedError, prepare_host
from tests import samples


async def make_host() -> tuple[Host, list[str]]:
    host = Host("192.0.2.1", "admin", "password", bc_only=True)
    received: list[str] = []
    prepare_host(host, received.append)
    return host, received


def run(coroutine):
    async def wrapper():
        host, received = await make_host()
        try:
            return await coroutine(host, received)
        finally:
            await host.logout()

    return asyncio.run(wrapper())


def test_the_private_attributes_the_bridge_replaces_still_exist():
    # Assigning to an attribute that no longer exists creates a new one the library never reads,
    # so prepare_host would appear to work while doing nothing. So check them on a Host that
    # prepare_host has not touched yet.
    async def check():
        host = Host("192.0.2.1", "admin", "password", bc_only=True)
        try:
            assert isinstance(vars(host).get("_channels"), list)
            assert isinstance(vars(host).get("_stream_channels"), list)
            assert host.baichuan_only
        finally:
            await host.logout()

    asyncio.run(check())
    assert callable(getattr(Host, "_login_open_port", None))
    assert callable(getattr(Baichuan, "_parse_xml", None))
    assert callable(getattr(Baichuan, "set_port_enabled", None))


def test_event_messages_reach_the_bridge_and_the_library_still_reads_them():
    async def check(host, received):
        host.baichuan._parse_xml(33, samples.MOTION)
        assert received == [samples.MOTION]
        # The library accepting the event proves the channel set by prepare_host is the one it
        # checks: without it, it would discard the message and keep re-subscribing.
        assert host.motion_detected(0)

    run(check)


def test_other_messages_do_not_reach_the_bridge():
    async def check(host, received):
        host.baichuan._parse_xml(78, "<body/>")
        assert received == []

    run(check)


@pytest.mark.parametrize("call", ["set_port_enabled", "login_open_port"])
def test_switching_ports_is_refused(call):
    async def check(host, _received):
        with pytest.raises(PortChangeRefusedError):
            if call == "set_port_enabled":
                await host.baichuan.set_port_enabled(None, True)
            else:
                await host._login_open_port()

    run(check)
