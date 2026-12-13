import textwrap

import pytest

from reolink2mqtt.config import ConfigError, load_config

ENVIRON = {
    "REOLINK2MQTT_MQTT_PASSWORD": "mqtt-secret",
    "REOLINK2MQTT_CAMERA_PASSWORD": "cam-secret",
}

VALID = """
mqtt:
  host: mqtt.example.com
  username: reolink2mqtt
camera_login:
  username: admin
cameras:
  - name: doorbell
    display_name: Front door
    host: 192.0.2.1
    detections: [motion, person, visitor]
  - name: outside_left
    host: 192.0.2.2
    detections: [motion]
"""


def load(tmp_path, text, environ=ENVIRON):
    path = tmp_path / "config.yml"
    path.write_text(textwrap.dedent(text))
    return load_config(path, environ)


def test_valid_configuration(tmp_path):
    config = load(tmp_path, VALID)
    assert config.mqtt.host == "mqtt.example.com"
    assert config.mqtt.port == 8883
    assert config.mqtt.tls is True
    assert config.mqtt.password == "mqtt-secret"
    assert config.camera_username == "admin"
    assert config.camera_password == "cam-secret"
    assert [(c.name, c.display_name, c.host, c.detections) for c in config.cameras] == [
        ("doorbell", "Front door", "192.0.2.1", ("motion", "person", "visitor")),
        # Without a display name, the camera's name is used.
        ("outside_left", "outside_left", "192.0.2.2", ("motion",)),
    ]


def test_without_tls_the_default_port_is_plain_mqtt(tmp_path):
    config = load(
        tmp_path, VALID.replace("  username: reolink2mqtt", "  username: x\n  tls: false")
    )
    assert config.mqtt.port == 1883


def test_repeated_detections_are_kept_once(tmp_path):
    config = load(tmp_path, VALID.replace("[motion, person, visitor]", "[motion, motion]"))
    assert config.cameras[0].detections == ("motion",)


@pytest.mark.parametrize(
    ("change", "error"),
    [
        (("  username: reolink2mqtt", "  username: x\n  usrname: y"), "unknown keys ['usrname']"),
        (("  host: mqtt.example.com\n", ""), "mqtt is missing ['host']"),
        (("[motion, person, visitor]", "[motion, smoke]"), "unknown ['smoke']"),
        (("[motion, person, visitor]", "[]"), "at least one detection"),
        (("name: doorbell", "name: Doorbell"), "lowercase"),
        (("name: doorbell", "name: bridge"), "cannot be bridge"),
        (("name: doorbell", "name: front/door"), "lowercase"),
        # Entity ids cannot contain '-'.
        (("name: doorbell", "name: front-door"), "lowercase"),
        (("display_name: Front door", "display_name: '  '"), "display_name cannot be empty"),
        (("display_name: Front door", "display_name: 3"), "display_name must be a str"),
        (("name: outside_left", "name: doorbell"), "repeated: ['doorbell']"),
        (("  username: reolink2mqtt", "  username: x\n  port: true"), "mqtt.port must be a int"),
        (("host: 192.0.2.1", "host: 1"), "cameras[0].host must be a str"),
    ],
)
def test_invalid_configuration(tmp_path, change, error):
    with pytest.raises(ConfigError, match=error.replace("[", r"\[").replace("]", r"\]")):
        load(tmp_path, VALID.replace(*change))


@pytest.mark.parametrize("variable", list(ENVIRON))
def test_passwords_come_from_the_environment(tmp_path, variable):
    environ = {k: v for k, v in ENVIRON.items() if k != variable}
    with pytest.raises(ConfigError, match=variable):
        load(tmp_path, VALID, environ)


def test_unreadable_file(tmp_path):
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "missing.yml", ENVIRON)
