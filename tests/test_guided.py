import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import AioHTTPTestCase, TestClient, TestServer

from capbridge.dashboard import application
from capbridge.guided import Setup, sample, write
from capbridge.provision import initialize

ENDPOINT = "/api/v1/setup"


class GuidedTests(AioHTTPTestCase):
    async def get_application(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "example"
        initialize(root, "127.0.0.1", "127.0.0.1", "demo")
        self.store = Setup(root / "config.json", root / "inventory.json")
        sample(self.store.source)
        self.original = self.store.path.read_bytes()
        return application(None, setup=self.store)

    async def state(self):
        result = await self.client.get(ENDPOINT)
        self.assertEqual(result.status, 200)
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        return await result.json()

    async def submit(self, state, action, devices, expected=200):
        result = await self.client.post(
            ENDPOINT,
            headers={
                "Origin": str(self.client.make_url("/")).rstrip("/"),
                "X-Setup-Token": state["token"],
            },
            json={"action": action, "revision": state["revision"], "devices": devices},
        )
        self.assertEqual(result.status, expected)
        return await result.json()

    async def test_opt_in_and_request_guard(self):
        async with TestClient(TestServer(application(None))) as demo:
            self.assertEqual(await (await demo.get(ENDPOINT)).json(), {"enabled": False})
            self.assertEqual((await demo.post(ENDPOINT)).status, 405)
        state = await self.state()
        origin = str(self.client.make_url("/")).rstrip("/")
        token = state["token"]
        for headers in [
            {"Origin": origin},
            {"X-Setup-Token": token},
            {"Origin": origin, "X-Setup-Token": "wrong"},
            {"Origin": "https://example.invalid", "X-Setup-Token": token},
            {"Origin": origin, "X-Setup-Token": token, "Host": "example.invalid"},
        ]:
            self.assertEqual(
                (await self.client.post(ENDPOINT, headers=headers, json={})).status, 403
            )
        headers = {"Origin": origin, "X-Setup-Token": token}
        self.assertEqual(
            (await self.client.post(ENDPOINT, headers=headers, data="{}")).status, 400
        )
        self.assertEqual(self.store.path.read_bytes(), self.original)

    async def test_review_apply_restore(self):
        state = await self.state()
        self.assertFalse(state["can_restore"])
        self.assertEqual(len(state["devices"]), 4)
        for private in ("sensor.study", "20000000-", "127.0.0.1", str(self.store.path.parent)):
            self.assertNotIn(private, json.dumps(state))
        selection = [{"id": d["id"], "fields": d["fields"]} for d in state["devices"]]
        await self.submit(state, "apply", selection, 409)
        await self.submit(state, "review", selection)
        self.assertEqual(self.store.path.read_bytes(), self.original)
        await self.submit(state, "apply", selection[:1], 409)
        after = await self.submit(state, "apply", selection)
        self.assertTrue(after["can_restore"])
        self.assertTrue(all(d["selected"] for d in after["devices"]))
        cfg = json.loads(self.store.path.read_bytes())
        self.assertTrue(
            all(d["protected"] and not d.get("write") for d in cfg["devices"].values())
        )
        self.assertFalse(self.store.lock.exists())
        await self.submit(state, "apply", selection, 409)
        await self.submit(after, "review", selection, 400)
        self.store.source.unlink()
        restored = await self.submit(await self.state(), "restore", [])
        self.assertFalse(restored["can_restore"])
        self.assertFalse(self.store.backup.exists())
        self.assertEqual(self.store.path.read_bytes(), self.original)

    async def test_partial_failure_keeps_previous_restore_and_permissions(self):
        cfg = json.loads(self.original)
        cfg["devices"]["existing"] = {
            "origin": "ha",
            "name": "Existing device",
            "traits": ["switch"],
            "write": ["switch"],
            "entities": {"switch": "switch.existing"},
        }
        self.store.path.write_text(json.dumps(cfg), encoding="utf-8")
        state = await self.state()
        rows = [
            {"id": d["id"], "fields": d["fields"]}
            for d in state["devices"]
            if d["origin"] == "st"
        ]
        await self.submit(state, "review", rows[:1])
        state = await self.submit(state, "apply", rows[:1])
        saved = self.store.path.read_bytes()
        self.assertEqual(json.loads(saved)["devices"]["existing"], cfg["devices"]["existing"])
        backup = self.store.backup.read_bytes()
        await self.submit(state, "review", rows[1:])

        def reject_config(path, raw):
            if path == self.store.path:
                raise PermissionError()
            write(path, raw)

        with patch("capbridge.guided.write", side_effect=reject_config):
            await self.submit(state, "apply", rows[1:], 400)
        self.assertEqual(self.store.path.read_bytes(), saved)
        self.assertEqual(self.store.backup.read_bytes(), backup)
        await self.submit(state, "restore", [])
        self.assertEqual(json.loads(self.store.path.read_bytes()), cfg)

    async def test_invalid_and_stale(self):
        state = await self.state()
        sensor = next(d for d in state["devices"] if "humidity" in d["fields"])
        row = {"id": sensor["id"], "fields": ["humidity"]}
        for changes in [
            [],
            [row, row],
            [row | {"write": ["switch"]}],
            [row | {"fields": ["switch"]}],
            [row | {"fields": []}],
        ]:
            await self.submit(state, "review", changes, 400)
        await self.submit(state, "review", [row])
        self.store.lock.touch()
        await self.submit(state, "apply", [row], 409)
        self.store.lock.unlink()
        self.store.source.write_bytes(self.store.source.read_bytes() + b" ")
        await self.submit(state, "apply", [row], 409)
        self.assertEqual(self.store.path.read_bytes(), self.original)
        updated = await self.state()
        await self.submit(updated, "review", [row])
        saved = await self.submit(updated, "apply", [row])
        device = next(iter(json.loads(self.store.path.read_bytes())["devices"].values()))
        self.assertEqual(device["entities"], {"humidity": "sensor.study_humidity"})
        self.store.path.write_bytes(self.store.path.read_bytes() + b" ")
        await self.submit(saved, "restore", [], 409)
        self.assertFalse((await self.state())["can_restore"])
