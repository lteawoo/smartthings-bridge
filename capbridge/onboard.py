"""Build a reviewable, read-only configuration from a chosen inventory subset."""

from uuid import NAMESPACE_URL, UUID, uuid5

from .adapters.edgepack import inputs
from .adapters.ha import inventory
from .adapters.setup import scan
from .model import validate


def key_for(*parts):
    return "d" + uuid5(NAMESPACE_URL, "capbridge/" + "/".join(parts)).hex[:16]


def extend(cfg, ha_rows, st_rows, chosen):
    chosen = set(chosen)
    devices = cfg["devices"]
    found = set()
    by_source = {
        (v["device"], v.get("component", "main")): k
        for k, v in devices.items()
        if v["origin"] == "st"
    }
    known_ha = {v["ha_device"]: k for k, v in devices.items() if v.get("ha_device")}
    seen = {}
    for item in scan(st_rows):
        uid = item["device"]
        if uid not in chosen:
            continue
        UUID(uid)
        row = (uid, item["component"])
        found.add(uid)
        key = by_source.get(row, key_for("st", *row))
        if key not in devices:
            current = inputs(cfg)
            item["slot"] = "main" if not current else key
            devices[key] = item
        elif set(devices[key]["traits"]) != set(item["traits"]):
            raise ValueError("changed SmartThings component needs explicit review")
        seen[key] = "st"
    for uid, group in inventory(ha_rows).items():
        if uid not in chosen:
            continue
        if any(len(entities) != 1 for entities in group.values()):
            raise ValueError("ambiguous component; supply individual entity bindings")
        key = known_ha.get(uid, key_for("ha", uid))
        links = {k: v[0] for k, v in group.items()}
        if key in devices:
            if devices[key].get("entities") != links:
                raise ValueError("changed entity binding needs review")
        else:
            any_source = next(e for e in ha_rows if e["entity_id"] in links.values())
            d = {
                "origin": "ha",
                "traits": list(links),
                "ha_device": uid,
                "entities": links,
                "name": any_source.get("device_name") or "HA " + key[-6:],
            }
            if links.get("switch", "").startswith("light."):
                d["kind"] = "light"
            devices[key] = d
        found.add(uid)
        seen[key] = "ha"
    if chosen - found:
        raise ValueError("unsupported or missing selected device")
    validate(cfg)
    inputs(cfg)
    return seen
