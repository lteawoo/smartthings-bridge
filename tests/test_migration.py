import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_core import demo
from test_portable import registry

from capbridge.adapters.ha import HomeAssistant
from capbridge.adapters.setup import probe, restore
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

    def test_unobserved_field_is_not_a_zero_or_a_missing_packet(self):
        with TemporaryDirectory() as folder:
            cfg = demo()
            cfg.update(data=folder, observe_events=True)
            b = Bridge(cfg, Path(folder) / "bridge.sqlite", clock=lambda: 1000)
            try:
                evidence(b, "meter", "power", 0, 1001)
                evidence(b, "meter", "power", 0.0, 1001)
                evidence(b, "meter", "power", 1, 1001)
                evidence(b, "meter", "energy", 5, 998)
                evidence(b, "meter", "energy", 4.99995, 999)
                evidence(b, "meter", "energy", 5, 997)
            finally:
                b.close()
            report = observation(cfg)
            self.assertEqual(report["unobserved"], [{"alias": "meter", "trait": "switch"}])
            energy, power = report["events"]
            self.assertEqual(power["repeated_reports"], 1)
            self.assertEqual(power["same_second_changes"], 1)
            self.assertEqual(power["min_clock_offset_seconds"], -1)
            self.assertEqual(energy["max_clock_offset_seconds"], 3)
            self.assertEqual(energy["edge_time_reversals"], 1)
            self.assertEqual(energy["energy_decreases"], 1)
            self.assertAlmostEqual(energy["largest_decrease_kwh"], 0.00005)
            self.assertIsNone(power["largest_decrease_kwh"])
            self.assertEqual(
                reconcile_samples(cfg, [{"alias": "meter", "trait": "power", "source": None}])[
                    "meter"
                ]["power"],
                {"missing": 1},
            )

    def test_full_snapshot_omission_recovery_and_replay(self):
        cfg = demo()
        cfg["mode"] = "active"
        cfg["devices"]["meter"]["write"] = ["switch"]
        b = Bridge(cfg, clock=lambda: 1000)
        self.addCleanup(b.close)
        b.last_edge = 1000
        row = {"switch": {"value": "on", "at": 950}, "power": {"value": 0, "at": 920}}

        def apply(created, fields):
            restore(b, {"instance": "demo", "created": created, "rows": {"meter": fields}})

        apply(970, row)
        apply(980, {})
        apply(970, row)
        for k in row:
            self.assertFalse(b.get("meter", k)["fresh"])
        with self.assertRaisesRegex(ValueError, "current source state"):
            b.command("ha", "meter", "switch", "off", "test")
        apply(990, row)
        for k in row:
            self.assertTrue(b.get("meter", k)["fresh"])
        self.assertEqual(b.get("meter", "power")["checked"], 920)
        self.assertEqual(b.get("meter", "switch")["checked"], 990)
        b.ingest("st", "meter", "power", 10, 999, "edge", stamp="edge_event")
        apply(995, {})
        self.assertTrue(b.get("meter", "power")["fresh"])
        self.assertFalse(b.get("meter", "switch")["fresh"])
        with self.assertRaisesRegex(ValueError, "expired"):
            apply(500, row)

    def test_invalid_snapshot_cannot_partially_reenable_controls(self):
        cfg = demo()
        cfg["mode"] = "active"
        cfg["devices"]["meter"]["write"] = ["switch"]
        b = Bridge(cfg, clock=lambda: 1000)
        self.addCleanup(b.close)
        b.last_edge = 1000
        switch = {"switch": {"value": "on", "at": 990}}
        restore(b, {"instance": "demo", "created": 990, "rows": {"meter": switch}})
        restore(b, {"instance": "demo", "created": 991, "rows": {}})
        initial = b.db.total_changes
        for tail in [
            {"unknown": {}},
            {"climate": {}},
            {"meter": {**switch, "other": {}}},
            {"meter": {**switch, "energy": None}},
            {"meter": {**switch, "power": {"at": 990}}},
            {"meter": {**switch, "energy": {"at": 990, "value": 2, "unit": "W"}}},
            {"meter": {**switch, "power": {"at": 990, "value": True}}},
            {"meter": {**switch, "power": {"at": float("nan"), "value": 1}}},
            {"meter": {**switch, "power": {"at": 1011, "value": 1}}},
            {"meter": {**switch, "power": {"at": 990, "value": 1, "bad": 0}}},
        ]:
            with self.subTest(tail=tail):
                with self.assertRaises(ValueError):
                    restore(
                        b,
                        {"instance": "demo", "created": 995, "rows": {"meter": switch, **tail}},
                    )
                self.assertEqual(b.db.total_changes, initial)
                self.assertEqual(b.last_check, 991)
                self.assertFalse(b.get("meter", "switch")["fresh"])
                with self.assertRaisesRegex(ValueError, "current source state"):
                    b.command("ha", "meter", "switch", "off", "test")
        restore(
            b,
            {
                "instance": "demo",
                "created": 995,
                "rows": {
                    "meter": {**switch, "energy": {"at": 990, "value": 500, "unit": "Wh"}}
                },
            },
        )
        self.assertTrue(b.get("meter", "switch")["fresh"])
        self.assertEqual(b.get("meter", "energy")["value"], 0.5)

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
