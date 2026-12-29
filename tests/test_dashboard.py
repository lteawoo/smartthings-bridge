import json
import tempfile
import unittest
from pathlib import Path

from aiohttp.test_utils import AioHTTPTestCase
from test_core import demo

from capbridge.core import Bridge
from capbridge.dashboard import application, snapshot
from capbridge.monitor import diagnostics


class Projection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.report = Path(tmp.name) / "bridge.json"
        cfg = demo()
        cfg["devices"]["meter"]["ttl"] = {"power": 10}
        cfg["devices"]["lamp"]["name"] = cfg["devices"]["meter"]["name"]
        self.b = Bridge(cfg, clock=lambda: 1800000000)
        self.addCleanup(self.b.close)
        self.b.last_edge = self.b.clock()
        self.b.ingest("st", "meter", "power", 0, self.b.clock(), "test")
        self.doc = diagnostics(self.b)
        self.doc["mqtt"] = False

    def read(self, offset=0):
        self.report.write_text(json.dumps(self.doc))
        return snapshot(self.report, self.b.clock() + offset)

    def test_report_clock_is_not_receipt_time(self):
        power = self.doc["items"][0]["traits"]["power"]
        self.assertEqual(power["received_at"], self.b.clock())
        power.update(at=self.b.clock() - 12, source="edge_event")
        row = self.read()["devices"][0]["fields"][1]
        self.assertEqual(row["received_at"] - row["at"], 12)
        self.assertEqual(row["time_basis"], "edge_event")
        power.pop("received_at")
        power.update(source="private")
        row = self.read()["devices"][0]["fields"][1]
        self.assertIsNone(row["received_at"])
        self.assertIsNone(row["time_basis"])
        self.assertEqual(row["at"], self.b.clock() - 12)

    def test_stable_ids_and_closed_projection(self):
        self.doc["token"] = "sensitive"
        self.doc["items"][0]["traits"]["power"]["value"] = "sensitive"
        first = self.read()
        self.assertNotIn("sensitive", json.dumps(first))
        self.assertNotIn(self.b.cfg["devices"]["meter"]["device"], json.dumps(first))
        ids = [d["id"] for d in first["devices"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.b.devices["meter"]["name"] = "Changed"
        self.doc = diagnostics(self.b)
        self.doc["mqtt"] = True
        self.doc["items"].reverse()
        self.assertEqual(ids, [d["id"] for d in reversed(self.read()["devices"])])

    def test_connections_and_expiry(self):
        first = self.read()
        self.assertEqual(
            [c["status"] for c in first["connections"]], ["current", "disabled", "offline"]
        )
        self.assertEqual(first["devices"][1]["fields"][0]["status"], "disabled")

        def power(t):
            return self.read(t)["devices"][0]["fields"][1]

        self.assertEqual(power(9)["status"], "current")
        self.assertIsNone(power(9)["value"])
        self.assertEqual(power(10)["status"], "stale")
        self.assertFalse(self.read(29)["stale"])
        self.assertTrue(self.read(30)["stale"])
        self.assertTrue(self.read(-6)["stale"])
        self.assertEqual(self.read(30)["connections"][0]["status"], "stale")

    def test_source_permissions_and_counters(self):
        meter = self.doc["items"][0]
        switch = meter["traits"]["switch"]
        switch.update(
            status="current",
            at=self.b.clock(),
            valid_until=self.b.clock() + 900,
            writable=True,
            write_until=self.b.clock() + 8,
        )

        def writable(t=0):
            return self.read(t)["devices"][0]["fields"][0]["writable"]

        first = self.read()
        self.assertEqual(first["devices"][0]["origin"], "st")
        self.assertEqual(first["counts"], {"denied": 0, "check_errors": 0, "counter_drops": 0})
        self.assertFalse(writable())
        self.doc["mode"] = "active"
        self.assertTrue(writable())
        self.assertFalse(writable(9))
        meter["protected"] = True
        self.assertFalse(writable())
        self.doc["denied"] = "untrusted"
        self.assertEqual(self.read()["devices"], [])

    def test_missing_bad_and_recovered_reports(self):
        self.assertEqual(snapshot(self.report, 0)["connections"][0]["status"], "waiting")
        for bad in ["invalid", "null", '{"updated_at":NaN}']:
            self.report.write_text(bad)
            result = snapshot(self.report, 0)
            self.assertTrue(result["stale"])
            self.assertEqual(result["connections"][0]["status"], "error")
            self.assertEqual(result["devices"], [])
        self.assertFalse(self.read()["stale"])


class ManagementServer(AioHTTPTestCase):
    async def get_application(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "index.html").write_text("demo")
            return application(None, folder)

    async def test_contract(self):
        r = await self.client.get("/api/v1/status")
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertNotIn("Access-Control-Allow-Origin", r.headers)
        data = await r.json()
        self.assertEqual(data["schema"], 1)
        self.assertEqual(data["product"], "bridge")
        self.assertTrue(data["demo"])
        self.assertEqual(data["mode"], "shadow")
        self.assertTrue(data["devices"][0]["protected"])
        self.assertFalse(data["devices"][0]["fields"][0]["writable"])
        self.assertEqual(data["devices"][0]["fields"][1]["value"], 0)
        self.assertEqual(await (await self.client.get("/")).text(), "demo")

    async def test_read_only(self):
        for path in ["/edge", "/index.html", "/bridge.json", "/config.json"]:
            self.assertEqual((await self.client.get(path)).status, 404)
        self.assertEqual((await self.client.post("/api/v1/status")).status, 405)
        for headers in [
            {"Host": "attacker.invalid"},
            {"Origin": "null"},
            {"Sec-Fetch-Site": "cross-site"},
        ]:
            r = await self.client.get("/api/v1/status", headers=headers)
            self.assertEqual(r.status, 403)
