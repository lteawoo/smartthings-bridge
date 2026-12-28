"""Offline preflight for an installation. Output contains no identifiers or secrets."""

import json
import ssl
import time
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlparse

from cryptography import x509
from cryptography.x509.verification import PolicyBuilder, Store, VerificationError

from .adapters.edgepack import inputs
from .adapters.mqtt import discovery
from .model import validate


def _credential(filename):
    if not isinstance(filename, str) or not filename:
        return False
    try:
        path = Path(filename)
        return path.is_file() and bool(path.read_text().strip())
    except (ValueError, OSError):
        return False


def _mqtt_issues(endpoint, active):
    if not isinstance(endpoint, dict):
        return ["invalid-mqtt-endpoint"]
    host = endpoint.get("host")
    port = endpoint.get("port", 1883)
    local = host in ("localhost", "127.0.0.1", "::1")
    issues = []
    if (
        not isinstance(host, str)
        or not host.strip()
        or type(port) is not int
        or not 1 <= port <= 65535
    ):
        issues.append("invalid-mqtt-endpoint")
    if not active and (not local or port == 1883 or not endpoint.get("isolated")):
        issues.append("unsafe-shadow-mqtt")
    username, password = endpoint.get("username"), endpoint.get("password_file")
    if (username or password) and (
        not isinstance(username, str) or not username.strip() or not _credential(password)
    ):
        issues.append("invalid-mqtt-credentials")
    if not local or endpoint.get("ca"):
        try:
            ca = endpoint.get("ca")
            if not isinstance(ca, str) or not Path(ca).is_file():
                raise ValueError("CA file required")
            ssl.create_default_context(cafile=ca)
        except (ValueError, OSError):
            issues.append("invalid-mqtt-ca")
    return issues


def _ha_issues(endpoint):
    if not isinstance(endpoint, dict):
        return ["invalid-ha-endpoint"]
    issues = []
    try:
        url = urlparse(str(endpoint.get("url", "")))
        if (
            not url.hostname
            or url.port == 0
            or not (
                url.scheme == "wss"
                or (url.scheme == "ws" and url.hostname in ("127.0.0.1", "localhost", "::1"))
            )
        ):
            issues.append("invalid-ha-endpoint")
    except ValueError:
        issues.append("invalid-ha-endpoint")
    if not _credential(endpoint.get("token_file")):
        issues.append("invalid-ha-token-file")
    return issues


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
                data / "server.crt", data / "server.key", password=lambda: b""
            )
            roots = x509.load_pem_x509_certificates((data / "root.crt").read_bytes())
            leaf, *chain = x509.load_pem_x509_certificates((data / "server.crt").read_bytes())
            address = x509.IPAddress(ip_address(cfg.get("listen", "")))
            PolicyBuilder().store(Store(roots)).build_server_verifier(address).verify(
                leaf, chain
            )
        except (VerificationError, ValueError, OSError):
            issues.append("invalid-tls-material")
    if cfg.get("mqtt"):
        issues.extend(_mqtt_issues(cfg["mqtt"], cfg.get("mode") == "active"))
    if cfg.get("ha"):
        issues.extend(_ha_issues(cfg["ha"]))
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
    try:
        data = json.loads((Path(cfg["data"]) / "health.json").read_text())
        if not isinstance(data, dict) or type(data.get("updated_at")) not in (int, float):
            raise ValueError("invalid report timestamp")
        age = int(time.time() - data["updated_at"])
    except FileNotFoundError:
        return {"stale": True, "issues": ["missing-health-report"]}
    except (OSError, ValueError, OverflowError):
        return {"stale": True, "issues": ["invalid-health-report"]}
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
