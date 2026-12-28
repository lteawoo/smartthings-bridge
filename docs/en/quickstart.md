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

## Read-only management API

Run one of these commands in a separate terminal.

```sh
capbridge dashboard --demo
capbridge dashboard --report report/bridge.json
```

Open [the local status endpoint](http://127.0.0.1:8765/api/v1/status). Use
`--port` to change the port. Both commands listen only on IPv4 loopback.
To serve an interface at `/`, add `--ui-dir PATH` pointing to a trusted
single-file build containing `index.html`. No other files are served.
The API has no login. Use a trusted machine and never forward the port.
The UI can see configured display names, so keep them free of secrets.

The demo uses synthetic data, including a valid zero reading. The report
mode reads the current receiver's `bridge.json` from `CAPBRIDGE_REPORT_DIR`
or its local `health.json`. It needs no credentials or access to the hub.
Allow the process read access to the report only. The hub's `/edge` listener
does not provide this API.

Schema 1 identifies the product as `bridge`. Each device has an opaque ID
derived from the installation and alias. Display name changes preserve the ID.
Live fields expose their status, unit and observation time in Unix seconds.
Measurements are omitted (`value` is null). A disabled integration differs from
an offline one. Device freshness follows the configured per-field expiry.
After 30 seconds without a heartbeat, enabled sources and fields become stale.
Missing reports return waiting, while malformed or incompatible reports
return error. Both return HTTP 200 with `stale` true and no devices.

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

## Management UI preview

Use Node 24 and pnpm 11. In `frontend`, run `pnpm install --frozen-lockfile --ignore-scripts` and `pnpm build`. Open `frontend/dist/index.html` directly to compare Flow, List and Cards with fictional readings. Use the following command from the repository root to run the same UI against the local demo API. Keep the server on loopback.

```sh
capbridge dashboard --demo --ui-dir frontend/dist
```
