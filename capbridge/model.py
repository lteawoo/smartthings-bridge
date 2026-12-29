"""Device records are local aliases. Never turn discovered commands on by default."""

import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Trait:
    kind: str
    unit: str = ""
    bounds: tuple = ()
    choices: tuple = ()
    commands: tuple = ()


TRAITS = {
    "switch": Trait("state", choices=("on", "off"), commands=("on", "off")),
    "power": Trait("sample", "W", (0, 1e7)),
    "energy": Trait("counter", "kWh", (0, 1e12)),
    "temperature": Trait("sample", "C", (-100, 250)),
    "humidity": Trait("sample", "%", (0, 100)),
    "battery": Trait("sample", "%", (0, 100)),
    "level": Trait("setting", "%", (0, 100), commands=("setLevel",)),
    "kelvin": Trait(
        "setting",
        "K",
        (1000, 20000),
        commands=("setColorTemperature",),
    ),
    "hue": Trait("setting", "%", (0, 100), commands=("setHue",)),
    "saturation": Trait(
        "setting",
        "%",
        (0, 100),
        commands=("setSaturation",),
    ),
    "shade": Trait(
        "state",
        choices=("open", "closed", "opening", "closing", "partially open", "unknown"),
        commands=("open", "close", "pause"),
    ),
    "position": Trait(
        "setting",
        "%",
        (0, 100),
        commands=("setShadeLevel",),
    ),
    "button": Trait("event", choices=("pushed", "held", "double")),
    "contact": Trait("state", choices=("open", "closed")),
    "motion": Trait("state", choices=("active", "inactive")),
}
KEY = re.compile(r"[a-z][a-z0-9_]{0,47}")
ORIGIN = {"st", "ha"}
TTL = {"sample": 900, "counter": 5400, "state": 3600, "setting": 3600, "event": 15}


def value_of(key, value, unit=None, *, command=False):
    f = TRAITS[key]
    if command and not f.commands:
        raise ValueError("read-only")
    if f.choices:
        if value not in (f.commands if command else f.choices):
            raise ValueError("invalid state")
        return value
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("invalid number")
    if unit is not None and unit != f.unit:
        if (key, unit) == ("temperature", "F"):
            value = round((value - 32) * 5 / 9, 4)
        elif (key, unit) == ("energy", "Wh"):
            value /= 1000
        elif (key, unit) == ("power", "kW"):
            value *= 1000
        elif (key, unit) != ("temperature", "°C"):
            raise ValueError("unit mismatch")
    if not f.bounds[0] <= value <= f.bounds[1]:
        raise ValueError("out of range")
    if key in ("level", "position", "kelvin", "humidity", "battery"):
        return round(value)
    return value


def status_switch(device):
    return device["origin"] == "ha" and device["entities"].get("switch", "").startswith(
        "binary_sensor."
    )


def can_request_control(device):
    return not device.get("protected") and any(
        TRAITS[k].commands and not (k == "switch" and status_switch(device))
        for k in device["traits"]
    )


def mirror_name(device):
    name = device["name"]
    return name + " [status]" if status_switch(device) else name


def validate(cfg):
    if not KEY.fullmatch(cfg.get("instance", "")) or len(cfg["instance"]) > 20:
        raise ValueError("invalid bridge instance")
    from .policy import check_options

    check_options(cfg)
    devices = cfg["devices"]
    used = set()
    for key, d in devices.items():
        if not KEY.fullmatch(key) or d.get("origin") not in ORIGIN:
            raise ValueError("bad identity")
        if not d.get("name") or len(d["name"]) > 64 or not d.get("traits"):
            raise ValueError("name and features required")
        features = set(d["traits"])
        if len(features) != len(d["traits"]) or not features <= TRAITS.keys():
            raise ValueError("unknown or duplicate trait")
        writes = set(d.get("write", []))
        if not writes <= {k for k in features if TRAITS[k].commands}:
            raise ValueError("unsupported action")
        if d.get("protected") and writes:
            raise ValueError("protected devices stay on their existing guarded control path")
        for selection in (features, writes):
            if len({"hue", "saturation"} & selection) == 1:
                raise ValueError("color requires both hue and saturation")
        if d.get("kind") == "light" and "switch" not in features:
            raise ValueError("light requires switch")
        if "position" in features and "shade" not in features:
            raise ValueError("cover requires shade")
        if d["origin"] == "ha":
            bindings = d.get("entities", {})
            if set(bindings) != features:
                raise ValueError("incomplete HA mapping")
            for trait, handle in bindings.items():
                if not re.fullmatch(
                    r"(?:sensor|binary_sensor|light|switch|cover|event)\.[a-z0-9_]+",
                    handle,
                ) or handle.split(".")[1].startswith("capbridge_"):
                    raise ValueError("invalid or reflected HA entity")
                if trait in writes:
                    domain = handle.split(".")[0]
                    allowed = (
                        ("switch", "light")
                        if trait == "switch"
                        else (("cover",) if trait in ("position", "shade") else ("light",))
                    )
                    if domain not in allowed:
                        raise ValueError("unsupported target domain")
                if trait == "saturation" and bindings["hue"] != handle:
                    raise ValueError("mismatched color channels")
                if (handle, trait) in used:
                    raise ValueError("duplicate HA binding")
                used.add((handle, trait))
        else:
            source = (d["device"], d.get("component", "main"))
            if source in used or not source[0]:
                raise ValueError("duplicate source")
            used.add(source)
        for k, v in d.get("ttl", {}).items():
            if k not in features or type(v) != int or v < 1:
                raise ValueError("invalid freshness horizon")
        if "legacy" in d:
            raise ValueError("unsupported topic mapping; migrate explicitly")
    return devices
