import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from capbridge.adapters.edgepack import generate, inputs
from capbridge.adapters.ha import ha_value, inventory, service
from capbridge.adapters.setup import restore, scan
from capbridge.core import Bridge
from capbridge.model import value_of
from capbridge.service import Endpoint


def demo():
    return json.loads(
        (Path(__file__).resolve().parents[1] / "examples" / "demo.json").read_text()
    )


class Core(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.cfg = demo()
        self.cfg["mode"] = "active"
        self.cfg["devices"]["lamp"]["write"] = ["level", "switch", "kelvin"]
        self.b = Bridge(self.cfg, clock=lambda: self.now)
        self.addCleanup(self.b.close)
        self.b.ingest("ha", "lamp", "switch", "on", 990, "a")

    def test_units(self):
        self.assertEqual(value_of("temperature", 32, "F"), 0)
        self.assertEqual(value_of("energy", 123, "Wh"), 0.123)
        self.assertEqual(value_of("power", 0.025, "kW"), 25)
        self.assertEqual(value_of("temperature", -5.5, "C"), -5.5)

    def test_color(self):
        lamp = self.cfg["devices"]["lamp"]
        for k in ("hue", "saturation"):
            lamp["traits"].append(k)
            lamp["write"].append(k)
            lamp["entities"][k] = "light.study"
            self.b.ingest("ha", "lamp", k, 0, 990, k)
        self.assertEqual(
            ha_value("hue", {"state": "on", "attributes": {"hs_color": [180, 90]}})[0],
            50,
        )
        self.assertEqual(service(lamp, "hs", [50, 90])["service_data"]["hs_color"], [180, 90])
        with self.assertRaises(ValueError):
            self.b.color("st", "lamp", [25, 101], "bad")
        self.assertEqual(self.b.take("ha"), [])
        self.assertEqual(self.b.color("st", "lamp", [50, 90], "cmd"), "pending")
        self.assertEqual(len(self.b.take("ha")), 2)
        self.assertEqual(self.b.color("st", "lamp", [50, 90], "cmd"), "duplicate")

    def test_invalid(self):
        for x in (float("nan"), float("inf"), -1, 101, "3", True):
            with self.assertRaises(ValueError):
                value_of("level", x)
        with self.assertRaises(ValueError):
            value_of("power", 35, "V")

    def test_dedupe(self):
        self.assertEqual(self.b.ingest("ha", "lamp", "switch", "off", 991, "a"), "duplicate")
        self.assertEqual(self.b.ingest("ha", "lamp", "switch", "off", 989, "b"), "older")
        self.assertEqual(self.b.get("lamp", "switch")["value"], "on")

    def test_zero(self):
        self.assertIsNone(self.b.get("meter", "power"))
        self.b.ingest("st", "meter", "power", 0, 1000, "a")
        self.now += 2700
        row = self.b.get("meter", "power")
        self.assertFalse(row["fresh"])
        self.assertEqual(row["value"], 0)
        self.assertIsNone(self.b.get("meter", "switch"))

    def test_counter(self):
        self.b.ingest("st", "meter", "energy", 23.4, 1000, "a")
        self.assertEqual(self.b.ingest("st", "meter", "energy", 0, 1001, "b"), "accepted")
        self.assertEqual(self.b.get("meter", "energy")["value"], 0)

    def test_reflections(self):
        with self.assertRaises(ValueError):
            self.b.ingest("ha", "meter", "power", 51, 1000, "m")
        self.cfg["devices"]["lamp"]["entities"]["switch"] = "light.capbridge_loop"
        with self.assertRaises(ValueError):
            Bridge(self.cfg)

    def test_persistence(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "b.db"
            a = Bridge(self.cfg, path, lambda: self.now)
            a.ingest("ha", "lamp", "switch", "on", 990, "boot")
            self.assertEqual(a.command("st", "lamp", "switch", "off", "r"), "pending")
            a.close()
            a = Bridge(self.cfg, path, lambda: self.now)
            self.assertFalse(a.get("lamp", "switch")["fresh"])
            self.assertEqual(a.take("ha"), [])
            self.assertEqual(a.report()["counts"], {"interrupted": 1})
            a.close()

    def test_no_optimistic_result(self):
        self.assertEqual(self.b.command("st", "lamp", "switch", "off", "cmd"), "pending")
        self.assertEqual(self.b.command("st", "lamp", "switch", "off", "cmd"), "duplicate")
        self.assertEqual(self.b.command("st", "lamp", "switch", "off", "cmd2"), "busy")
        self.assertEqual(len(self.b.take("ha")), 1)
        self.assertEqual(self.b.take("ha"), [])
        self.assertEqual(self.b.report()["counts"], {"sent": 1})
        self.assertEqual(self.b.get("lamp", "switch")["value"], "on")
        self.b.ingest("ha", "lamp", "switch", "off", 1001, "confirm")
        self.assertEqual(self.b.report()["counts"], {"observed": 1})

    def test_cancel(self):
        self.b.command("st", "lamp", "switch", "off", "c")
        self.now += 11
        self.assertEqual(self.b.take("ha"), [])
        self.assertEqual(self.b.report()["counts"], {"expired": 1})

    def test_protected(self):
        self.cfg["devices"]["lamp"]["protected"] = True
        with self.assertRaises(ValueError):
            Bridge(self.cfg)
        with self.assertRaises(ValueError):
            self.b.command("st", "lamp", "switch", "off", "b")

    def test_shadow(self):
        self.cfg["mode"] = "shadow"
        with self.assertRaises(ValueError):
            self.b.command("st", "lamp", "switch", "off", "cmd")

    def test_fresh_only(self):
        self.now += 370
        with self.assertRaises(ValueError):
            self.b.command("st", "lamp", "switch", "off", "stale")

    def test_events(self):
        for n in range(2):
            self.assertEqual(
                self.b.ingest("ha", "remote", "button", "held", 999, str(n)), "event"
            )
        self.assertEqual(self.b.ingest("ha", "remote", "button", "held", 999, "0"), "duplicate")
        self.assertIsNone(self.b.get("remote", "button"))
        self.assertEqual(self.b.ingest("ha", "remote", "button", "pushed", 900, "3"), "expired")

    def test_pairing(self):
        self.cfg["enroll_until"] = 1100
        e = Endpoint(self.b)
        enrollment = {"instance": "demo", "op": "enroll"}
        with self.assertRaises(PermissionError):
            e.packet("127.0.0.2", "Bearer enroll", enrollment)
        host = self.cfg["hub"]
        key = e.packet(host, "Bearer enroll", enrollment)["key"]
        with self.assertRaises(PermissionError):
            e.packet(host, "Bearer enroll", enrollment)
        with self.assertRaises(PermissionError):
            e.packet(host, "Bearer wrong", {"op": "sync"})
        msg = {
            "id": "meter",
            "key": "power",
            "op": "sample",
            "value": 17,
            "boot": 1,
            "at": 1000,
            "seq": 1,
        }
        self.assertEqual(e.packet(host, "Bearer " + key, msg)["result"], "accepted")
        self.assertEqual(e.packet(host, "Bearer " + key, msg)["result"], "duplicate")
        self.assertEqual(
            e.packet(host, "Bearer " + key, {"op": "sync"})["rows"]["lamp"],
            {"switch": "on"},
        )

    def test_snapshot_time(self):
        restore(
            self.b,
            {"instance": "demo", "rows": {"meter": {"power": {"value": 42, "at": 3}}}},
        )
        self.assertFalse(self.b.get("meter", "power")["fresh"])
        self.assertEqual(self.b.get("meter", "power")["at"], 3)

    def test_st_scan(self):
        caps = [{"id": "battery"}, {"id": "temperatureMeasurement"}]
        d = {
            "type": "ZIGBEE",
            "deviceId": "synthetic",
            "components": [{"capabilities": caps, "id": "side"}],
            "name": "t",
        }
        self.assertEqual(next(iter(scan([d])))["traits"], ["temperature", "battery"])
        self.assertEqual(list(scan([dict(d, type="LAN")])), [])

    def test_ha_scan(self):
        items = [
            {
                "entity_id": "sensor.test",
                "original_device_class": "humidity",
                "device_id": "room",
            },
            {
                "entity_id": "sensor.capbridge_loop",
                "original_device_class": "battery",
                "device_id": "room",
            },
        ]
        self.assertEqual(inventory(items), {"room": {"humidity": ["sensor.test"]}})
        self.assertEqual(
            ha_value("level", {"state": "on", "attributes": {"brightness": 128}})[0], 50
        )
        self.assertEqual(
            service(self.cfg["devices"]["shade"], "position", 30)["service"],
            "set_cover_position",
        )

    def test_package(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ca = root / "ca"
            ca.write_text("-----BEGIN CERTIFICATE-----\nfixture")
            m = generate(self.cfg, root / "edge", ca)
            self.assertEqual(len(m["nodes"]), 5)
            self.assertEqual(inputs(self.cfg), {"meter": "main"})
            self.assertNotIn("10000000-0000", (root / "edge/src/init.lua").read_text())
