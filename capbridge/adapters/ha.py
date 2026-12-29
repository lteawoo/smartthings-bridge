"""Read HA's native registry and subscribe only to selected entity state updates."""

import asyncio
import secrets
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import aiohttp

from ..model import TRAITS


def detect(entity):
    name = entity["entity_id"]
    domain = name.split(".", 1)[0]
    kind = entity.get("device_class") or entity.get("original_device_class")
    if domain == "binary_sensor" and kind == "power" and entity.get("platform") == "mqtt":
        return ["switch"]
    if domain in ("sensor", "binary_sensor"):
        tag = {
            "door": "contact",
            "window": "contact",
            "opening": "contact",
            "occupancy": "motion",
        }.get(kind, kind)
        if (domain == "binary_sensor") != (tag in ("contact", "motion")):
            return []
        return (
            [tag]
            if tag
            in (
                "temperature",
                "humidity",
                "power",
                "energy",
                "battery",
                "contact",
                "motion",
            )
            else []
        )
    if domain == "switch":
        return ["switch"]
    if domain == "light":
        modes = set((entity.get("capabilities") or {}).get("supported_color_modes") or [])
        return (
            ["switch"]
            + (["level"] if modes - {"onoff", "unknown"} else [])
            + (["kelvin"] if "color_temp" in modes else [])
            + (["hue", "saturation"] if modes & {"xy", "hs", "rgb", "rgbw", "rgbww"} else [])
        )
    if domain == "cover":
        return ["shade"] + (["position"] if (entity.get("supported_features") or 0) & 4 else [])
    if domain == "event" and kind == "button":
        return ["button"]
    return []


def inventory(registry):
    """One entry per device or component. Ambiguous bindings require explicit selection."""
    groups = {}
    for e in registry:
        did = e.get("device_id")
        if (
            not did
            or e.get("disabled_by")
            or e.get("entity_category") == "config"
            or str(e.get("unique_id", "")).startswith("capbridge_")
            or e["entity_id"].split(".")[-1].startswith("capbridge_")
        ):
            continue
        for feature in detect(e):
            handles = groups.setdefault(did, {}).setdefault(feature, [])
            if e["entity_id"] not in handles:
                handles.append(e["entity_id"])
    for features in groups.values():
        # A single outlet can expose both switch control and relay feedback.
        # Multiple channels must go through explicit binding review.
        handles = features.get("switch", [])
        if len(handles) == 2:
            primary = [handle for handle in handles if handle.startswith("switch.")]
            if len(primary) == 1 and any(h.startswith("binary_sensor.") for h in handles):
                features["switch"] = primary
    return groups


def ha_value(k, state):
    raw = state["state"]
    a = state.get("attributes", {})
    if raw in ("unknown", "unavailable", None):
        return None, None
    if k == "level":
        return (
            (round(a["brightness"] * 100 / 255), "%")
            if a.get("brightness") is not None
            else (None, None)
        )
    if k in ("hue", "saturation"):
        hs = a.get("hs_color")
        if not hs:
            return None, None
        return (round(hs[0] / 3.6, 4) if k == "hue" else hs[1]), "%"
    if k == "kelvin":
        return a.get("color_temp_kelvin"), "K"
    if k == "position":
        return a.get("current_position"), "%"
    if k == "button":
        event = a.get("event_type")
        return {
            "single": "pushed",
            "press": "pushed",
            "long": "held",
            "double_press": "double",
        }.get(event, event), None
    if k in ("contact", "motion") and raw in ("on", "off"):
        return TRAITS[k].choices[int(raw == "off")], None
    if TRAITS[k].bounds:
        return float(raw), a.get("unit_of_measurement", "").replace("°", "")
    return raw, None


def service(device, key, value):
    target = device["entities"]["hue" if key == "hs" else key]
    domain = target.split(".")[0]
    data = {"entity_id": target}
    if key == "switch" and domain in ("light", "switch"):
        name = "turn_" + value
    elif domain == "light" and key == "hs":
        name = "turn_on"
        data["hs_color"] = [round(value[0] * 3.6, 4), value[1]]
    elif domain == "light" and key in ("level", "kelvin"):
        name = "turn_on"
        data["brightness_pct" if key == "level" else "color_temp_kelvin"] = value
    elif domain == "cover" and key == "shade":
        name = {"open": "open_cover", "close": "close_cover", "pause": "stop_cover"}[value]
    elif domain == "cover" and key == "position":
        name = "set_cover_position"
        data["position"] = value
    else:
        raise ValueError("unsupported service")
    return {"type": "call_service", "domain": domain, "service": name, "service_data": data}


def replay(b, doc):
    """Restricted read-only import of selected native HA readings for an isolated trial."""
    if (
        b.cfg.get("mode") != "shadow"
        or doc["instance"] != b.cfg["instance"]
        or not 0 <= b.clock() - doc["created"] <= 180
    ):
        raise ValueError("invalid HA capture")
    readings = {v["entity_id"]: v for v in doc["states"]}
    for i, d in b.devices.items():
        if d["origin"] != "ha":
            continue
        for k, entity in d["entities"].items():
            b.unavailable.add((i, k))
            if k == "button" or entity not in readings:
                continue
            row = readings[entity]
            v, unit = ha_value(k, row)
            if v is None:
                continue
            checked = doc["created"] if TRAITS[k].kind in ("state", "setting") else None
            b.ingest("ha", i, k, v, row["at"], secrets.token_hex(16), unit, "snapshot", checked)
    b.ha_online = True


class HomeAssistant:
    def __init__(self, b, edge):
        self.b, self.edge = b, edge
        self.cfg = b.cfg["ha"]
        self.b.ha_online = False
        url = urlparse(self.cfg["url"])
        if url.scheme != "wss" and not (
            url.scheme == "ws" and url.hostname in ("127.0.0.1", "localhost", "::1")
        ):
            raise ValueError("remote HA needs wss")
        self.bound = {}
        self.refresh()

    def enroll(self, registry):
        from collections import Counter
        from copy import deepcopy

        from ..extensions import reconcile

        if self.cfg.get("auto_discover") is not True:
            return
        match = self.b.cfg.get("extensions", {}).get("discovery", {})
        if not match.get("labels") or not match.get("traits"):
            raise ValueError("automatic sharing needs explicit labels and traits")
        cfg = deepcopy(self.b.cfg)
        report = reconcile(cfg, registry)
        additions = {
            i: cfg["devices"][i]
            for i, status in report.items()
            if status == "reuse" and i not in self.b.devices
        }
        for i in list(additions):
            if set(additions[i]["traits"]) != set(match["traits"]):
                report[i] = "review-traits"
                del additions[i]
        self.b.register_mirrors(additions)
        self.b.discovery_summary = dict(Counter(report.values()))
        self.paused = {
            i
            for i, status in report.items()
            if status.startswith("review-") and self.b.devices.get(i, {}).get("managed")
        }
        for i in self.paused:
            self.b.unavailable.update((i, k) for k in self.b.devices[i]["traits"])
        self.refresh()

    def refresh(self):
        self.bound = {}
        for i, d in self.b.devices.items():
            if d["origin"] == "ha" and i not in getattr(self, "paused", set()):
                for k, e in d["entities"].items():
                    self.bound.setdefault(e, []).append((i, k))

    def update(self, state, initial=False):
        for i, k in self.bound.get(state.get("entity_id"), []):
            if k == "button" and initial:
                continue
            try:
                v, u = ha_value(k, state)
                if v is None:
                    self.b.unavailable.add((i, k))
                    continue
                ts = state.get("last_updated") or state["last_changed"]
                at = datetime.fromisoformat(ts).timestamp()
                checked = (
                    self.b.clock()
                    if initial and TRAITS[k].kind in ("state", "setting")
                    else None
                )
                token = secrets.token_hex(16) if initial else f"{i}/{k}/{ts}"
                result = self.b.ingest(
                    "ha", i, k, v, at, token, u, "snapshot" if initial else "source", checked
                )
                if result == "event":
                    self.edge.events.append({"id": i, "key": k, "value": v, "at": at})
                    self.edge.events = self.edge.events[-100:]
            except (ValueError, TypeError, OverflowError, KeyError):
                self.b.unavailable.add((i, k))

    async def session(self, ws):
        if (await ws.receive_json(timeout=8)).get("type") != "auth_required":
            raise ConnectionError()
        token = Path(self.cfg["token_file"]).read_text().strip()
        await ws.send_json({"type": "auth", "access_token": token})
        if (await ws.receive_json(timeout=8)).get("type") != "auth_ok":
            raise ConnectionError()
        seq = 0

        async def send(obj):
            nonlocal seq
            seq += 1
            await ws.send_json(dict(obj, id=seq))
            return seq

        await send({"type": "subscribe_events", "event_type": "state_changed"})
        auto = self.cfg.get("auto_discover") is True
        pending = {}
        parts = {}

        async def request_inventory():
            parts.clear()
            for kind in ("device", "area", "entity"):
                pending[await send({"type": "config/" + kind + "_registry/list"})] = kind

        if auto:
            await request_inventory()
            reg = snap = -1
        else:
            reg = await send({"type": "config/entity_registry/list"})
            snap = await send({"type": "get_states"})
        controls = {}
        verified = False
        ready = False
        backlog = []
        next_sync = self.b.clock() + 120
        while not ws.closed:
            if verified and ready:
                batch = self.b.take("ha")
                groups = {}
                for a in batch:
                    tag = "hs" if a["key"] in ("hue", "saturation") else a["key"]
                    groups.setdefault((a["id"], tag), []).append(a)
                for (i, k), group in groups.items():
                    v = group[0]["value"]
                    if k == "hs":
                        pair = {x["key"]: x["value"] for x in group}
                        v = [
                            pair.get(z, (self.b.get(i, z) or {}).get("value"))
                            for z in ("hue", "saturation")
                        ]
                        if None in v:
                            continue
                    call = service(self.b.devices[i], k, v)
                    controls[await send(call)] = [a["token"] for a in group]
            if self.b.clock() >= next_sync:
                if auto:
                    if pending or not ready:
                        raise ConnectionError("registry sync timeout")
                    ready = False
                    await request_inventory()
                else:
                    snap = await send({"type": "get_states"})
                next_sync = self.b.clock() + 120
            try:
                message = await ws.receive_json(timeout=0.5)
            except TimeoutError:
                continue
            idx = message.get("id")
            if message.get("type") == "event":
                event = message["event"]["data"]
                state = event.get("new_state") or {
                    "entity_id": event["entity_id"],
                    "state": "unavailable",
                }
                if verified and ready:
                    self.update(state)
                elif state["entity_id"] in self.bound:
                    if len(backlog) >= 512:
                        raise ConnectionError("initial registry slow")
                    backlog.append(state)
            elif idx in controls:
                request = controls.pop(idx)
                if not message.get("success"):
                    with self.b.db:
                        self.b.db.executemany(
                            "update requests set status='failed' where token=? and status='sent'",
                            [(t,) for t in request],
                        )
            elif not message.get("success"):
                raise ConnectionError()
            elif idx in pending:
                parts[pending.pop(idx)] = message["result"]
                if pending:
                    continue
                self.enroll(
                    {
                        "devices": parts["device"],
                        "entities": parts["entity"],
                        "areas": [
                            {"id": a["area_id"], "name": a["name"]} for a in parts["area"]
                        ],
                    }
                )
                message = {"result": parts["entity"]}
                reg = idx
                snap = await send({"type": "get_states"})
            if idx == reg:
                registry = {e["entity_id"]: e for e in message["result"]}
                for ent, items in self.bound.items():
                    row = registry.get(ent, {})
                    if str(row.get("unique_id", "")).startswith("capbridge_"):
                        raise ValueError("reflected entity")
                    for i, k in items:
                        expected = self.b.devices[i].get("ha_device")
                        if expected and row.get("device_id") != expected:
                            raise ValueError("source identity changed")
                verified = True
            elif idx == snap:
                if not verified:
                    raise ConnectionError("registry not available")
                for state in message["result"]:
                    self.update(state, True)
                for state in backlog:
                    self.update(state)
                backlog.clear()
                ready = True
                self.b.ha_online = True

    async def run(self):
        delay = 1
        async with aiohttp.ClientSession() as session:
            while True:
                try:
                    async with session.ws_connect(
                        self.cfg["url"], heartbeat=15, max_msg_size=32 * 1024 * 1024
                    ) as ws:
                        await self.session(ws)
                except (
                    ConnectionError,
                    aiohttp.ClientError,
                    OSError,
                    ValueError,
                    TypeError,
                    KeyError,
                ):
                    pass
                self.b.ha_online = False
                for items in self.bound.values():
                    self.b.unavailable.update(items)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 20)
