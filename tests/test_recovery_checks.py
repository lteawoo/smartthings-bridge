import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from capbridge.doctor import inspect, status
from capbridge.guided import checks
from capbridge.provision import initialize


class RecoveryChecks(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "bridge"
        self.cfg = initialize(self.root, "127.0.0.1", "127.0.0.1", "demo")

    def test_restored_certificates_must_cover_receiver_and_match_root(self):
        self.assertEqual(inspect(self.cfg)["issues"], ["empty-selection"])
        self.cfg["listen"] = "127.0.0.2"
        self.assertIn("invalid-tls-material", inspect(self.cfg)["issues"])
        self.cfg["listen"] = "127.0.0.1"
        other = self.root.parent / "second"
        initialize(other, "127.0.0.1", "127.0.0.1", "demo")
        (self.root / "root.crt").write_bytes((other / "root.crt").read_bytes())
        self.assertFalse(checks(self.cfg, {})["tls"])

    @patch("socket.getaddrinfo", side_effect=AssertionError("unexpected DNS"))
    @patch("socket.socket.connect", side_effect=AssertionError("unexpected network"))
    def test_external_credentials_can_be_repaired_offline(self, connect, resolve):
        auth = self.root / "private-file"
        self.cfg["ha"] = {"url": "ws://example.invalid", "token_file": str(auth)}
        self.cfg["mqtt"] = {
            "host": "broker.invalid",
            "port": 1883,
            "username": "private-account",
            "password_file": str(auth),
        }
        result = inspect(self.cfg)
        self.assertTrue(
            {
                "unsafe-shadow-mqtt",
                "invalid-mqtt-ca",
                "invalid-ha-endpoint",
                "invalid-mqtt-credentials",
                "invalid-ha-token-file",
            }.issubset(result["issues"])
        )
        self.assertNotIn("private-", json.dumps(result))
        self.cfg["mqtt"].update(host="localhost", port=21883, isolated=True)
        self.cfg["ha"]["url"] = "wss://example.invalid/api/websocket"
        auth.write_text("  ")
        self.assertFalse(checks(self.cfg, {})["mqtt"])
        self.assertFalse(checks(self.cfg, {})["ha"])
        auth.write_text("synthetic")
        self.assertTrue(all(checks(self.cfg, {}).values()))
        self.cfg["mqtt"].update(port=True, ca=str(auth))
        self.assertIn("invalid-mqtt-endpoint", inspect(self.cfg)["issues"])
        self.assertIn("invalid-mqtt-ca", inspect(self.cfg)["issues"])
        self.assertNotIn("synthetic", json.dumps(inspect(self.cfg)))

    def test_report_before_first_start_and_after_recovery(self):
        self.assertEqual(status(self.cfg), {"stale": True, "issues": ["missing-health-report"]})
        report = self.root / "health.json"
        for body in ("{", "null", "{}", '{"updated_at":true}', '{"updated_at":1e400}'):
            report.write_text(body)
            self.assertEqual(
                status(self.cfg), {"stale": True, "issues": ["invalid-health-report"]}
            )
        report.write_text(json.dumps({"updated_at": time.time(), "devices": 0}))
        self.assertFalse(status(self.cfg)["stale"])
        self.assertEqual(status(self.cfg)["devices"], 0)
