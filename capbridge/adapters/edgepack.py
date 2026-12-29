"""Generate an install-specific Edge package. Do not include VM keys or source IDs."""

import ipaddress
import json
import re
from dataclasses import asdict
from pathlib import Path

import yaml

from ..model import KEY, mirror_name, status_switch, validate
from .smartthings import TRAITS


def inputs(cfg):
    slots = {i: d.get("slot") for i, d in cfg["devices"].items() if d["origin"] == "st"}
    if not slots:
        return {}
    if len(slots) == 1 and None in slots.values():
        slots[next(iter(slots))] = "main"
    if (
        not all(
            isinstance(s, str) and re.fullmatch(r"[a-z][a-z0-9]{0,23}", s)
            for s in slots.values()
        )
        or len(set(slots.values())) != len(slots)
        or "main" not in slots.values()
    ):
        raise ValueError(
            "assign a stable input slot to every SmartThings component, including one main slot"
        )
    return dict(sorted(slots.items(), key=lambda pair: pair[1] != "main"))


def part(name, features, category):
    return {
        "id": name,
        "capabilities": [{"id": c, "version": 1} for c in sorted(set(features))],
        "categories": [{"name": category}],
    }


def layout_key(d):
    return d.get("kind", "device") + ":" + ":".join(sorted(d["traits"]))


def outlet_mode(device):
    if status_switch(device):
        return "status"
    if device["entities"].get("switch", "").startswith("switch.") and (
        "power" in device["traits"] or "energy" in device["traits"]
    ):
        return "metered"
    return ""


def manifest(cfg):
    return [
        {
            "id": i,
            "name": mirror_name(d),
            "layout": layout_key(d),
            "outlet": outlet_mode(d),
        }
        for i, d in cfg["devices"].items()
        if d["origin"] == "ha"
    ]


def generate(cfg, target, ca):
    devices = validate(cfg)
    tag = cfg["instance"]
    if not KEY.fullmatch(tag) or len(tag) > 20:
        raise ValueError("bad instance")
    host = str(ipaddress.IPv4Address(cfg["listen"]))
    root = Path(target)
    if root.exists() and any(root.iterdir()):
        raise ValueError("build into an empty directory")
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "profiles").mkdir(exist_ok=True)
    public = Path(ca).read_text()
    if not public.startswith("-----BEGIN CERTIFICATE-----") or "PRIVATE" in public:
        raise ValueError("supply a public root certificate only")
    # The CLI zip builder excludes files outside the driver directories. Embed only the public CA.
    package = "capbridge-" + tag

    def save(name, obj):
        path = root / name
        path.write_text(
            yaml.safe_dump(obj, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )

    save(
        "config.yml",
        {
            "name": "SmartThings Bridge " + tag,
            "packageKey": package,
            "permissions": {"lan": {}, "discovery": {}},
        },
    )
    custom = cfg.get("input_cap")
    mapping = {
        "instance": tag,
        "host": host,
        "ca": public,
        "port": int(cfg["port"]),
        "master": package + "-input",
        "nodes": [],
        "features": {k: asdict(t) for k, t in TRAITS.items()},
        "mirrors": {},
        "outlets": {},
        "layouts": {},
        "relays": {},
        "buttons": {},
        "inputs": {},
        "commands": {cmd: k for k, t in TRAITS.items() for cmd in t.commands},
    }
    if custom:
        if not re.fullmatch(r"[a-z0-9]+\.[a-zA-Z0-9]+", custom):
            raise ValueError("invalid capability")
        mapping["input_cap"] = custom

    def add(key, label, parts):
        name = package + "-" + key.replace("_", "-")
        save("profiles/" + name + ".yml", {"name": name, "components": parts})
        mapping["nodes"].append({"dni": name, "name": label, "profile": name})
        return name

    if cfg.get("auto_enroll"):
        mapping["auto_enroll_until"] = cfg["enroll_until"]
    if cfg.get("bootstrap"):
        mapping["bootstrap"] = cfg["bootstrap"]
    parts = []
    for alias, comp in inputs(cfg).items():
        features = devices[alias]["traits"]
        if not custom and set(features) != {"switch"}:
            raise ValueError("register a typed input capability first")
        # A command-only custom input alone fails SmartThings profile validation.
        # Add a standard, non-power capability to each input component.
        caps = ["refresh", custom] if custom else ["switch"]
        mapping["inputs"][comp] = alias
        parts.append(part(comp, caps, "Switch"))
    if parts:
        add("input", cfg.get("gateway_name", "CAPBRIDGE input"), parts)
    for i, d in devices.items():
        features = d["traits"]
        if d["origin"] == "ha":
            caps = [TRAITS[k].capability for k in features]
            category = next(
                (
                    c
                    for k, c in (
                        ("shade", "Blind"),
                        ("button", "RemoteController"),
                        ("contact", "ContactSensor"),
                        ("motion", "MotionSensor"),
                        ("switch", "Light" if d.get("kind") == "light" else "Switch"),
                    )
                    if k in features
                ),
                "MultiFunctionalSensor",
            )
            dni = add("mirror-" + i, mirror_name(d), [part("main", caps, category)])
            if mode := outlet_mode(d):
                mapping["outlets"][i] = mode
            mapping["mirrors"][dni] = i
            mapping["layouts"].setdefault(layout_key(d), dni)
            if "button" in features:
                mapping["buttons"][i] = True
        elif cfg.get("mode") == "active" and d.get("write"):
            fields = d["write"]
            if {"switch", "shade"} <= set(fields):
                raise ValueError("separate switch and shade command components")
            caps = [
                "button" if k in ("switch", "shade") else TRAITS[k].capability for k in fields
            ]
            dni = add(
                "relay-" + i, "CAPBRIDGE relay " + i, [part("main", caps, "RemoteController")]
            )
            mapping["relays"][dni] = i
    if not mapping["nodes"]:
        raise ValueError("empty package")
    text = json.dumps(mapping, ensure_ascii=True, separators=(",", ":")).replace(
        "]==]", "\\u005d==]"
    )
    source = (Path(__file__).parent / "edge" / "init.lua").read_text(encoding="utf-8")
    (root / "src" / "init.lua").write_text(source.replace("__CONFIG__", text), encoding="utf-8")
    return mapping
