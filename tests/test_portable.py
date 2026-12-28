import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_core import demo

from capbridge.adapters.edgepack import generate
from capbridge.adapters.setup import restore, scan
from capbridge.adapters.smartthings import BINDINGS
from capbridge.catalog import sync_metadata
from capbridge.core import Bridge
from capbridge.doctor import inspect, status
from capbridge.extensions import reconcile
from capbridge.model import TRAITS, validate


def registry(platform="native"):
    return {
        "areas": [{"id": "r", "name": "West"}],
        "devices": [{"id": "abc", "name": "Test", "area_id": "r", "labels": ["share"]}],
        "entities": [
            {
                "device_id": "abc",
                "entity_id": "sensor." + k,
                "platform": platform,
                "original_device_class": k,
            }
            for k in ("temperature", "humidity", "battery")
        ],
    }


class Portable(unittest.TestCase):
    def test_typed_profile_includes_standard_capability(self):
        import yaml

        cfg = demo()
        cfg["devices"] = {"meter": cfg["devices"]["meter"]}
        cfg["devices"]["other"] = {
            **cfg["devices"]["meter"],
            "device": "another",
            "slot": "second",
        }
        with tempfile.TemporaryDirectory() as tmp:
            ca = Path(tmp) / "root.crt"
            ca.write_text("-----BEGIN CERTIFICATE-----")
            dest = Path(tmp) / "driver"
            generate(cfg, dest, ca)
            profile = yaml.safe_load(next((dest / "profiles").glob("*-input.yml")).read_text())
            self.assertEqual(len(profile["components"]), 2)
            for component in profile["components"]:
                self.assertEqual(
                    {item["id"] for item in component["capabilities"]},
                    {"refresh", cfg["input_cap"]},
                )

    def test_binary_is_not_a_meter(self):
        from capbridge.adapters.ha import detect

        for kind in ("power", "battery", "energy"):
            self.assertEqual(detect({"entity_id": "binary_sensor.a", "device_class": kind}), [])
            self.assertEqual(detect({"entity_id": "sensor.a", "device_class": kind}), [kind])
        self.assertEqual(
            detect({"entity_id": "binary_sensor.a", "device_class": "opening"}), ["contact"]
        )

    def test_source_selection(self):
        cfg = demo()
        cfg["devices"] = {}
        cfg["extensions"] = {"discovery": {"identifier_prefixes": ["local_"]}}
        r = registry()
        for x in ([], [["mqtt", "mirror_1"]], [["mqtt", None]]):
            r["devices"][0]["identifiers"] = x
            reconcile(cfg, r)
            self.assertFalse(cfg["devices"])
        r["devices"][0]["identifiers"] = [["mqtt", "local_1"]]
        reconcile(cfg, r)
        self.assertEqual(len(cfg["devices"]), 1)

    def test_neutral_core(self):
        self.assertEqual(BINDINGS.keys(), TRAITS.keys())
        self.assertFalse(hasattr(TRAITS["temperature"], "capability"))

    def test_switch_only_no_custom(self):
        cfg = demo()
        cfg.pop("input_cap")
        with tempfile.TemporaryDirectory() as tmp:
            ca = Path(tmp) / "pub"
            ca.write_text("-----BEGIN CERTIFICATE-----")
            with self.assertRaises(ValueError):
                generate(cfg, Path(tmp) / "invalid", ca)
            cfg["devices"]["meter"]["traits"] = ["switch"]
            self.assertNotIn("input_cap", generate(cfg, Path(tmp) / "driver", ca))

    def test_default_keeps_raw_and_counts_drop(self):
        for policy, expected in [("observe", 0), ("hold", 230)]:
            cfg = demo()
            cfg["extensions"] = {"counter": policy}
            b = Bridge(cfg, clock=lambda: 1000)
            self.addCleanup(b.close)
            for at, v in ((990, 230), (999, 0)):
                b.ingest("st", "meter", "energy", v, at, str(at))
            self.assertEqual(b.get("meter", "energy")["value"], expected)
            self.assertEqual(b.counter_drops, 1)

    def test_clock_skew(self):
        for delta in [-1, 0, 1]:
            b = Bridge(demo(), clock=lambda: 1010)
            self.addCleanup(b.close)
            b.ingest("st", "meter", "power", 7, 1000, "edge", stamp="edge_event")
            restore(
                b,
                {
                    "instance": "demo",
                    "rows": {"meter": {"power": {"value": 7, "at": 1000 + delta}}},
                },
            )
            self.assertEqual(b.get("meter", "power")["stamp"], "source")
            self.assertEqual(b.ingest("st", "meter", "power", 5, 999 + delta, "old"), "older")

    def test_no_implicit_metadata(self):
        with patch("capbridge.catalog.cli") as call:
            self.assertEqual(sync_metadata(demo(), "driver", "cli", True), 0)
            call.assert_not_called()
        self.assertFalse(reconcile(demo(), registry()))

    def test_vendor_independent_profiles(self):
        for platform in ("mqtt", "zha", "hue", "esphome"):
            cfg = demo()
            cfg["extensions"] = {
                "discovery": {
                    "platforms": [platform],
                    "labels": ["share"],
                    "traits": ["temperature"],
                }
            }
            r = registry(platform)
            result = reconcile(cfg, r)
            key = next(iter(result))
            self.assertEqual(result[key], "reuse")
            row = cfg["devices"][key]
            self.assertNotIn("area", row)
            self.assertTrue(row["protected"])
            self.assertNotIn("write", row)
            self.assertEqual(reconcile(cfg, r)[key], "existing")
            r["entities"][0]["entity_id"] = "sensor.other"
            self.assertEqual(reconcile(cfg, r)[key], "review-binding")
            r["devices"].clear()
            self.assertEqual(reconcile(cfg, r)[key], "review-removal")

    def test_ambiguous(self):
        cfg = demo()
        cfg["extensions"] = {"discovery": {"areas": ["West"]}}
        r = registry()
        r["entities"].append({**r["entities"][0], "entity_id": "sensor.other"})
        self.assertEqual(reconcile(cfg, r), {"abc": "review-channels"})

    def test_capability_detection(self):
        for kind in ("ZIGBEE", "ZWAVE", "VIPER", "MATTER", "OCF"):
            item = {
                "name": "Synthetic",
                "deviceId": "sample",
                "type": kind,
                "components": [
                    {
                        "id": "main",
                        "capabilities": [{"id": "battery"}, {"id": "temperatureMeasurement"}],
                    }
                ],
            }
            self.assertEqual(next(scan([item]))["traits"], ["temperature", "battery"])
            self.assertFalse(list(scan([{**item, "type": "LAN"}])))

    def test_invalid_options(self):
        for extension in (
            {"counter": "skip"},
            {"metadata": {"areas": "no"}},
            {"discovery": {"labels": []}},
            {"unknown": True},
        ):
            with self.assertRaises(ValueError):
                validate({**demo(), "extensions": extension})

    def test_redacted_preflight(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = demo()
            cfg["data"] = folder
            data = inspect(cfg)
            self.assertIn("register-typed-input", data["issues"])
            self.assertEqual(data["writable"], 0)
            self.assertNotIn("sensor.", json.dumps(data))
            (Path(folder) / "health.json").write_text('{"updated_at":1}')
            self.assertEqual(status(cfg), {"stale": True})
