import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_core import demo
from test_portable import registry

from capbridge.adapters.ha import HomeAssistant
from capbridge.adapters.setup import probe
from capbridge.audit import bindings, compare, evidence, observation, reconcile_samples
from capbridge.core import Bridge
from capbridge.model import validate
from capbridge.monitor import Monitor


def meters():
    return [
        {
            "alias": "meter",
            "trait": k,
            "topic": "input/" + topic,
            "entity": "sensor." + k,
            "statistic": "sensor." + k,
            "unique_id": "id_" + k,
            "device_class": k,
            "unit": u,
        }
        for k, topic, u in [("power", "energy", "W"), ("energy", "power", "kWh")]
    ]


class Migration(unittest.TestCase):
    def test_keep_identity(self):
        self.assertEqual(bindings(demo(), meters()), {"bindings": 2, "publish": False})

    def test_invalid_binding(self):
        for key, value in [
            ("topic", "input/power"),
            ("topic", "#"),
            ("entity", "binary_sensor.power"),
            ("unit", "kWh"),
            ("statistic", "sensor.new"),
            ("command_topic", "set"),
            ("unique_id", "id_energy"),
        ]:
            rows = meters()
            rows[0][key] = value
            with self.assertRaises(ValueError):
                bindings(demo(), rows)
        with self.assertRaises(ValueError):
            bindings(demo(), meters()[:1])

    def test_snapshot_fails_closed(self):
        import json

        from capbridge.adapters.setup import load_snapshot

        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "source.json"
            for t in (0, 699, 1011, None, True):
                p.write_text(json.dumps({"created": t, "instance": "demo", "rows": {}}))
                with self.assertRaises(ValueError):
                    load_snapshot(p, "demo", 1000)
            p.write_text(json.dumps({"created": 999, "instance": "demo", "rows": {}}))
            self.assertEqual(load_snapshot(p, "demo", 1000)["created"], 999)
            with self.assertRaises(ValueError):
                load_snapshot(p, "other", 1000)

    def test_alignment(self):
        data = [
            {
                "alias": "meter",
                "trait": "energy",
                "source": {"at": 100, "value": 0},
                "candidate": candidate,
            }
            for candidate in (
                None,
                {"at": 100, "value": 0},
                {"at": 110, "value": 1},
                {"at": 111, "value": 0},
            )
        ]
        self.assertEqual(
            compare(demo(), data)["meter"]["energy"],
            {"match": 1, "missing": 1, "unaligned": 1, "difference": 1},
        )

    def test_arrival_gaps_per_field_independent_of_source_clock(self):
        with TemporaryDirectory() as folder:
            cfg = demo()
            cfg.update(data=folder, observe_events=True)
            now = 1000
            b = Bridge(cfg, Path(folder) / "bridge.sqlite", clock=lambda: now)
            try:
                evidence(b, "meter", "energy", 2, 991)
                evidence(b, "meter", "power", 0, 992)
                now += 20
                evidence(b, "meter", "power", 0, 1011)
                now += 100
                evidence(b, "meter", "power", 5, 1119)
                Monitor(b).record()
            finally:
                b.close()
            rows = {e["trait"]: e for e in observation(cfg)["events"]}
            self.assertIsNone(rows["energy"]["mean_gap_seconds"])
            self.assertIsNone(rows["energy"]["max_gap_seconds"])
            self.assertEqual(rows["power"]["last"], 1119)
            self.assertEqual(rows["power"]["last_received"], 1120)
            self.assertEqual(rows["power"]["mean_gap_seconds"], 60)
            self.assertEqual(rows["power"]["max_gap_seconds"], 100)

    def test_evidence_survives_restart(self):
        with TemporaryDirectory() as folder:
            cfg = demo()
            cfg.update(data=folder, observe_events=True)
            db = Path(folder) / "bridge.sqlite"
            b = Bridge(cfg, db, clock=lambda: 1000)
            evidence(b, "meter", "energy", 2, 992)
            b.ingest("st", "meter", "energy", 3, 995, "read")
            Monitor(b).record()
            b.close()
            self.assertEqual(observation(cfg)["events"][0]["count"], 1)
            source = [
                {
                    "alias": "meter",
                    "trait": "energy",
                    "source": {"at": 993, "value": 2000, "unit": "Wh"},
                }
            ]
            self.assertEqual(reconcile_samples(cfg, source)["meter"]["energy"], {"match": 1})
            b = Bridge(cfg, db, clock=lambda: 1001)
            self.assertFalse(b.get("meter", "energy")["fresh"])
            b.close()
            b = Bridge(cfg, db, clock=lambda: 1000 + 8 * 86400)
            b.close()
            self.assertFalse(observation(cfg)["events"])

    def test_probe_redacts(self):
        with patch("capbridge.adapters.setup.snapshot", side_effect=RuntimeError("secret")):
            self.assertEqual(probe(demo(), "x"), {"complete": False, "issue": "source-access"})

    def test_autodiscovery_filter_required(self):
        cfg = demo()
        cfg["ha"] = {"auto_discover": True}
        with self.assertRaises(ValueError):
            validate(cfg)

    def test_automatic_template_only(self):
        cfg = demo()
        cfg["ha"] = {"auto_discover": True, "url": "ws://localhost"}
        cfg["extensions"] = {
            "discovery": {"labels": ["share"], "traits": ["temperature", "humidity", "battery"]}
        }
        b = Bridge(cfg)
        self.addCleanup(b.close)
        h = HomeAssistant(b, None)
        r = registry()
        before = set(b.devices)
        h.enroll(r)
        (new,) = set(b.devices) - before
        self.assertTrue(b.devices[new]["protected"])
        self.assertFalse(b.devices[new].get("write"))
        h.enroll(r)
        self.assertEqual(len(b.devices), len(before) + 1)
        r["devices"][0]["labels"] = []
        h.enroll(r)
        self.assertIn(new, h.paused)
        self.assertNotIn("sensor.temperature", h.bound)
        r["devices"][0]["labels"] = ["share"]
        h.enroll(r)
        self.assertIn("sensor.temperature", h.bound)

    def test_no_extra_traits(self):
        cfg = demo()
        cfg["ha"] = {"auto_discover": True, "url": "ws://localhost"}
        cfg["extensions"] = {"discovery": {"labels": ["share"], "traits": ["temperature"]}}
        b = Bridge(cfg)
        self.addCleanup(b.close)
        before = len(b.devices)
        HomeAssistant(b, None).enroll(registry())
        self.assertEqual(len(b.devices), before)


class RegistrySession(unittest.IsolatedAsyncioTestCase):
    async def test_shuffled_registry_sync(self):
        from datetime import UTC, datetime

        from capbridge.monitor import diagnostics

        cfg = demo()
        with TemporaryDirectory() as tmp:
            token = Path(tmp) / "token"
            token.write_text("fake")
            cfg["ha"] = {
                "auto_discover": True,
                "url": "ws://localhost",
                "token_file": str(token),
            }
            cfg["extensions"] = {
                "discovery": {
                    "labels": ["share"],
                    "traits": ["temperature", "humidity", "battery"],
                }
            }
            b = Bridge(cfg)
            self.addCleanup(b.close)
            ha = HomeAssistant(b, None)
            r = registry()
            state = {
                "entity_id": "sensor.temperature",
                "last_updated": datetime.now(UTC).isoformat(),
                "state": "22",
                "attributes": {"unit_of_measurement": "°C"},
            }

            class Fake:
                closed = False

                def __init__(self):
                    self.calls = []
                    self.messages = [{"type": "auth_required"}, {"type": "auth_ok"}] + [
                        {"type": "result", "success": True, "id": i, "result": v}
                        for i, v in [
                            (1, None),
                            (4, r["entities"]),
                            (2, r["devices"]),
                            (3, [{"area_id": "r", "name": "West"}]),
                            (5, [state]),
                        ]
                    ]

                async def send_json(self, obj):
                    self.calls.append(obj["type"])

                async def receive_json(self, timeout):
                    msg = self.messages.pop(0)
                    self.closed = not self.messages
                    return msg

            ws = Fake()
            await ha.session(ws)
            self.assertEqual(ws.calls[-1], "get_states")
            self.assertNotIn("call_service", ws.calls)
            self.assertTrue(b.ha_online)
            self.assertEqual(diagnostics(b)["freshness"]["current"], 1)
            self.assertEqual(diagnostics(b)["discovery"], {"reuse": 1})
