"""Compile ST attribute events. Sync only rules in the installation's local journal."""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from uuid import UUID

from ..model import validate
from .edgepack import inputs
from .smartthings import TRAITS


def capabilities(device, component="main"):
    return {
        c["id"] for x in device["components"] if x["id"] == component for c in x["capabilities"]
    }


def operand(device, component, f, trigger=True):
    data = {
        "devices": [device],
        "component": component,
        "capability": f.capability,
        "attribute": f.attribute,
    }
    if trigger:
        data["trigger"] = "Always"
    return {"device": data}


def action(device, component, cap, cmd, *args):
    return {
        "command": {
            "devices": [device],
            "commands": [
                {
                    "component": component,
                    "capability": cap,
                    "command": cmd,
                    "arguments": list(args),
                }
            ],
        }
    }


def condition(test, left, right, then):
    return {"if": {test: {"left": left, "right": right}, "then": [then]}}


def plans(cfg, inventory, driver, *, control=False):
    devices = validate(cfg)
    prefix = "capbridge-" + cfg["instance"]
    peers = {d["deviceId"]: d for d in inventory}

    def find(role):
        matches = [
            v
            for v in inventory
            if v.get("type") == "LAN"
            and v.get("lan", {}).get("driverId") == driver
            and v.get("deviceNetworkId", v.get("lan", {}).get("networkId"))
            == prefix + "-" + role
        ]
        if len(matches) != 1:
            # Some API versions expose the profile name instead of the network id.
            matches = [
                v
                for v in inventory
                if v.get("type") == "LAN"
                and v.get("lan", {}).get("driverId") == driver
                and v.get("name") == prefix + "-" + role
            ]
        if len(matches) != 1:
            raise ValueError("expected exactly one paired bridge " + role)
        return matches[0]

    if not inputs(cfg):
        return []
    sink = find("input")
    result = []
    custom = cfg.get("input_cap")
    for alias, slot in inputs(cfg).items():
        d = devices[alias]
        component = d.get("component", "main")
        source = d["device"]
        original = peers[source]
        target = sink["deviceId"]
        if (
            UUID(source) == UUID(target)
            or original["locationId"] != sink["locationId"]
            or original.get("lan", {}).get("driverId") == driver
            or original.get("type")
            not in ("VIPER", "ZIGBEE", "ZWAVE", "MATTER", "OCF", "ENDPOINT_APP", "DTH")
        ):
            raise ValueError("source is a mirror, unsupported, or outside the location")
        for k in d["traits"]:
            f = TRAITS[k]
            if f.capability not in capabilities(original, component):
                raise ValueError(f"{alias} lacks {k}")
            if not custom and k != "switch":
                raise ValueError("typed capability required")
            needed = custom or "switch"
            if needed not in capabilities(sink, slot):
                raise ValueError("sink profile mismatch")
            left = operand(source, component, f)
            actions = []
            if f.choices:
                for state in f.choices:
                    send = (
                        action(
                            target,
                            slot,
                            custom,
                            "receiveText",
                            {"string": k},
                            {"string": state},
                        )
                        if custom
                        else action(target, slot, needed, state)
                    )
                    actions.append(condition("equals", left, {"string": state}, send))
            else:
                val = operand(source, component, f, False)
                send = action(target, slot, custom, "receiveNumber", {"string": k}, val)
                actions.append(
                    condition("greaterThanOrEquals", left, {"integer": int(f.bounds[0])}, send)
                )
            result.append({"name": f"{prefix}:in:{alias}:{k}", "actions": actions})
            if not control or cfg.get("mode") != "active" or k not in d.get("write", []):
                continue
            relay = find("relay-" + alias.replace("_", "-"))
            if relay["locationId"] != sink["locationId"] or d.get("protected"):
                raise ValueError("relay mismatch")
            rid = relay["deviceId"]
            trigger = TRAITS["button"] if k in ("switch", "shade") else f
            if trigger.capability not in capabilities(relay):
                raise ValueError("relay capability mismatch")
            event = operand(rid, "main", trigger)
            if trigger.kind == "event":
                actions = [
                    condition(
                        "equals",
                        event,
                        {"string": gesture},
                        action(source, component, f.capability, cmd),
                    )
                    for gesture, cmd in zip(("pushed", "held", "double"), f.commands)
                ]
            else:
                actions = [
                    condition(
                        "greaterThanOrEquals",
                        event,
                        {"integer": int(f.bounds[0])},
                        action(
                            source,
                            component,
                            f.capability,
                            f.commands[0],
                            operand(rid, "main", trigger, False),
                        ),
                    )
                ]
            result.append({"name": f"{prefix}:out:{alias}:{k}", "actions": actions})
    return result


def cli(exe, args, obj=None):
    with tempfile.TemporaryDirectory() as tmp:
        if obj is not None:
            filename = Path(tmp) / "request.json"
            filename.write_text(json.dumps(obj), encoding="utf8")
            args = [*args, "-i", str(filename)]
        flags = [] if args[0] == "rules:delete" else ["-j"]
        r = subprocess.run(
            [exe, *args, *flags],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=40,
            check=False,
        )
        if r.returncode:
            raise RuntimeError("SmartThings operation failed: " + args[0])
        if args[0] == "rules:delete":
            return None
        return json.loads(r.stdout)


def sync(cfg, driver, exe, journal, *, apply=False, control=False, prune=False, remove=False):
    """No adoption or deletion by name. User routines are always outside this journal."""
    loc = cfg["location"]
    path = Path(journal)
    state = json.loads(path.read_text()) if path.exists() else {}
    live = cli(exe, ["rules", "-l", loc])
    wanted = (
        [] if remove else plans(cfg, cli(exe, ["devices", "-l", loc]), driver, control=control)
    )
    report = []

    def save():
        tmp = path.with_name(path.name + ".new")
        tmp.write_text(json.dumps(state))
        os.replace(tmp, path)

    for rule in wanted:
        name = rule["name"]
        matches = [v for v in live if v["name"] == name]
        if len(matches) > 1 or matches and state.get(name, {}).get("id") != matches[0]["id"]:
            raise ValueError("unmanaged rule collision")
        if matches:
            if (
                state[name]["actions"] != rule["actions"]
                or matches[0].get("status") != "Enabled"
            ):
                raise ValueError("binding changed or rule disabled; review before replacing")
            report.append(("keep", name))
            continue
        report.append(("add", name))
        if apply:
            r = cli(exe, ["rules:create", "-l", loc], rule)
            state[name] = {"id": r["id"], "actions": rule["actions"]}
            save()
    for name in set(state) - {r["name"] for r in wanted}:
        if not name.startswith("capbridge-" + cfg["instance"] + ":"):
            raise ValueError("journal belongs to another instance")
        if not remove and ":out:" in name and not control:
            continue
        owned = state[name]
        item = next((r for r in live if r["id"] == owned["id"]), None)
        if item and item["name"] != name:
            raise ValueError("changed rule identity")
        report.append(("remove", name))
        if apply and (prune or remove):
            if item:
                cli(exe, ["rules:delete", owned["id"], "-l", loc])
            del state[name]
            save()
    return report
