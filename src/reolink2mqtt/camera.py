"""One camera's connection on port 9000, the protocol the Reolink app itself uses.

The connection is made with reolink_aio, the library behind Home Assistant's Reolink integration,
but only its connection handling is used: logging in, subscribing to events, and the keep-alive that
reconnects after the camera drops. The bridge reads the event messages itself (see events.py).

That library is written to read a camera's settings through the camera's web interface, and when
its usual start-up (Host.get_host_data) finds that interface switched off, it switches it back on
through port 9000 without asking. This bridge must never change anything on a camera, so it never
runs that start-up, and the two library functions that switch a camera's ports on or off are
replaced with ones that refuse.

Doing that takes a few of the library's private attributes, marked "private" below. They are why
reolink-aio is pinned to one exact version, and tests/test_camera.py fails if a new version moves
them.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable

from reolink_aio.api import Host
from reolink_aio.exceptions import ReolinkError

from reolink2mqtt.config import CameraConfig
from reolink2mqtt.events import Snapshot, parse_alarm_events

_LOGGER = logging.getLogger(__name__)

# A camera with one lens reports everything as channel 0.
CHANNEL = 0
# The kind of message that carries motion, object detections and doorbell presses.
EVENT_MESSAGE_ID = 33

# How often to check that the connection is still up.
CHECK_INTERVAL = 10.0
# How long to wait before trying again when a camera cannot be reached at start-up.
RETRY_INTERVAL = 30.0


class PortChangeRefusedError(RuntimeError):
    """Something tried to switch a camera's ports on or off, which this bridge never does."""


class CameraLink:
    """Keeps one camera's connection open and passes on what it reports.

    Must be created inside the running event loop: the library opens a web session and binds to
    the loop as soon as it is constructed.
    """

    def __init__(
        self,
        camera: CameraConfig,
        username: str,
        password: str,
        on_snapshot: Callable[[Snapshot], None],
        on_status: Callable[[bool], None],
    ) -> None:
        self.camera = camera
        self._on_snapshot = on_snapshot
        self._on_status = on_status
        self._online: bool | None = None
        self.host = Host(camera.host, username, password, bc_only=True)
        prepare_host(self.host, self._receive)

    async def run(self) -> None:
        """Connect, then keep reporting whether the camera is reachable, until cancelled."""
        try:
            await self._connect()
            while True:
                await asyncio.sleep(CHECK_INTERVAL)
                # Restarts the library's keep-alive if it ever stopped running; otherwise does
                # nothing. The keep-alive is what reconnects and logs in again after a drop.
                await self.host.baichuan.check_subscribe_events()
                self._report(self.host.baichuan.session_active)
        finally:
            await self._close()

    async def _connect(self) -> None:
        failures = 0
        while True:
            try:
                await self.host.baichuan.login()
                await self.host.baichuan.subscribe_events()
            except (ReolinkError, OSError, TimeoutError) as err:
                failures += 1
                if failures == 1:
                    _LOGGER.warning(
                        "%s: cannot connect to %s (%s); retrying every %d s",
                        self.camera.name,
                        self.camera.host,
                        err,
                        RETRY_INTERVAL,
                    )
                self._report(False)
                await asyncio.sleep(RETRY_INTERVAL)
            else:
                _LOGGER.info(
                    "%s: connected to %s and subscribed to its events",
                    self.camera.name,
                    self.camera.host,
                )
                self._report(True)
                return

    def _receive(self, xml: str) -> None:
        # This runs inside the library's receive loop, so nothing may escape from it.
        try:
            for snapshot in parse_alarm_events(xml):
                if snapshot.channel == CHANNEL:
                    self._on_snapshot(snapshot)
        except Exception:
            _LOGGER.exception("%s: could not handle an event message: %s", self.camera.name, xml)

    def _report(self, online: bool) -> None:
        if online == self._online:
            return
        if self._online is not None:
            _LOGGER.log(
                logging.INFO if online else logging.WARNING,
                "%s is now %s",
                self.camera.name,
                "reachable" if online else "unreachable",
            )
        self._online = online
        self._on_status(online)

    async def _close(self) -> None:
        # Stops the keep-alive, then logs out and closes the library's unused web session.
        with contextlib.suppress(Exception):
            async with asyncio.timeout(5):
                await self.host.baichuan.unsubscribe_events()
                await self.host.logout()


def prepare_host(host: Host, receive: Callable[[str], None]) -> None:
    """Make a Host safe and usable without the library's usual start-up."""
    # Private. The start-up would fill these in. Without them the library treats every event
    # message as coming from an unknown channel: it discards them, and its keep-alive keeps
    # re-subscribing instead of sending a plain keep-alive.
    host._channels = [CHANNEL]
    host._stream_channels = [CHANNEL]

    # set_port_enabled is what switches a port on or off over port 9000; _login_open_port (private)
    # is the step that calls it when logging in through the web interface fails.
    host.baichuan.set_port_enabled = _refuse_port_change
    host._login_open_port = _refuse_port_change

    # Private. Every message the camera sends passes through _parse_xml, which only keeps what the
    # library needs for Home Assistant. Wrapping it is how the bridge sees the raw event messages.
    library_parse = host.baichuan._parse_xml

    def parse(cmd_id: int, xml: str, *args, **kwargs):
        if cmd_id == EVENT_MESSAGE_ID:
            receive(xml)
        return library_parse(cmd_id, xml, *args, **kwargs)

    host.baichuan._parse_xml = parse


async def _refuse_port_change(*_args, **_kwargs) -> None:
    raise PortChangeRefusedError("reolink2mqtt never switches a camera's ports on or off")
