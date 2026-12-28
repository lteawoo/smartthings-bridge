"""Reconcile metadata by stable IDs only. Physical controls stay opt-in."""

from .adapters.rules import cli
from .model import validate


def review(cfg, request):
    """Build a human review list only. The UI cannot grant itself control."""
    from .model import TRAITS
    from .monitor import revision

    if request.get("revision") != revision(cfg):
        raise ValueError("outdated device list")
    report = {}
    keys = list(cfg["devices"])
    for row in request["changes"]:
        index = row["index"]
        if type(index) is not int or not 0 <= index < len(keys) or keys[index] in report:
            raise ValueError("invalid selection")
        key = keys[index]
        d = cfg["devices"][key]
        action = row["action"]
        if action not in ("control", "readonly", "exclude") or (
            action == "control"
            and (d.get("protected") or not any(TRAITS[k].commands for k in d["traits"]))
        ):
            raise ValueError("unsupported selection")
        report[key] = action
    return report


def metadata(cfg, driver, devices, rooms):
    options = cfg.get("extensions", {}).get("metadata", {})
    names = options.get("names", False)
    areas = options.get("areas", False)
    by_room = {r["roomId"]: r["name"] for r in rooms if r.get("locationId") == cfg["location"]}
    result = []
    for alias, d in cfg["devices"].items():
        if d["origin"] == "st":
            matches = [
                r
                for r in devices
                if r["deviceId"] == d["device"] and r["locationId"] == cfg["location"]
            ]
            if len(matches) == 1:
                row = matches[0]
                if names:
                    d["name"] = row.get("label") or d["name"]
                if areas and row.get("roomId") in by_room:
                    d["area"] = by_room[row["roomId"]]
            continue
        dni = "capbridge-" + cfg["instance"] + "-mirror-" + alias.replace("_", "-")
        hits = [
            r
            for r in devices
            if r.get("locationId") == cfg["location"]
            and r.get("type") == "LAN"
            and r.get("lan", {}).get("driverId") == driver
            and (r.get("deviceNetworkId") or r["lan"].get("networkId")) == dni
        ]
        if len(hits) != 1:
            continue
        target = hits[0]
        diff = {}
        if names and d["name"] != target.get("label"):
            diff["label"] = d["name"]
        possible = [rid for rid, name in by_room.items() if name == d.get("area")]
        if areas and len(possible) == 1 and possible[0] != target.get("roomId"):
            diff["roomId"] = possible[0]
        if diff:
            result.append((target["deviceId"], diff))
    return result


def sync_metadata(cfg, driver, exe, apply=False):
    if not any(cfg.get("extensions", {}).get("metadata", {}).values()):
        return 0
    changes = metadata(
        cfg, driver, cli(exe, ["devices", "-l", cfg["location"]]), cli(exe, ["locations:rooms"])
    )
    validate(cfg)
    if apply:
        for uid, delta in changes:
            cli(exe, ["devices:update", uid], delta)
    return len(changes)
