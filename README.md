# SmartThings Bridge

[한국어](README.ko.md) · [Quickstart](docs/en/quickstart.md) · [Preview checks](docs/en/preview.md) · [Architecture](docs/architecture/README.md) · [Security](SECURITY.md)

SmartThings Bridge connects selected devices in SmartThings and Home Assistant.
Choose which platform owns each device and which readings to share. For example,
you can monitor a SmartThings plug in Home Assistant and show a Home Assistant
temperature sensor in SmartThings.

Start with the [dashboard demo](docs/en/quickstart.md#open-the-dashboard).
It runs locally without a hub or account. For an existing installation,
use the dashboard to check connection health and see when each device last reported.
The dashboard is read-only by default. To add devices to a local configuration,
try [guided setup](docs/en/quickstart.md#guided-setup). The receiver runs independently.

This independent preview is not affiliated with Samsung, SmartThings or Home Assistant.

| Origin | State path | Prerequisites |
|---|---|---|
| SmartThings | Rules → Edge input → HTTPS receiver → MQTT Discovery → HA | Compatible hub, CLI, selected devices, supported Rules, dedicated broker for shadow testing |
| HA | WebSocket → receiver → Edge mirror on hub | HA token, working hub enrollment, generated device profiles |

The 15 traits cover switch, power, energy, temperature, humidity, battery, level, kelvin,
hue, saturation, shade, position, button, contact and motion. The [model](capbridge/model.py)
defines units and bounds. Capability matching cannot guarantee a manufacturer's event
delivery, local execution or control support. Some rules require cloud access.

![Dashboard with synthetic devices](docs/en/dashboard.png)

## Try it offline

Use Python 3.11+ in an empty virtual environment in this checkout.
The distribution is named `smartthings-bridge`. The Python module and executable
are both named `capbridge`. Use Linux for the receiver and Docker deployment.

```sh
python -m pip install ".[test]"
capbridge -c examples/demo.json check
python -m unittest discover -s tests -q
capbridge init local --instance demo --listen 127.0.0.1 --hub 127.0.0.1
capbridge -c examples/demo.json package local/root.crt local/demo-edge
```

This creates a shadow configuration, local TLS material and an offline example.
If you have the SmartThings CLI, run this local build check.

```sh
smartthings edge:drivers:package local/demo-edge --build-only local/demo.zip
```

The example uses fictional devices and a placeholder capability. A successful build
does not register a capability or install a driver.

## Prepare an installation

1. Generate a fresh directory with init using the receiver's private IPv4 address and
   the hub's address. Enrollment lasts 15 minutes. Restrict inbound traffic to that hub.
   Keep the original data directory private. See [security](SECURITY.md).
2. With an authenticated SmartThings CLI, use `capbridge scan-st` or use
   `capbridge scan-ha registry.json` with a private HA entity export (data.entities).
   Select only originals. Avoid mirroring already imported devices.
3. Use `capbridge -c local/config.json add local/proposed.json DEVICE_ID --ha-registry registry.json`
   or replace the last two arguments with `--smartthings` after setting location.
   Review the proposed JSON before adopting it. See [examples/demo.json](examples/demo.json).
4. For HA sources configure ha.url (wss WebSocket endpoint outside loopback) and
   ha.token_file. For SmartThings sources configure mqtt.host and mqtt.port. In shadow
   use a disposable loopback broker on a dedicated port with isolated set to true.
   For typed inputs beyond switch, use `capbridge input-definition` as a template,
   register it in your own SmartThings namespace and set input_cap to the resulting ID.
5. Run `capbridge -c local/config.json doctor` for offline checks. Fix reported issues.
   Generate a fresh Edge package using this config and its own root.crt. Install on
   a test hub through your private channel. Use `capbridge -c local/config.json serve`
   and start nearby discovery during enrollment. Use
   `capbridge -c local/config.json rules DRIVER_ID local/journal.json` for a plan.
   Review before using --apply. Keep the journal. Read rules change the hub configuration.
6. Inspect `capbridge -c local/config.json status` while serving. Leave commands off
   until a separate acceptance test. An active installation needs explicit per-device
   write permissions for control. Never grant them to a protected device.

## Optional policies

Merge selected keys into the local configuration. No household defaults are bundled.

```json
{"extensions":{"discovery":{"labels":["share"],"traits":["temperature"]},
"metadata":{"names":false,"areas":false},"counter":"observe"}}
```

- `capbridge -c local/config.json catalog combined.json local/review.json` reads a
  merged HA registry with top-level devices, entities and areas arrays. Areas use id
  and name. Selectors combine required labels and traits with optional areas,
  platforms and identifier_prefixes (matches the value in HA identifier pairs).
  Traits are minimum requirements. Review all discovered features. New entries are
  protected. Ambiguous channels and removals need review. Rerun to reconcile changes.
  This is a proposal, with no background registration or silent deletion.
- Names and areas are independent opt-ins. Use --driver DRIVER_ID to preview metadata.
  Remote metadata updates require active mode and --apply-metadata.
- Observe records counter drops and keeps the sample. Per-device counter overrides
  the global setting. Hold rejects decreases and can hide legitimate meter resets.

## Docker and recovery

Compose uses Linux host networking. Review bindings and firewall first. Set data to
/data in the container configuration. Pre-create writable local and report directories
for the container UID/GID, and adjust credential paths to mounted locations.
Run `docker compose config -q` and `docker compose build` before starting.
The image includes the dashboard. Compose starts the receiver only.
To preview the dashboard on a Linux Docker host, run
`docker compose run --rm --no-deps bridge dashboard --demo`.
Open [the dashboard](http://127.0.0.1:8765/) on that host.
To view receiver status with a separate local process, follow the
[report guide](docs/en/quickstart.md#check-a-running-bridge).
The image omits the SmartThings CLI and external poll helpers.
Use the host CLI for provisioning. Container health checks confirm only
that the receiver recently wrote a report.

Use `capbridge -c local/config.json backup backup` and
`capbridge -c backup/config.json restore restored` with fresh destinations.
Keep external credentials and hub journals separately. Review restored settings before
starting. Never run two publishers for the same devices.
See [release checks](RELEASE.md).

## Migration rehearsal

These commands take the same `-c` configuration as serve. They cannot take over another
publisher. Do not switch brokers, rename HA entities or import old statistics during rehearsal.

- `probe` performs a noninteractive health/status read using the configured CLI argument.
  Coverage and sample age are separate. Run under the intended service user. A successful
  check does not prove token renewal or boot recovery.
- `bindings FILE` checks a JSON array with alias, trait (power or energy), topic, entity,
  unique_id, statistic, device_class and unit for each selected meter. Export these fields
  from actual retained discovery, HA registry and recorder records. Include command_topic
  when present. Check source ownership separately. This checks consistency only and never
  creates a production route. Suffixes are not used to guess units.
- `compare FILE` takes rows with alias, trait, source and candidate. Each reading has
  value, at (Unix seconds), optional unit. A missing side is null. Results distinguish
  missing and unaligned samples from differences. The alignment window is ten seconds.
  HA state-change timestamps may differ substantially from sample times.
- `observe_events: true` in shadow mode records accepted switch, power and energy events
  in the private installation DB for seven days. Omit MQTT for a receive-only trial.
  Backups also contain those events. Use `observation` for coverage and `compare-events FILE`
  for nearest-neighbor matching with source-only rows. Within 60 seconds the nearest event
  is considered, beyond 10 seconds it is unaligned. This is a diagnostic, not a delivery
  guarantee. The same event may be nearest to multiple readings. Use a fresh installation
  per trial. Stop the service and remove trial resources at the agreed deadline.
- `status` includes counts for waiting, stale, offline and current values, plus the age
  of the last source check. A recent heartbeat does not imply fresh data.

### Optional host snapshot timer

The sample deploy/capbridge-source units are disabled by default. Install the CLI and
capbridge on the Linux host and create a dedicated capbridge account. Provision credentials
directly for that account using the CLI and its private HOME. Do not copy a personal login.
Create /var/lib/capbridge-source/export with mode 0700 for that account. Use a separate
/etc/capbridge/source.json with matching instance, source bindings and units.
Verify probe and snapshot in that context before enabling the timer. Mount only the export
directory read-only in the container with matching UID and configure snapshot to point
to latest.json. Replaced files are owner-only. Replay rejects documents older than five
minutes and preserves original measurement times. Test renewal, logout and reboot before
retiring any other source. The timer cannot provision or renew credentials by itself.

### Optional automatic HA mirrors

Set ha.auto_discover to true only after granting read access to HA registries and
reviewing extensions.discovery.labels and traits. Both are required. A matching
profile must already be present in the installed Edge package and running configuration.
Every 120 seconds the WebSocket adapter can add new matching devices in memory.
It only accepts exact feature sets, protects new entries, and pauses managed bindings
that no longer qualify. It never deletes a remote device. Registry access errors may
interrupt this adapter. Review status.discovery for conflicts and new layouts.
Verify mirroring in an isolated installation before enabling it in production.

## License

This project is distributed under the [Apache License 2.0](LICENSE).
The dashboard includes components adapted from [shadcn/ui](frontend/SHADCN-LICENSE.md).
The SmartThings CLI, hub runtime and Home Assistant are separate prerequisites
for their respective integration paths. See the [dependency boundaries](docs/architecture/README.md).
