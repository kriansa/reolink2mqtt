# reolink2mqtt

Publishes what Reolink cameras detect to MQTT: motion, the objects their own AI recognises
(person, vehicle, pet, face, package), and doorbell button presses. Home Assistant picks the
cameras up by itself through MQTT discovery.

It talks to the cameras over port 9000, the protocol the Reolink app uses, which pushes each event
the moment it happens. Nothing else has to be switched on in the cameras, and the bridge never
changes anything on them.

## Why it exists

Frigate reads the cameras' video but not the events the cameras detect themselves, and Home
Assistant's Reolink integration expects the camera's web interface to be on: when it finds it off,
it switches it back on. This bridge uses the same library as that integration, reolink_aio, but
only for the connection, and is built so that it can never switch a camera's ports on or off. See
the top of [camera.py](src/reolink2mqtt/camera.py) for how.

## Topics

```
reolink2mqtt/bridge/status               online | offline   retained; the bridge's Last Will
reolink2mqtt/{camera}/status             online | offline   retained
reolink2mqtt/{camera}/state/{detection}  on | off           retained
reolink2mqtt/{camera}/event/visitor      ring               never retained
homeassistant/device/reolink2mqtt/{camera}/config           retained discovery message
```

`{detection}` is one of `motion`, `person`, `vehicle`, `pet`, `face` and `package`. Each one is on
and off by itself: the cameras keep reporting a person or a vehicle after motion has stopped, and
report objects without motion.

The account needs read and write on `reolink2mqtt/#`, write on `homeassistant/+/reolink2mqtt/#`
and read on `homeassistant/status`. With Mosquitto:

```
user reolink2mqtt
topic readwrite reolink2mqtt/#
topic write homeassistant/+/reolink2mqtt/#
topic read homeassistant/status
```

## In Home Assistant

Each camera becomes a device, named by its `display_name`, with a binary sensor per detection and,
if `visitor` is listed, an event entity of class `doorbell` that reports Home Assistant's standard
`ring` event type. Entity ids come from the camera's `name`, the same as its topics:
`binary_sensor.doorbell_motion`, `event.doorbell_visitor`.

To act on the doorbell, use Home Assistant's **Doorbell rang** trigger:

```yaml
triggers:
  - trigger: doorbell.rang
    target:
      entity_id: event.doorbell_visitor
```

Prefer it to a plain state trigger on the event entity: that one also fires when the entity comes
back from being unavailable, such as after the bridge restarts, which would announce a ring that
never happened.

Entities are unavailable while either the bridge or their camera is.

## Configuration

A YAML file, `/config/config.yml` by default (or `--config`, or `$REOLINK2MQTT_CONFIG`), plus two
environment variables for the passwords: `REOLINK2MQTT_MQTT_PASSWORD` and
`REOLINK2MQTT_CAMERA_PASSWORD`. See [config.example.yml](config.example.yml). `LOG_LEVEL` sets
the log level (default `INFO`).

## Running

```bash
podman run -d --name reolink2mqtt \
  -v ./config.yml:/config/config.yml:ro \
  -e REOLINK2MQTT_MQTT_PASSWORD -e REOLINK2MQTT_CAMERA_PASSWORD \
  ghcr.io/kriansa/reolink2mqtt:<version>
```

It needs to reach each camera on TCP 9000, and the broker. Stopping it with SIGTERM publishes
`offline` and logs out of the cameras, then exits 0.

## How it behaves

- **A camera that cannot be reached at start-up is retried every 30 s.** Once connected, a camera
  that drops is reconnected by reolink_aio's keep-alive. Its `status` follows whether the
  connection is up, checked every 10 s.
- **A ring is published when the doorbell goes from not pressed to pressed.** The first report
  after the bridge starts never counts as one, so restarting the bridge cannot ring.
- **While the broker is unreachable, nothing is lost but late rings.** On reconnect the bridge
  publishes the current value of every topic, then any ring from the last 30 s. An older ring is
  dropped rather than announced late.
- **Changing a `display_name` renames the device in Home Assistant, but not its entity ids**,
  which Home Assistant fixes when an entity is first created. Changing a camera's `name` is a new
  device altogether: new topics, new entities, and the old device left behind (see below).
- **Only single-lens cameras are supported.** Everything is read from channel 0, so an NVR or a
  dual-lens camera would only have its first channel published.
- **Removing a camera from the configuration leaves its device in Home Assistant**, because its
  discovery message stays retained on the broker. Clear it by publishing an empty retained message
  to `homeassistant/device/reolink2mqtt/{camera}/config`.

## Development

```bash
make test     # uv run pytest
make lint     # ruff
make image    # build the container image locally
```

`reolink-aio` is pinned to one exact version, because the bridge relies on a few of its private
attributes. [tests/test_camera.py](tests/test_camera.py) fails if an upgrade moves them; never
bump it without running the tests.

## Releasing

Set `version` in `pyproject.toml`, commit, then tag the commit `vX.Y.Z` with the same version and
push the tag. GitHub Actions runs the lint and the tests, builds the image and publishes it as
`ghcr.io/kriansa/reolink2mqtt:vX.Y.Z`.

- **While the GitHub repository is private, so is the image**, and pulling it needs a token with
  `read:packages`. The build also skips GitHub's provenance attestation, which GitHub only offers
  private repositories on its Enterprise plan; it comes back by itself if the repository is made
  public.
- **The repository lives on Forgejo and is mirrored to GitHub**, and the mirror's token is not
  allowed to change GitHub workflows. A commit that touches `.github/workflows/` therefore has to
  reach GitHub through `git push mirror` as well, or the mirror stops syncing; its error shows in
  the repository's mirror settings on Forgejo.

## License

Apache 2.0.
