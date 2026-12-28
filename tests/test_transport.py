import asyncio
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import web
from test_core import demo

from capbridge.adapters.ha import HomeAssistant
from capbridge.adapters.mqtt import HomeMQTT
from capbridge.core import Bridge
from capbridge.monitor import Monitor
from capbridge.onboard import extend
from capbridge.service import Endpoint


class Setup(unittest.TestCase):
    def test_extend_idempotent(self):
        cfg = demo()
        device = "00000000-0000-4000-8000-000000000003"
        rows = [
            {
                "type": "ZIGBEE",
                "deviceId": device,
                "name": "Zip",
                "components": [{"id": "main", "capabilities": [{"id": "switch"}]}],
            }
        ]
        ha = [
            {
                "device_id": "therm",
                "entity_id": "sensor.t",
                "original_device_class": "temperature",
            }
        ]
        found = extend(cfg, ha, rows, ["therm", device])
        self.assertEqual(len(found), 2)
        snapshot = json.dumps(cfg)
        extend(cfg, ha, rows, [device, "therm"])
        self.assertEqual(json.dumps(cfg), snapshot)
        self.assertEqual(cfg["devices"]["meter"]["slot"], "main")
        for key in found:
            self.assertNotIn("write", cfg["devices"][key])

    def test_ambiguous(self):
        rows = [{"device_id": "d", "entity_id": "switch." + key} for key in ("x", "y")]
        with self.assertRaises(ValueError):
            extend(demo(), rows, [], ["d"])

    def test_observation_counters(self):
        b = Bridge(demo())
        self.addCleanup(b.close)
        mon = Monitor(b)
        mon.record()
        b.last_edge = b.clock()
        b.ingest("st", "meter", "power", 15, b.clock(), "a")
        mon.record()
        mon.record()
        self.assertEqual(
            b.db.execute(
                "select sum(checks),sum(hub_online),sum(samples),sum(boots) from windows"
            ).fetchone(),
            (3, 2, 1, 1),
        )

    def test_command_timeout(self):
        t = [1000]
        cfg = demo()
        cfg["mode"] = "active"
        cfg["devices"]["meter"]["write"] = ["switch"]
        b = Bridge(cfg, clock=lambda: t[0])
        self.addCleanup(b.close)
        b.ingest("st", "meter", "switch", "on", 1000, "a")
        with self.assertRaises(ValueError):
            b.command("ha", "meter", "switch", "off", "c")
        b.last_edge = 1000
        self.assertEqual(b.command("ha", "meter", "switch", "off", "c"), "pending")
        b.take("st")
        t[0] += 32
        b.clean()
        self.assertEqual(b.report()["counts"], {"timeout": 1})
        self.assertEqual(b.take("st"), [])


class Loopback(unittest.IsolatedAsyncioTestCase):
    async def test_shadow_refuses_shared_broker(self):
        cfg = demo()
        cfg["mqtt"]["port"] = 1883
        b = Bridge(cfg)
        self.addCleanup(b.close)
        with self.assertRaises(ValueError):
            HomeMQTT(b)

    async def test_native_ha_read_and_write(self):
        called = []
        ready = asyncio.Event()
        done = asyncio.Event()
        cfg = demo()
        cfg["mode"] = "active"
        cfg["devices"]["lamp"]["write"] = ["level"]

        def state(raw):
            return {
                "entity_id": "light.study",
                "state": "on",
                "attributes": {"brightness": raw},
                "last_updated": datetime.now(UTC).isoformat(),
            }

        async def handler(req):
            ws = web.WebSocketResponse()
            await ws.prepare(req)
            await ws.send_json({"type": "auth_required"})
            auth = await ws.receive_json()
            assert auth["access_token"] == "test-loopback"
            await ws.send_json({"type": "auth_ok"})
            async for msg in ws:
                body = json.loads(msg.data)
                call = body["type"]
                result = None
                if call == "get_states":
                    result = [state(102)]
                if call == "config/entity_registry/list":
                    result = [{"entity_id": "light.study", "unique_id": "native"}]
                await ws.send_json(
                    {"id": body["id"], "type": "result", "success": True, "result": result}
                )
                if call == "get_states":
                    ready.set()
                if call == "call_service":
                    called.append(body)
                    await ws.send_json(
                        {
                            "type": "event",
                            "id": 1,
                            "event": {"data": {"new_state": state(153)}},
                        }
                    )
                    done.set()
            return ws

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "token"
            path.write_text("test-loopback")
            app = web.Application()
            app.router.add_get("/api/websocket", handler)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            port = runner.addresses[0][1]
            cfg["ha"] = {"url": f"ws://127.0.0.1:{port}/api/websocket", "token_file": str(path)}
            b = Bridge(cfg)
            native = HomeAssistant(b, Endpoint(b))
            task = asyncio.create_task(native.run())
            try:
                async with asyncio.timeout(5):
                    await ready.wait()
                    while not b.get("lamp", "level"):
                        await asyncio.sleep(0.01)
                    self.assertEqual(b.get("lamp", "level")["value"], 40)
                    self.assertEqual(b.command("st", "lamp", "level", 60, "c"), "pending")
                    await done.wait()
                    while b.report()["counts"] != {"observed": 1}:
                        await asyncio.sleep(0.01)
                self.assertEqual(len(called), 1)
                self.assertEqual(
                    called[0]["service_data"],
                    {"entity_id": "light.study", "brightness_pct": 60},
                )
                self.assertEqual(b.get("lamp", "level")["value"], 60)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                await runner.cleanup()
                b.close()
