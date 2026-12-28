"""Edge-initiated local TLS channel. The server never proxies arbitrary service calls."""

import asyncio
import json
import os
import secrets
import ssl
import time
from pathlib import Path

from aiohttp import web

from .adapters.edgepack import manifest
from .core import Bridge


class Endpoint:
    def __init__(self, core, publish=None):
        self.core = core
        self.publish = publish
        self.until = core.cfg.get("enroll_until", 0)
        key = core.db.execute("select v from meta where k='edge_key'").fetchone()
        self.key = key[0] if key else None
        self.events = []

    def packet(self, peer, bearer, body):
        b = self.core
        now = b.clock()
        if peer != b.cfg["hub"] or not isinstance(body, dict):
            raise PermissionError()
        op = body.get("op")
        if op == "enroll":
            if (
                self.key
                or bearer != "Bearer enroll"
                or body.get("instance") != b.cfg["instance"]
                or not 0 < self.until - now <= 1800
            ):
                raise PermissionError()
            key = secrets.token_urlsafe(32)
            with b.db:
                b.db.execute("insert into meta values('edge_key',?)", (key,))
            self.key = key
            return {"key": key}
        if (
            not self.key
            or not bearer.isascii()
            or not secrets.compare_digest(bearer, "Bearer " + self.key)
        ):
            raise PermissionError()
        b.last_edge = now
        if op == "sync":
            rows = {
                i: {k: obs["value"] for k, obs in row.items() if obs and obs["fresh"]}
                for i, row in b.dump("ha").items()
            }
            events, self.events = self.events, []
            return {
                "rows": rows,
                "mirrors": manifest(b.cfg),
                "actions": b.take("st"),
                "events": [e for e in events if 0 <= now - e["at"] <= 15],
            }
        i, k, v = body["id"], body["key"], body["value"]
        if not all(type(body[x]) == int and 0 < body[x] < 2**53 for x in ("boot", "seq", "at")):
            raise ValueError("sequence")
        if abs(now - body["at"]) > 45:
            raise ValueError("clock skew")
        token = f"edge:{body['boot']}:{body['seq']}"
        if op == "sample":
            d = b.devices[i]
            result = b.ingest(
                "st",
                i,
                k,
                v,
                body["at"],
                token,
                d.get("units", {}).get(k),
                "edge_event",
            )
            if result in ("accepted", "event") and k in ("switch", "energy", "power"):
                from .audit import evidence

                evidence(b, i, k, b.get(i, k)["value"], body["at"])
            if result in ("accepted", "event") and self.publish:
                self.publish(i, k, v)
        elif op == "command":
            if not b.ha_online:
                raise ValueError("HA disconnected")
            if now - body["at"] > 10:
                raise ValueError("expired command")
            try:
                result = (
                    b.color("st", i, v, token) if k == "hs" else b.command("st", i, k, v, token)
                )
            except ValueError:
                b.denied += 1
                raise
        else:
            raise ValueError("unknown operation")
        return {"seq": body["seq"], "result": result}

    async def handle(self, request):
        if request.remote != self.core.cfg["hub"]:
            raise web.HTTPForbidden()
        try:
            result = self.packet(
                request.remote,
                request.headers.get("Authorization", ""),
                await request.json(),
            )
            return web.json_response(result, headers={"Cache-Control": "no-store"})
        except PermissionError:
            raise web.HTTPForbidden() from None
        except (ValueError, TypeError, KeyError, OverflowError):
            raise web.HTTPBadRequest() from None


def serve(path):
    os.umask(0o077)
    cfg = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if cfg.get("mode") not in ("active", "shadow"):
        raise ValueError("select shadow or active")
    if cfg.get("expires") and time.time() >= cfg["expires"]:
        return
    storage = Path(cfg["data"])
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(storage / "server.crt", storage / "server.key")
    bridge = Bridge(cfg, storage / "bridge.sqlite")
    if cfg.get("source_poll") and cfg.get("snapshot"):
        raise ValueError("select one source of confirmations")
    if cfg.get("ha_snapshot") and (cfg["mode"] != "shadow" or cfg.get("ha")):
        raise ValueError("HA replay requires a separate read-only installation")
    from .monitor import Monitor, diagnostics

    monitor = Monitor(bridge)
    edge = Endpoint(bridge)
    app = web.Application(client_max_size=4096)
    app.router.add_post("/edge", edge.handle)

    async def resources(app):
        broker = None
        tasks = []
        if cfg.get("source_poll"):
            from .adapters.setup import poll

            tasks.append(asyncio.create_task(poll(bridge)))
        if cfg.get("mqtt"):
            from .adapters.mqtt import HomeMQTT

            broker = HomeMQTT(bridge)
            edge.publish = broker.publish
            broker.start()
        if cfg.get("ha"):
            from .adapters.ha import HomeAssistant

            tasks.append(asyncio.create_task(HomeAssistant(bridge, edge).run()))

        async def maintain():
            previous = None
            imported = None
            while True:
                bridge.clean()
                if cfg.get("expires") and bridge.clock() >= cfg["expires"]:
                    raise web.GracefulExit()
                if cfg.get("snapshot"):
                    from .adapters.setup import load_snapshot, restore

                    try:
                        path = Path(cfg["snapshot"])
                        modified = path.stat().st_mtime_ns
                        if modified != previous:
                            restore(
                                bridge, load_snapshot(path, cfg["instance"], bridge.clock())
                            )
                            previous = modified
                    except (OSError, ValueError, TypeError, KeyError):
                        bridge.denied += 1
                if broker:
                    broker.tick()
                if cfg.get("ha_snapshot"):
                    from .adapters.ha import replay

                    try:
                        file = Path(cfg["ha_snapshot"])
                        updated = file.stat().st_mtime_ns
                        if updated != imported:
                            replay(bridge, json.loads(file.read_text()))
                            imported = updated
                        elif bridge.clock() - file.stat().st_mtime > 180:
                            bridge.ha_online = False
                    except (OSError, KeyError, TypeError, ValueError):
                        bridge.ha_online = False
                        bridge.denied += 1
                    if not bridge.ha_online:
                        for i, d in bridge.devices.items():
                            if d["origin"] == "ha":
                                bridge.unavailable.update((i, k) for k in d["traits"])
                monitor.record()
                status = diagnostics(bridge)
                status["mqtt"] = bool(broker and broker.connected)
                tmp = storage / "health.new"
                tmp.write_text(json.dumps(status))
                tmp.replace(storage / "health.json")
                if os.getenv("CAPBRIDGE_REPORT_DIR"):
                    folder = Path(os.environ["CAPBRIDGE_REPORT_DIR"])
                    try:
                        report = folder / "bridge.new"
                        report.write_text(json.dumps(status))
                        report.chmod(0o640)
                        report.replace(folder / "bridge.json")
                    except OSError:
                        bridge.denied += 1
                await asyncio.sleep(5)

        loop = asyncio.get_running_loop()

        def stop_on_failure(task):
            if not task.cancelled() and task.exception() is not None:
                loop.call_soon(_fail)

        def _fail():
            raise web.GracefulExit()

        tasks.append(asyncio.create_task(maintain()))
        for task in tasks:
            task.add_done_callback(stop_on_failure)
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if broker:
                broker.stop()
            bridge.close()

    app.cleanup_ctx.append(resources)
    web.run_app(
        app,
        host=cfg["listen"],
        port=cfg["port"],
        ssl_context=ctx,
        access_log=None,
        keepalive_timeout=5,
        shutdown_timeout=4,
        print=None,
    )
