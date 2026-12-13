"""Command-line entry point: `reolink2mqtt --config config.yml`."""

import argparse
import asyncio
import logging
import os
import signal
import sys
from importlib.metadata import version
from pathlib import Path

from reolink2mqtt.bridge import run_bridge
from reolink2mqtt.config import Config, ConfigError, load_config

_LOGGER = logging.getLogger("reolink2mqtt")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="reolink2mqtt", description="Publish Reolink camera events to MQTT."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(os.environ.get("REOLINK2MQTT_CONFIG", "/config/config.yml")),
        help="path to the YAML configuration (default: $REOLINK2MQTT_CONFIG or /config/config.yml)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        # No timestamp: the journal, or whatever collects the output, adds its own.
        format="%(levelname)s %(name)s: %(message)s",
    )

    try:
        config = load_config(args.config, os.environ)
    except ConfigError as err:
        _LOGGER.error("configuration error: %s", err)
        sys.exit(2)

    asyncio.run(_run(config))


async def _run(config: Config) -> None:
    # Podman and systemd stop a container with SIGTERM. Cancelling the main task on it, the same as
    # Ctrl-C does, lets the bridge publish `offline`, log out of the cameras and exit 0, instead of
    # being killed by the signal with nothing cleaned up.
    main_task = asyncio.current_task()
    assert main_task is not None
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, main_task.cancel)
    loop.add_signal_handler(signal.SIGINT, main_task.cancel)

    _LOGGER.info(
        "starting reolink2mqtt %s with %d camera(s)", version("reolink2mqtt"), len(config.cameras)
    )
    try:
        await run_bridge(config, version("reolink2mqtt"))
    except asyncio.CancelledError:
        _LOGGER.info("stopped")


if __name__ == "__main__":
    main()
