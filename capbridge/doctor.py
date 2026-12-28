"""Offline preflight for an installation. Output contains no identifiers or secrets."""

import json
import ssl
import time
from pathlib import Path

from .adapters.edgepack import inputs
from .adapters.mqtt import discovery
from .model import validate


def inspect(cfg):
    devices = validate(cfg)
    slots = inputs(cfg)
    issues = []
    data = Path(cfg["data"])
    if not all((data / name).is_file() for name in ("server.crt", "server.key", "root.crt")):
        issues.append("missing-installation")
    else:
        try:
            ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
                data / "server.crt", data / "server.key"
            )
        except (ssl.SSLError, OSError):
            issues.append("invalid-tls-material")
    if cfg.get("mode") not in ("shadow", "active"):
        issues.append("invalid-mode")
    if any(set(devices[k]["traits"]) != {"switch"} for k in slots) and (
        not cfg.get("input_cap") or cfg["input_cap"].startswith("example123.")
    ):
        issues.append("register-typed-input")
    if (
        slots
        and not cfg.get("mqtt")
        and not (cfg.get("mode") == "shadow" and cfg.get("observe_events") is True)
    ):
        issues.append("no-mqtt-output")
    if any(d["origin"] == "ha" for d in devices.values()) and not (
        cfg.get("ha") or cfg.get("ha_snapshot")
    ):
        issues.append("no-ha-input")
    if cfg.get("snapshot"):
        try:
            from .adapters.setup import load_snapshot

            load_snapshot(cfg["snapshot"], cfg["instance"], time.time())
        except (OSError, ValueError, KeyError, TypeError):
            issues.append("missing-or-invalid-snapshot")
    if cfg.get("source_poll"):
        import shutil

        if not shutil.which(cfg["source_poll"].get("cli", "smartthings")):
            issues.append("missing-source-cli")
    if cfg.get("source_poll") and cfg.get("snapshot"):
        issues.append("multiple-snapshot-providers")
    if cfg.get("ha_snapshot") and (cfg.get("mode") != "shadow" or cfg.get("ha")):
        issues.append("unsafe-replay-mode")
    if cfg.get("expires") and time.time() >= cfg["expires"]:
        issues.append("expired")
    if not devices:
        issues.append("empty-selection")
    return {
        "mode": cfg.get("mode"),
        "ha_devices": len(devices) - len(slots),
        "st_components": len(slots),
        "mqtt_entities": len(discovery(cfg)),
        "writable": sum(bool(d.get("write")) for d in devices.values())
        if cfg.get("mode") == "active"
        else 0,
        "issues": issues,
    }


def status(cfg):
    data = json.loads((Path(cfg["data"]) / "health.json").read_text())
    age = int(time.time() - data["updated_at"])
    if not -5 <= age < 30:
        return {"stale": True}
    return {
        "stale": False,
        **{
            key: data.get(key)
            for key in (
                "mode",
                "devices",
                "hub_online",
                "ha_online",
                "mqtt",
                "counter_drops",
                "discovery",
                "source_age_s",
                "freshness",
                "check_errors",
                "denied",
            )
        },
    }
