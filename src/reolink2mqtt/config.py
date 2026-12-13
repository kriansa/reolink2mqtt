"""Loads the bridge's configuration: a YAML file for the settings, environment variables for the two
passwords, so the file can be kept in a repository without any secret in it."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

MQTT_PASSWORD_VARIABLE = "REOLINK2MQTT_MQTT_PASSWORD"
CAMERA_PASSWORD_VARIABLE = "REOLINK2MQTT_CAMERA_PASSWORD"

# Detections that are on or off for a while, such as a person standing in view.
STATE_DETECTIONS = ("motion", "person", "vehicle", "pet", "face", "package")
# A detection that only happens at an instant: the doorbell button being pressed. "visitor" is
# what Reolink calls it.
VISITOR = "visitor"
DETECTIONS = (*STATE_DETECTIONS, VISITOR)

# A camera name becomes a level of every MQTT topic and the start of its Home Assistant entity ids,
# such as binary_sensor.doorbell_motion. Entity ids allow only lowercase letters, digits and '_',
# so names are limited to those. "bridge" is taken by the bridge's own status topic.
_CAMERA_NAME = re.compile(r"[a-z0-9_]+")
_RESERVED_NAMES = {"bridge"}


class ConfigError(Exception):
    """The configuration cannot be used. The message says what to fix."""


@dataclass(frozen=True)
class MqttConfig:
    host: str
    port: int
    username: str
    password: str
    tls: bool


@dataclass(frozen=True)
class CameraConfig:
    name: str
    host: str
    # Which detections to publish. Cameras differ in what they can detect, and the bridge cannot ask
    # them without switching on their web interface, so each camera lists its own.
    detections: tuple[str, ...]
    # The device's name in Home Assistant. Free text, unlike `name`, which has to fit in topics and
    # entity ids. Defaults to `name`.
    display_name: str = ""

    def __post_init__(self) -> None:
        if not self.display_name:
            object.__setattr__(self, "display_name", self.name)


@dataclass(frozen=True)
class Config:
    mqtt: MqttConfig
    camera_username: str
    camera_password: str
    cameras: tuple[CameraConfig, ...]


def load_config(path: Path, environ: Mapping[str, str]) -> Config:
    try:
        raw = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as err:
        raise ConfigError(f"cannot read {path}: {err}") from err

    root = _mapping(raw, "the configuration file", required={"mqtt", "camera_login", "cameras"})
    mqtt = _mapping(root["mqtt"], "mqtt", required={"host", "username"}, optional={"port", "tls"})
    login = _mapping(root["camera_login"], "camera_login", required={"username"})

    tls = _typed(mqtt.get("tls", True), bool, "mqtt.tls")
    cameras = _cameras(root["cameras"])

    return Config(
        mqtt=MqttConfig(
            host=_typed(mqtt["host"], str, "mqtt.host"),
            port=_typed(mqtt.get("port", 8883 if tls else 1883), int, "mqtt.port"),
            username=_typed(mqtt["username"], str, "mqtt.username"),
            password=_secret(environ, MQTT_PASSWORD_VARIABLE),
            tls=tls,
        ),
        camera_username=_typed(login["username"], str, "camera_login.username"),
        camera_password=_secret(environ, CAMERA_PASSWORD_VARIABLE),
        cameras=cameras,
    )


def _cameras(raw: Any) -> tuple[CameraConfig, ...]:
    if not isinstance(raw, list) or not raw:
        raise ConfigError("cameras must be a list with at least one camera")

    cameras = []
    for index, item in enumerate(raw):
        where = f"cameras[{index}]"
        entry = _mapping(
            item, where, required={"name", "host", "detections"}, optional={"display_name"}
        )
        name = _typed(entry["name"], str, f"{where}.name")
        if not _CAMERA_NAME.fullmatch(name) or name in _RESERVED_NAMES:
            raise ConfigError(
                f"{where}.name {name!r} must use only lowercase letters, digits and '_', "
                f"and cannot be {' or '.join(sorted(_RESERVED_NAMES))}"
            )
        display_name = _typed(entry.get("display_name", name), str, f"{where}.display_name")
        if not display_name.strip():
            raise ConfigError(f"{where}.display_name cannot be empty")

        detections = entry["detections"]
        if not isinstance(detections, list) or not detections:
            raise ConfigError(f"{where}.detections must be a list with at least one detection")
        unknown = [d for d in detections if d not in DETECTIONS]
        if unknown:
            raise ConfigError(
                f"{where}.detections has unknown {unknown}; valid ones are {list(DETECTIONS)}"
            )

        cameras.append(
            CameraConfig(
                name=name,
                host=_typed(entry["host"], str, f"{where}.host"),
                detections=tuple(dict.fromkeys(detections)),
                display_name=display_name.strip(),
            )
        )

    names = [camera.name for camera in cameras]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ConfigError(f"camera names must be unique; repeated: {duplicates}")
    return tuple(cameras)


def _mapping(
    raw: Any, where: str, *, required: set[str], optional: frozenset[str] | set[str] = frozenset()
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where} must be a mapping")
    missing = required - raw.keys()
    if missing:
        raise ConfigError(f"{where} is missing {sorted(missing)}")
    # Rejecting unknown keys is what turns a misspelt setting into an error instead of a default.
    unknown = raw.keys() - required - optional
    if unknown:
        raise ConfigError(f"{where} has unknown keys {sorted(unknown)}")
    return raw


def _typed[T](value: Any, kind: type[T], where: str) -> T:
    # bool is a subclass of int in Python, so `port: true` would otherwise pass as port 1.
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise ConfigError(f"{where} must be a {kind.__name__}, got {value!r}")
    return value


def _secret(environ: Mapping[str, str], variable: str) -> str:
    value = environ.get(variable, "")
    if not value:
        raise ConfigError(f"the environment variable {variable} must be set")
    return value
