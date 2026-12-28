"""Exercise the adapter with a recording sink and a synthetic clock only."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from test_core import demo

from capbridge.adapters.mqtt import HomeMQTT
from capbridge.core import Bridge


class DiscoveryRecovery(unittest.IsolatedAsyncioTestCase):
    root = "capbridge/demo/meter/"

    async def asyncSetUp(self):
        cfg = demo()
        cfg["devices"]["meter"]["traits"].append("button")
        self.now = 1000
        self.bridge = Bridge(cfg, clock=lambda: self.now)
        self.addCleanup(self.bridge.close)
        self.bridge.last_edge = self.now
        self.broker = HomeMQTT(self.bridge)
        self.broker.loop = SimpleNamespace(time=self.bridge.clock)
        self.broker.client = Mock()
        self.sink = self.broker.client.publish

    def sent(self, suffix):
        return [c.args[1] for c in self.sink.call_args_list if c.args[0] == self.root + suffix]

    async def test_birth_restates_current_values_once_even_for_late_subscribers(self):
        self.bridge.ingest("st", "meter", "power", 0, self.now, "a")
        self.broker.up()
        self.assertEqual(self.sent("power"), ["0"])
        self.assertEqual(self.sent("energy/online"), ["offline"])
        retained = {
            c.args[0]: json.loads(c.args[1])
            for c in self.sink.call_args_list
            if c.args[0].startswith("homeassistant/") and c.args[3]
        }
        self.assertEqual(len(retained), 4)
        self.assertEqual(len({x["unique_id"] for x in retained.values()}), 4)
        self.assertTrue(all("command_topic" not in x for x in retained.values()))
        self.assertEqual(self.broker.client.subscribe.call_count, 1)
        self.broker.client.subscribe.assert_called_once_with("homeassistant/status")
        self.broker.publish("meter", "button", "pushed")
        self.assertEqual(len(self.sent("button")), 1)
        self.broker.message("homeassistant/status", b"online")
        self.sink.reset_mock()
        self.now += 3
        self.broker.tick()
        self.now += 4
        self.broker.tick()
        self.assertEqual(self.sent("power"), ["0"])
        self.assertEqual(self.sent("power/online"), ["online"])
        self.assertEqual(self.sent("button"), [])

    async def test_gap_disconnect_late_and_duplicate_events(self):
        self.broker.up()

        def ingest(watts, at, token):
            return self.bridge.ingest("st", "meter", "power", watts, at, token)

        self.assertEqual(ingest(20, 1000, "first"), "accepted")
        self.broker.tick()
        self.assertEqual(self.sent("power"), ["20"])
        self.broker.down()
        self.sink.reset_mock()
        self.now += 30
        self.broker.tick()
        self.broker.message("homeassistant/status", b"online")
        self.sink.assert_not_called()
        self.broker.up()
        self.assertEqual(self.sent("power/online"), ["offline"])
        self.assertEqual(self.sent("power"), [])
        self.now += 901
        self.bridge.last_edge = self.now
        self.broker.tick()
        self.assertEqual(self.sent("power"), [])
        self.assertEqual(ingest(20, 1000, "first"), "duplicate")
        self.assertEqual(ingest(9, 999, "old"), "older")
        self.broker.tick()
        self.assertEqual(self.sent("power"), [])
        self.assertEqual(ingest(3, self.now, "new"), "accepted")
        self.broker.tick()
        self.assertEqual(self.sent("power"), ["3"])
        self.assertEqual(self.sent("power/online")[-1], "online")

    async def test_reconnect_does_not_delete_previously_owned_discovery(self):
        obsolete = "homeassistant/sensor/capbridge_demo_removed_energy/config"
        with self.bridge.db:
            self.bridge.db.execute("insert into meta values(?,?)", (obsolete, "owned"))
        self.broker.up()
        self.broker.down()
        self.broker.up()
        for c in self.sink.call_args_list:
            self.assertNotEqual(c.args[0], obsolete)
            self.assertNotEqual(c.args[1], b"")
