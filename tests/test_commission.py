import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from capbridge.guided import Conflict, Setup, sample
from capbridge.provision import initialize
from capbridge.watch import refresh


class Commission(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name) / "private"
        self.cfg = self.base / "config.json"
        self.inv = self.base / "inventory.json"
        self.profiles = self.base / "config.json.brokers.json"
        initialize(self.base, "127.0.0.1", "127.0.0.1", "test")
        sample(self.inv)
        self.store = Setup(self.cfg, self.inv)
        self.get = lambda: self.store.load()[0]
        (self.base / "auth.txt").write_text("fictional")
        ep = {
            "host": "127.0.0.1",
            "port": 31883,
            "username": "test-user",
            "password_file": str(self.base / "auth.txt"),
        }
        self.data = {"Lab": {"mqtt": {**ep, "isolated": True}}}
        self.profiles.write_text(json.dumps(self.data))

    def submit(self, action, **extra):
        return self.store.transact(
            {"action": action, "devices": [], "revision": self.get()["revision"], **extra}
        )

    def test_profile_and_removal(self):
        state = self.get()
        self.assertTrue(state["profiles"][0]["endpoints"][0]["auth"])
        for hidden in ("test-user", "auth.txt", "fictional", "127.0.0.1"):
            self.assertNotIn(hidden, json.dumps(state))
        device = state["devices"][0]
        plan = {"devices": [{"id": device["id"], "fields": device["fields"]}], "profile": "Lab"}
        review = self.submit("review", **plan)
        self.assertEqual(review["plan"]["total"], 1)
        with self.assertRaises(Conflict):
            self.submit("apply", devices=plan["devices"])
        self.submit("apply", **plan)
        saved = self.cfg.read_bytes()
        self.assertIn(b"31883", saved)
        removal = {"remove": [device["id"]]}
        with self.assertRaises(Conflict):
            self.submit("apply", **removal)
        self.submit("review", **removal)
        self.submit("apply", **removal)
        self.assertFalse(json.loads(self.cfg.read_bytes())["devices"])
        self.submit("restore")
        self.assertEqual(self.cfg.read_bytes(), saved)

    def test_untrusted_input(self):
        with self.assertRaises(ValueError):
            self.submit("review", profile="other")
        with self.assertRaises(ValueError):
            self.submit("review", profile={"host": "invalid"})
        self.profiles.write_text('{"Lab":{}}')
        self.assertIn({"id": "profiles", "status": "error"}, self.get()["checks"])

    def test_inventory_changes_and_ownership(self):
        data = json.loads(self.cfg.read_bytes())
        data["location"] = "test"
        self.cfg.write_text(json.dumps(data))
        rows = json.loads(self.inv.read_bytes())["st"]
        opts = SimpleNamespace(
            config=self.cfg, output=self.base / "watch.json", cli="offline", driver=None
        )
        with patch("capbridge.watch.cli", return_value=rows):
            refresh(opts)
            self.store.source = opts.output
            device = self.get()["devices"][0]
            changes = {"devices": [{"id": device["id"], "fields": device["fields"]}]}
            self.submit("review", **changes)
            self.submit("apply", **changes)
            rows[0]["name"] = "Changed"
            refresh(opts)
            self.assertEqual(self.get()["devices"][0]["drift"], "changed")
            rows.clear()
            refresh(opts)
            self.assertEqual(self.get()["devices"][0]["drift"], "missing")
            opts.output = self.inv
            with self.assertRaises(ValueError):
                refresh(opts)

    def test_create_local_profile_and_redact(self):
        ep = {
            "host": "localhost",
            "port": 21883,
            "username": "demo-login",
            "secret": "example-only",
            "certificate": "",
        }
        settings = {key: ep for key in self.data["Lab"]}

        def create(name):
            return self.store.transact(
                {
                    "action": "create_profile",
                    "revision": self.get()["revision"],
                    "name": name,
                    "settings": settings,
                }
            )

        ep["host"] = "broker.example.invalid"
        with self.assertRaises(ValueError):
            create("remote")
        self.assertFalse(list(self.base.glob("mqtt-*")))
        ep["host"] = "localhost"
        state = create("New")
        self.assertEqual(len(state["profiles"]), 2)
        self.assertNotIn("example-only", json.dumps(state))
        self.assertNotIn("demo-login", json.dumps(state))
        with self.assertRaises(ValueError):
            create("New")
        self.assertEqual(len(list(self.base.glob("mqtt-*"))), 1)

    def test_retired_topics(self):
        from capbridge.watch import cleanup

        d = next(x for x in self.get()["devices"] if x["origin"] == "st")
        plan = {"profile": "Lab", "devices": [{"id": d["id"], "fields": d["fields"]}]}
        self.submit("review", **plan)
        self.submit("apply", **plan)
        self.submit("review", remove=[d["id"]])
        self.submit("apply", remove=[d["id"]])
        with patch("capbridge.adapters.mqtt.mqtt.Client") as client:
            cleanup(self.cfg)
            client.assert_not_called()
            mock = client.return_value

            def ack():
                mock.on_connect(mock, None, None, SimpleNamespace(is_failure=False), None)

            mock.loop_start.side_effect = ack
            cleanup(self.cfg, True)
            self.assertEqual(mock.publish.call_count, len(d["fields"]))
            self.assertTrue(
                all(
                    call.args[1] == b"" and call.args[0].endswith("/config")
                    for call in mock.publish.call_args_list
                )
            )
