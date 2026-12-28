"""Optional discovery from a local HA registry. Produces a review copy only."""

from .adapters.edgepack import layout_key
from .adapters.ha import inventory
from .model import TRAITS, validate
from .onboard import extend


def reconcile(cfg, registry):
    validate(cfg)
    opts = cfg.get("extensions", {})
    match = opts.get("discovery", {})
    meta = opts.get("metadata", {})
    requested = set(match.get("traits", []))
    if requested - set(TRAITS):
        raise ValueError("unknown trait selector")
    areas = {a["id"]: a["name"] for a in registry["areas"]}
    known = {d["ha_device"]: i for i, d in cfg["devices"].items() if d.get("ha_device")}
    layouts = {layout_key(d) for d in cfg["devices"].values() if d["origin"] == "ha"}
    report = {}
    for device in registry["devices"]:
        uid = device["id"]
        area = areas.get(device.get("area_id"))
        name = device.get("name_by_user") or device.get("name")
        i = known.get(uid)
        selected = (
            bool(match)
            and not device.get("disabled_by")
            and (
                "identifier_prefixes" not in match
                or any(
                    isinstance(pair, (list, tuple))
                    and len(pair) == 2
                    and isinstance(pair[1], str)
                    and pair[1].startswith(tuple(match["identifier_prefixes"]))
                    for pair in device.get("identifiers") or []
                )
            )
            and set(match.get("labels", [])) <= set(device.get("labels") or [])
            and ("areas" not in match or area in match["areas"])
        )
        group = [
            e
            for e in registry["entities"]
            if e.get("device_id") == uid
            and not e.get("hidden_by")
            and not e.get("entity_category")
            and ("platforms" not in match or e.get("platform") in match["platforms"])
        ]
        features = inventory(group).get(uid, {})
        eligible = bool(selected and features and requested <= features.keys())
        if i:
            d = cfg["devices"][i]
            if device.get("disabled_by") or (d.get("managed") and not eligible):
                report[i] = "review-removal"
                continue
            if d.get("managed") and any(
                features.get(k) != [entity] for k, entity in d["entities"].items()
            ):
                report[i] = "review-binding"
                continue
            if name and meta.get("names"):
                d["name"] = name
            if area and meta.get("areas"):
                d["area"] = area
            report[i] = "existing"
            continue
        if not eligible:
            continue
        if any(len(ids) != 1 for ids in features.values()):
            report[uid] = "review-channels"
            continue
        i = next(iter(extend(cfg, group, [], [uid])))
        d = cfg["devices"][i]
        d.update(protected=True, managed=True)
        if name and meta.get("names"):
            d["name"] = name
        if area and meta.get("areas"):
            d["area"] = area
        report[i] = "reuse" if layout_key(d) in layouts else "package"
    registered = {row["id"] for row in registry["devices"]}
    for uid, key in known.items():
        if uid not in registered:
            report[key] = "review-removal"
    validate(cfg)
    return report
