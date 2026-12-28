# Data flow and trust boundaries

| Input | Receiver | Output |
|---|---|---|
| SmartThings Rules call a generated Edge input | The driver sends a sample over HTTPS. The receiver checks the hub, installation key, sample and sequence. | MQTT Discovery exposes the configured traits to Home Assistant. |
| Home Assistant WebSocket supplies state | The receiver converts units and selects fresh traits. | The hub initiates sync over HTTPS and updates its Edge mirrors. |

The [model](../../capbridge/model.py) defines units, bounds and commands. The
[core](../../capbridge/core.py) stores measurements, receipts and requests in
SQLite. A source timestamp and the time a source was checked mean different things.
Measure age separately from process health. Treat missing samples separately from zero.

The driver initiates every hub connection. During enrollment the receiver
issues a shared credential to the first qualifying peer. Restrict network
access before provisioning. The SQLite database and its backups contain
installation credentials. Read [security guidance](../../SECURITY.md).

Shadow mode blocks device commands. The MQTT adapter can still publish to an
explicitly isolated loopback broker. In active mode the core checks the origin,
trait permissions, protected flag and state before accepting commands.
Keep existing safety controls and never route a mirror back as an original.

## Dependency boundaries

The Python distribution includes the receiver and the Lua driver template.
Python dependencies are declared in [pyproject.toml](../../pyproject.toml).
The test extra provides Lupa for local Lua tests. The SmartThings Edge
runtime supplies the `st` and `cosock` modules on the hub. Install the SmartThings
CLI separately for provisioning. Neither its credentials nor a generated
driver belong in the repository or container image. Home Assistant, an MQTT
broker and the hub each have their own lifecycle and access policy.
