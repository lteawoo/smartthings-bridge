# Check a simulated installation

From a clean checkout on Linux with Python 3.11 or newer, create a virtual environment.
The package installation downloads dependencies. The subsequent checks need no
SmartThings login, hub, production broker or Home Assistant instance.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install ".[test]"
capbridge -c examples/demo.json check
python -m unittest discover -s tests -q
```

Expect `devices 5 discovery 3`. The meter contributes three MQTT entities.
The four remaining devices supply Home Assistant traits for Edge mirrors.

## Open the dashboard

The dashboard shows when each device last reported and which connections need attention.
The demo includes a plug drawing 0 W, a delayed humidity reading and a light that has yet to report its brightness. Open **Diagnostics** to inspect connections and supported fields.

If you installed a wheel with the dashboard bundled, run `capbridge dashboard --demo`.
For a fresh source checkout, build the dashboard first with Node 24 and pnpm 11.

```sh
cd frontend
pnpm install --frozen-lockfile --ignore-scripts
pnpm build
cd ..
capbridge dashboard --demo --ui-dir frontend/dist
```

Open [SmartThings Bridge](http://127.0.0.1:8765/) on the same computer. Stop the demo with Ctrl+C.
To include the dashboard in a wheel, run `python -m pip wheel --no-deps -w dist .` after the UI build.
Without the built UI, a clean installation still supports the CLI and the [status API](http://127.0.0.1:8765/api/v1/status).

## Check a running bridge

Replace `--demo` with `--report report/bridge.json`. Use the path to the receiver's
`bridge.json` under `CAPBRIDGE_REPORT_DIR`, or its private `health.json`.
Grant read access only to that file. No hub credentials are needed. The dashboard has its own server
and never handles hub traffic on `/edge`. The local server has no login and displays device names.
Use a trusted computer and do not forward the port. Set `--port` to choose a different local port.
Only use `--ui-dir` with a trusted build. It replaces the bundled page with the selected `index.html`.

The [read-only API](http://127.0.0.1:8765/api/v1/status) reports the operating mode, source platform,
counter drops, failed checks and rejected requests. A field's `writable` flag describes bridge permissions.
The dashboard cannot send commands. Live fields provide the unit, report time in Unix seconds and status.
Their `value` is null. A missing value does not mean zero.

Each field can expire independently. After 30 seconds without a receiver update, the dashboard marks
all enabled connections and fields as stale. An unconfigured connection stays disabled. If the file
is missing or invalid, the API returns HTTP 200 with an empty device list and `stale: true`.
The connection status indicates whether the dashboard is waiting for a report or failed to read it.

## Guided setup

Stop the demo and run these commands from the repository root using the trusted frontend build from above. The first command creates `setup-lab`.
Omit `--ui-dir frontend/dist` if your package includes the dashboard.

```sh
capbridge init setup-lab --instance demo --listen 127.0.0.1 --hub 127.0.0.1
capbridge sample-inventory setup-lab/inventory.json
capbridge dashboard --setup-config setup-lab/config.json --inventory setup-lab/inventory.json --ui-dir frontend/dist
```

Open **Device setup** on [the dashboard](http://127.0.0.1:8765/). Select `Study sensor` and deselect temperature to share humidity only.
Review the selection and save within ten minutes. Check the new entry under `devices`
in `setup-lab/config.json`. Restore to return to the original file. Only the latest save
can be undone, and only while the saved file is unchanged. Unchecking an existing mapping schedules it for review.
New devices have no control permissions.

The checks cover local settings and TLS files. Missing platform settings are expected
in this example. Connection status comes from the receiver report, which is absent here.
For a real setup, use a private copy of the configuration and a JSON inventory.
Supported inputs include a Home Assistant entity registry (`data.entities`), a SmartThings
device list (array or `items`) or both arrays under `ha` and `st` as in the sample.
If a device has several entities for one field, keep only the intended one in the copy.
Without `--inventory` you can inspect configured devices and undo the latest save.

Saving changes only the local file. Follow the [installation guide](../../README.md#prepare-an-installation)
to check the configuration with `doctor`, update Edge profiles and rules as needed,
and restart the receiver. Keep the [configuration and backup private](../../SECURITY.md#optional-local-setup).

### Share a metered outlet

The bridge groups HA entities by device. An MQTT `binary_sensor` with device class
`power` supplies on/off feedback only. A `sensor` with class `power` supplies watts,
and a separate `energy` sensor supplies the total. Only available traits are shared.
If a device has exactly one switch and one feedback sensor, the switch takes
precedence. Multiple switches or feedback channels require manual review.
A managed device pauses if the selected binding changes.

Feedback-only mirrors have `[status]` in their generated name. SmartThings may
show a toggle for the standard switch capability. The driver ignores those
commands and the receiver rejects write permissions on binary sensors. A metered
outlet appears offline when relay feedback expires, even while readings arrive.
A real HA `switch` requires active mode and explicit write permission for control.
Keep protected devices read-only. Regenerate the private driver package for the
new behavior and check it on an isolated hub before changing a live installation.

## Generate an example Edge package

Use a fresh checkout where `local` does not exist. Both addresses refer to this host.

```sh
capbridge init local --instance demo --listen 127.0.0.1 --hub 127.0.0.1
capbridge -c examples/demo.json package local/root.crt local/demo-edge
```

Inspect `local/demo-edge/config.yml`, the profiles and `src/init.lua`. The package
uses a placeholder capability. Keep the entire `local` directory private.
These commands do not enroll a hub, apply rules or start a network service.

To evaluate a real installation, read the [security notes](../../SECURITY.md)
and [installation guide](../../README.md#prepare-an-installation). Generate fresh
credentials and keep the local demo separate.

## Connections and unlinking

The dashboard is read-only by default. Use a private directory and start with `--setup-config`. In **Device setup → New MQTT connection**, enter a name, host, port and optional account. Remote brokers require a PEM CA certificate. Demo mode never accepts credentials.

**Add connection** immediately creates the server-side profile and credential files without contacting a broker. Select a profile and devices, review the projected entity count, then save. Restart the service to load the file. Before editing, the setup screen refreshes the inventory file every 15 seconds. **Recheck** reloads it immediately. **Recent status changes** shows up to 60 observations from the current tab, cleared on reload.

Uncheck a registered device to review unlinking. This does not switch power. Stop the old collector before cleanup and review removals before another save replaces the backup. Change brokers separately from unlinking. Restore only rolls back the last configuration file. Profiles, external rules and deleted HA entries have separate lifecycles.

Sign in to the SmartThings CLI and set `location` in the configuration. Shadow mode requires an isolated loopback broker on a port other than 1883.

```sh
capbridge -c local/config.json watch local/st.json --interval 300
```

Start the dashboard in another terminal with `--inventory local/st.json`. Omit the interval for a single refresh. Use a dedicated output file. Missing devices are flagged without unlinking them.

After pairing the Edge input, add `--driver DRIVER_ID --journal local/rules.json` to watch to compare rules. After review, add `--apply` to create missing input rules. Changed rules require review. Preview `rules DRIVER_ID local/rules.json` with the same journal before using `--apply --prune` for obsolete managed rules.

`capbridge -c local/config.json cleanup` counts HA Discovery entries present only in the previous configuration. Add `--apply` to clear those retained entries.

## Before starting or restoring a receiver

Run `capbridge -c local/config.json doctor` as the service user. For a restored copy,
point `-c` at its configuration. These checks use local files only. They cannot confirm
a login, live connectivity or device delivery. An empty selection is expected after init.

| Issue | Next step |
|---|---|
| `missing-installation`, `invalid-tls-material` | Check the data directory, clock and listen address. Restore the matching root, server certificate and key together. |
| `invalid-ha-endpoint`, `invalid-ha-token-file` | Use a WebSocket URL with wss outside loopback. Check that the service can read a nonempty token file. |
| `invalid-mqtt-endpoint`, `unsafe-shadow-mqtt` | Check the host and port. Shadow mode requires an isolated loopback broker on a dedicated port other than 1883. |
| `invalid-mqtt-credentials`, `invalid-mqtt-ca` | Pair the username with a readable, nonempty password file. For a remote broker supply a valid CA file. |

After starting a single receiver, run `capbridge -c local/config.json status`.
For `missing-health-report`, check the data directory and wait for the first report.
For `invalid-health-report`, check read permissions and wait for the receiver to
replace the file. Both return a stale status and a nonzero exit code.
