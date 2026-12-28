"""Closed, declarative extensions. Configuration cannot load arbitrary code."""


def check_options(cfg):
    opts = cfg.get("extensions", {})
    if not isinstance(opts, dict) or set(opts) - {"counter", "metadata", "discovery"}:
        raise ValueError("unknown extension")
    meta = opts.get("metadata", {})
    if (
        not isinstance(meta, dict)
        or set(meta) - {"names", "areas"}
        or any(type(v) is not bool for v in meta.values())
    ):
        raise ValueError("metadata flags must be booleans")
    discovery = opts.get("discovery", {})
    if not isinstance(discovery, dict) or set(discovery) - {
        "labels",
        "platforms",
        "identifier_prefixes",
        "areas",
        "traits",
    }:
        raise ValueError("invalid discovery selector")
    if (cfg.get("ha") or {}).get("auto_discover") is True and (
        not discovery.get("labels") or not discovery.get("traits")
    ):
        raise ValueError("automatic sharing requires labels and traits")
    for values in discovery.values():
        if (
            not isinstance(values, list)
            or not values
            or any(not isinstance(v, str) or not v for v in values)
        ):
            raise ValueError("selectors require a nonempty list")
    for row in (opts, *cfg["devices"].values()):
        if row.get("counter", "observe") not in ("observe", "hold"):
            raise ValueError("invalid counter policy")
    for d in cfg["devices"].values():
        if (
            not isinstance(d.get("write", []), list)
            or type(d.get("protected", False)) is not bool
        ):
            raise ValueError("invalid permissions")
