"""HA MQTT outlet discovery and command boundaries using synthetic registry rows."""

import json
import unittest

from test_core import demo

from capbridge.adapters.edgepack import manifest
from capbridge.adapters.ha import inventory, service
from capbridge.catalog import metadata, review
from capbridge.core import Bridge
from capbridge.extensions import reconcile
from capbridge.guided import discover
from capbridge.model import validate
from capbridge.monitor import diagnostics
from capbridge.onboard import extend


def row(name, kind="power", **extra):
    return {
        "entity_id": name,
        "device_id": "plug",
        "platform": "mqtt",
        "original_device_class": kind,
        **extra,
    }


def outlet():
    return [row("binary_sensor.relay"), row("sensor.watts"), row("sensor.energy", "energy")]


class OutletMirror(unittest.TestCase):
    def setUp(self):
        self.cfg = demo()
        self.cfg.update(devices={}, mode="active")

    def test_registry_feedback_does_not_change_meter_or_other_domains(self):
        states = outlet()
        group = inventory(states)["plug"]
        self.assertEqual(
            group,
            {
                "switch": ["binary_sensor.relay"],
                "power": ["sensor.watts"],
                "energy": ["sensor.energy"],
            },
        )
        for attrs in (
            {"platform": "other"},
            {"disabled_by": "user"},
            {"device_class": "battery"},
            {"unique_id": "capbridge_feedback"},
        ):
            self.assertFalse(inventory([row("binary_sensor.ignore", **attrs)]))
        self.assertEqual(inventory(states + [row("binary_sensor.relay")])["plug"], group)
        selected = discover(self.cfg, json.dumps({"ha": states}))
        (device,) = selected.values()
        self.assertTrue(device["protected"])
        self.assertEqual(device["entities"], {k: v[0] for k, v in group.items()})

    def test_switch_precedence_and_ambiguity(self):
        relay = row("switch.outlet", "outlet")
        for group in [outlet() + [relay], [relay] + outlet()]:
            self.assertEqual(inventory(group)["plug"]["switch"], ["switch.outlet"])
        for extras in ([row("binary_sensor.second")], [relay, row("switch.second", "outlet")]):
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                extend(self.cfg, outlet() + extras, [], ["plug"])

    def test_status_only_stays_read_only_without_protected_flag(self):
        (alias,) = extend(self.cfg, outlet(), [], ["plug"])
        device = self.cfg["devices"][alias]
        b = Bridge(self.cfg, clock=lambda: 1000)
        self.addCleanup(b.close)
        b.ha_online = True
        b.ingest("ha", alias, "switch", "on", 999, "first")
        info = diagnostics(b)
        self.assertFalse(info["items"][0]["can_request"])
        self.assertFalse(info["items"][0]["traits"]["switch"]["writable"])
        with self.assertRaisesRegex(ValueError, "unsupported selection"):
            review(
                self.cfg,
                {"revision": info["revision"], "changes": [{"index": 0, "action": "control"}]},
            )
        with self.assertRaisesRegex(ValueError, "command not allowed"):
            b.command("st", alias, "switch", "off", "deny")
        with self.assertRaisesRegex(ValueError, "unsupported service"):
            service(device, "switch", "off")
        device["write"] = ["switch"]
        with self.assertRaisesRegex(ValueError, "unsupported target domain"):
            validate(self.cfg)

    def test_managed_binding_change_requires_review(self):
        self.cfg["extensions"] = {
            "discovery": {"labels": ["share"], "traits": ["switch", "power", "energy"]}
        }
        reg = {
            "devices": [{"id": "plug", "labels": ["share"]}],
            "entities": outlet(),
            "areas": [],
        }
        reconcile(self.cfg, reg)
        (alias,) = self.cfg["devices"]
        (view,) = manifest(self.cfg)
        self.assertEqual(view["outlet"], "status")
        reg["entities"].append(row("switch.outlet", "outlet"))
        self.assertEqual(reconcile(self.cfg, reg)[alias], "review-binding")
        self.assertEqual(
            self.cfg["devices"][alias]["entities"]["switch"], "binary_sensor.relay"
        )

    def test_metadata_keeps_read_only_hint(self):
        self.cfg.update(location="room", extensions={"metadata": {"names": True}})
        (alias,) = extend(self.cfg, outlet(), [], ["plug"])
        device = {
            "deviceId": "mirror",
            "locationId": "room",
            "type": "LAN",
            "label": "old",
            "lan": {"driverId": "test", "networkId": "capbridge-demo-mirror-" + alias},
        }
        updates = metadata(self.cfg, "test", [device], [])
        self.assertEqual(updates[0][1]["label"], manifest(self.cfg)[0]["name"])
        self.assertTrue(updates[0][1]["label"].endswith("[status]"))

    def test_protected_and_expired_controls(self):
        (alias,) = extend(self.cfg, outlet() + [row("switch.unit", "outlet")], [], ["plug"])
        d = self.cfg["devices"][alias]
        self.assertFalse(d.get("write"))
        d.update(write=["switch"], protected=True)
        with self.assertRaisesRegex(ValueError, "protected"):
            validate(self.cfg)
        d["protected"] = False
        b = Bridge(self.cfg, clock=lambda: 1000)
        self.addCleanup(b.close)
        b.ingest("ha", alias, "switch", "on", 999, "test")
        b.command("st", alias, "switch", "off", "off")
        b.unavailable.add((alias, "switch"))
        self.assertFalse(b.take("ha"))
        with self.assertRaisesRegex(ValueError, "current source"):
            b.command("st", alias, "switch", "off", "retry")
