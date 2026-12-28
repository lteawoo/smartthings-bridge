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
