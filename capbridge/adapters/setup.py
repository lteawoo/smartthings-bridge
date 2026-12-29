"""Inventory processing and optional timestamp-preserving, read-only ST snapshots."""

import json
import os
import tempfile
import time
from datetime import datetime
from pathlib import Path

from ..model import validate, value_of
from .rules import cli
from .smartthings import TRAITS


def scan(rows):
    for row in rows:
        if row["type"] not in (
            "VIPER",
            "ZIGBEE",
            "ZWAVE",
            "MATTER",
            "OCF",
            "ENDPOINT_APP",
            "DTH",
        ):
            continue
        for comp in row["components"]:
            caps = {c["id"] for c in comp["capabilities"]}
            features = [k for k, t in TRAITS.items() if t.capability in caps]
            if features:
                yield {
                    "name": row.get("label", row["name"]),
                    "device": row["deviceId"],
                    "component": comp["id"],
                    "origin": "st",
                    "traits": features,
                }


def snapshot(cfg, exe):
    result = {}
    started = time.time()
    seen = {}
    for i, d in validate(cfg).items():
        if d["origin"] != "st":
            continue
        uid = d["device"]
        if uid not in seen:
            if cli(exe, ["devices:health", uid]).get("state") != "ONLINE":
                continue
            seen[uid] = cli(exe, ["devices:status", uid])["components"]
        comp = seen[uid][d.get("component", "main")]
        result[i] = {}
        for k in d["traits"]:
            f = TRAITS[k]
            if f.kind == "event":
                continue
            reading = comp.get(f.capability, {}).get(f.attribute) or {}
            if not reading.get("timestamp") or reading.get("value") is None:
                continue
            try:
                at = datetime.fromisoformat(reading["timestamp"]).timestamp()
                v = value_of(k, reading["value"], reading.get("unit"))
            except (TypeError, ValueError, OverflowError):
                continue
            result[i][k] = {"value": v, "at": at}
    return {"instance": cfg["instance"], "created": started, "rows": result}


def write_snapshot(cfg, exe, path):
    p = Path(path)

    data = json.dumps(snapshot(cfg, exe))
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=p.parent, mode="w", delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
        os.replace(tmp, p)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def load_snapshot(path, instance, now):
    doc = json.loads(Path(path).read_text())
    if (
        not isinstance(doc, dict)
        or doc.get("instance") != instance
        or not isinstance(doc.get("rows"), dict)
        or type(doc.get("created")) not in (int, float)
        or not 0 < doc["created"] <= now + 10
        or doc["created"] < now - 300
    ):
        raise ValueError("expired or invalid snapshot")
    for row in doc["rows"].values():
        if not isinstance(row, dict) or not all(isinstance(v, dict) for v in row.values()):
            raise ValueError("invalid measurements")
    return doc


def _snapshot_items(bridge, rows, now):
    for i, row in rows.items():
        device = bridge.devices.get(i)
        if not device or device["origin"] != "st" or not isinstance(row, dict):
            raise ValueError("unmapped snapshot")
        for k, item in row.items():
            if k not in device["traits"] or TRAITS[k].kind == "event":
                raise ValueError("unknown or non-persistent field")
            if not isinstance(item, dict) or set(item) not in (
                {"at", "value"},
                {"at", "value", "unit"},
            ):
                raise ValueError("invalid measurement")
            stamp = item["at"]
            if type(stamp) not in (int, float) or not 0 < stamp <= now + 10:
                raise ValueError("invalid measurement time")
            unit = item.get("unit")
            if TRAITS[k].choices and unit not in (None, ""):
                raise ValueError("invalid state unit")
            try:
                value = value_of(k, item["value"], unit)
            except OverflowError as exc:
                raise ValueError("invalid measurement") from exc
            yield i, k, stamp, value


def restore(bridge, doc):
    if (
        not isinstance(doc, dict)
        or doc.get("instance") != bridge.cfg["instance"]
        or not isinstance(doc.get("rows"), dict)
        or set(doc) - {"instance", "created", "rows"}
    ):
        raise ValueError("invalid snapshot")
    created = doc.get("created")
    now = bridge.clock()
    if "created" in doc:
        if (
            type(created) not in (int, float)
            or not 0 < created <= now + 10
            or created < now - 300
        ):
            raise ValueError("expired or invalid snapshot")
        if bridge.last_check is not None and created <= bridge.last_check:
            return
    # ingest commits each reading. Check the entire file before refreshing any state.
    items = list(_snapshot_items(bridge, doc["rows"], now))
    for i, k, stamp, value in items:
        checked = created if TRAITS[k].kind in ("state", "setting") else None
        result = bridge.ingest(
            "st",
            i,
            k,
            value,
            stamp,
            f"snapshot:{bridge.run}:{i}:{k}:{stamp}:{checked}",
            stamp="source",
            checked=checked,
        )
        if result == "duplicate" and created is not None and (i, k) in bridge.unavailable:
            # A complete poll may confirm the same measurement after an omission.
            # Keep its original timestamp and lifetime.
            old = bridge.get(i, k)
            if old and old["at"] == stamp and old["value"] == value:
                bridge.unavailable.discard((i, k))
    if created is not None:
        # Only timestamped snapshots represent a complete source poll. The
        # receiver may have accepted a newer hub report during collection.
        for i, device in bridge.devices.items():
            if device["origin"] != "st":
                continue
            for k in device["traits"]:
                if TRAITS[k].kind == "event" or k in doc["rows"].get(i, {}):
                    continue
                old = bridge.get(i, k)
                if old and not (old["stamp"] == "edge_event" and old["received"] > created):
                    bridge.unavailable.add((i, k))
        bridge.last_check = created


async def poll(bridge):
    """Read the selected source using a local authenticated CLI, never through the hub."""
    import asyncio
    import subprocess

    options = bridge.cfg["source_poll"]
    interval = max(60, min(240, int(options.get("interval", 120))))
    while True:
        try:
            doc = await asyncio.to_thread(
                snapshot, bridge.cfg, options.get("cli", "smartthings")
            )
            restore(bridge, doc)
        except (
            OSError,
            ValueError,
            TypeError,
            RuntimeError,
            KeyError,
            subprocess.TimeoutExpired,
        ):
            bridge.check_errors += 1
        await asyncio.sleep(interval)


def probe(cfg, exe):
    """Check real noninteractive access without emitting account details or readings."""
    import subprocess

    required = {
        (i, k)
        for i, d in validate(cfg).items()
        if d["origin"] == "st"
        for k in d["traits"]
        if TRAITS[k].kind != "event"
    }
    if not required:
        raise ValueError("select source traits first")
    try:
        doc = snapshot(cfg, exe)
    except (OSError, RuntimeError, KeyError, ValueError, TypeError, subprocess.TimeoutExpired):
        return {"complete": False, "issue": "source-access"}
    received = {(i, k) for i, row in doc["rows"].items() for k in row}
    stale = sum(
        time.time() - item["at"] > 300
        for row in doc["rows"].values()
        for k, item in row.items()
        if TRAITS[k].kind in ("sample", "counter")
    )
    return {
        "complete": required <= received,
        "required": len(required),
        "missing": len(required - received),
        "measurements_over_300s": stale,
    }


def input_definition():
    # Install under your own SmartThings namespace for typed inputs.
    commands = {}
    for key, kind in (("receiveNumber", "number"), ("receiveText", "string")):
        commands[key] = {
            "name": key,
            "arguments": [
                {"name": "feature", "optional": False, "schema": {"type": "string"}},
                {"name": "reading", "optional": False, "schema": {"type": kind}},
            ],
        }
    return {"name": "Bridge Input", "attributes": {}, "commands": commands}
