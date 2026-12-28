# Preview readiness and recovery

[한국어](../ko/preview.md) · [Quickstart](quickstart.md) · [Security](../../SECURITY.md)

## What the tests cover

| Path | Tested with synthetic inputs | Verify on the target installation |
|---|---|---|
| SmartThings → Edge | Generated profiles, rule plans, accepted, duplicate and late events | Hub enrollment, capabilities, rule execution, firmware and reporting intervals |
| Receiver → MQTT | Discovery IDs, zero readings, availability, broker reconnect and HA birth messages using a recording client | Broker permissions, actual HA entity creation, units and recorder statistics |
| Home Assistant → Edge | Loopback WebSocket and simulated devices | Registry permissions, mirror profiles and updates on the hub |
| Commands | Shadow restrictions, opt-in checks and timeout handling | Leave writes disabled until tested with an isolated, disposable device |

## Compare without replacing a publisher

1. Start with the [offline example](../../README.md#try-it-offline). For a separate hardware trial, provision a fresh instance and data directory. Use shadow mode, omit MQTT and enable `observe_events` only if you need a private seven-day record of switch, power and energy events. Pairing and adding rules still change the test hub.
2. Run `capbridge -c local/config.json observation` against that receiver. Compare `last` (event timestamp) with `last_received` (receiver timestamp), both in Unix seconds. The mean and longest gaps in seconds cover consecutive arrivals of the same field. They are null with just one reading and exclude silence before the first or after the last event.
3. Compare independent source readings with `compare-events` using the [migration guide](../../README.md#migration-rehearsal). Count missing and unaligned readings separately. A quiet device, unchanged value, delayed rule or missing sample can all produce a gap. A gap alone cannot establish the cause.
4. Rehearse MQTT on a separate loopback broker and disposable HA instance. Confirm that zero is visible, stale fields become unavailable and a fresh measurement restores them. After a reconnect or HA online message, Discovery and state are announced immediately. A single follow-up on a maintenance tick gives late subscribers a second chance to receive current readings. It never replays buttons or commands.
5. Check identity, units, history and rollback before changing ownership. Keep one publisher per device. Reconnecting no longer removes old Discovery entries. Review `cleanup` with a matching backup before any explicit removal. A stale entry may remain until then.

## Recovery drill

Use a private directory and fresh destination names.

```sh
capbridge -c local/config.json backup backup
capbridge -c backup/config.json restore restored
capbridge -c restored/config.json check
```

The restored configuration starts in shadow mode with enrollment closed, writes disabled and external adapters removed. Verify identities and credentials separately. Restore the intended integrations and run `doctor` before starting. Keep the old receiver stopped during a cutover. To roll back, stop the candidate first and restart the original with its previous configuration. A local restore does not recreate removed HA entries or hub rules.
