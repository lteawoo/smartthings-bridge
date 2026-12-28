import json
import tempfile
import unittest
from pathlib import Path

from test_core import demo

from capbridge.adapters.ha import replay
from capbridge.catalog import metadata, review
from capbridge.core import Bridge
from capbridge.monitor import diagnostics
from capbridge.provision import initialize
from capbridge.recovery import copy_install


class Lifecycle(unittest.TestCase):
    def test_metadata_scoped_both_ways(self):
        cfg = demo()
        cfg["location"] = "local"
        cfg["extensions"] = {"metadata": {"names": True, "areas": True}}
        cfg["devices"]["lamp"]["area"] = "Studio"
        rows = [
            {
                "deviceId": "mirror",
                "locationId": "local",
                "type": "LAN",
                "lan": {"driverId": "self", "networkId": "capbridge-demo-mirror-lamp"},
                "label": "old",
            },
            {
                "deviceId": cfg["devices"]["meter"]["device"],
                "locationId": "local",
                "label": "Meter new",
                "roomId": "room",
            },
        ]
        rooms = [{"roomId": "room", "locationId": "local", "name": "Studio"}]
        self.assertEqual(metadata(cfg, "other", rows, rooms), [])
        self.assertEqual(cfg["devices"]["meter"]["area"], "Studio")
        self.assertEqual(cfg["devices"]["meter"]["name"], "Meter new")
        self.assertEqual(
            metadata(cfg, "self", rows, rooms),
            [("mirror", {"label": "Lamp", "roomId": "room"})],
        )
        rooms.append({**rooms[0], "roomId": "collision"})
        self.assertNotIn("roomId", metadata(cfg, "self", rows, rooms)[0][1])

    def test_review_without_activation(self):
        cfg = demo()
        b = Bridge(cfg)
        self.addCleanup(b.close)
        patch = {
            "revision": diagnostics(b)["revision"],
            "changes": [{"index": 0, "action": "control"}],
        }
        self.assertEqual(review(cfg, patch), {"meter": "control"})
        self.assertNotIn("write", cfg["devices"]["meter"])
        cfg["devices"]["meter"]["protected"] = True
        with self.assertRaises(ValueError):
            review(cfg, patch)
        patch["revision"] = diagnostics(b)["revision"]
        with self.assertRaises(ValueError):
            review(cfg, patch)

    def test_replay(self):
        cfg = demo()
        b = Bridge(cfg, clock=lambda: 1000)
        self.addCleanup(b.close)
        doc = {
            "instance": "demo",
            "created": 999,
            "states": [
                {
                    "entity_id": "cover.blind",
                    "state": "closed",
                    "attributes": {"current_position": 0},
                    "at": 30,
                }
            ],
        }
        replay(b, doc)
        self.assertEqual(b.get("shade", "position")["value"], 0)
        cfg["mode"] = "active"
        with self.assertRaises(ValueError):
            replay(b, doc)

    def test_restore_demotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = initialize(root / "original", "127.0.0.1", "127.0.0.1", "demo")
            cfg.update(devices=demo()["devices"], mode="active", mqtt={"exclusive": True})
            cfg["devices"]["lamp"]["write"] = ["switch"]
            path = root / "original" / "config.json"
            path.write_text(json.dumps(cfg))
            b = Bridge(cfg, root / "original" / "bridge.sqlite")
            b.ingest("st", "meter", "power", 0, b.clock(), "p")
            copy_install(path, root / "copy")
            b.close()
            dest = root / "restored"
            copy_install(root / "copy" / "config.json", dest, restore=True)
            result = json.loads((dest / "config.json").read_text())
            self.assertEqual(result["mode"], "shadow")
            self.assertNotIn("mqtt", result)
            self.assertNotIn("write", result["devices"]["lamp"])
            b = Bridge(result, dest / "bridge.sqlite")
            self.assertFalse(b.get("meter", "power")["fresh"])
            b.close()
            with self.assertRaises(FileExistsError):
                copy_install(path, dest)
