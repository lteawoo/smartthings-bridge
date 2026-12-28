"""Only trusted profile files can supply remote addresses or credentials."""

import json
import os
import re
import ssl
from pathlib import Path


def presets(path, roles):
    file = path.with_name(path.name + ".brokers.json")
    if not file.exists():
        return {}, b""
    if file.is_symlink() or not file.is_file() or file.stat().st_size > 65536:
        raise ValueError("invalid profiles")
    raw = file.read_bytes()
    data = json.loads(raw)
    if not isinstance(data, dict) or len(data) > 24:
        raise ValueError("invalid profiles")
    for name, settings in data.items():
        if (
            not re.fullmatch(r"[\w -]{1,40}", name)
            or not isinstance(settings, dict)
            or set(settings) != set(roles)
        ):
            raise ValueError("invalid profile")
        for endpoint in settings.values():
            if not isinstance(endpoint, dict) or set(endpoint) - {
                "port",
                "host",
                "username",
                "password_file",
                "ca",
                "isolated",
            }:
                raise ValueError("invalid broker")
            host = endpoint.get("host")
            port = endpoint.get("port")
            if (
                not isinstance(host, str)
                or not host.strip()
                or type(port) != int
                or not 1 <= port <= 65535
            ):
                raise ValueError("invalid address")
            if host not in ("127.0.0.1", "::1", "localhost") and not endpoint.get("ca"):
                raise ValueError("remote broker needs TLS")
            if bool(endpoint.get("username")) != bool(endpoint.get("password_file")):
                raise ValueError("incomplete authentication")
    return data, raw


def options(path, roles, report):
    try:
        data, raw = presets(path, roles)
        if data:
            report["profiles"] = "ok"
    except (OSError, ValueError, TypeError, RecursionError):
        report["profiles"] = "error"
        data, raw = {}, b""
    report["directory"] = "ok" if os.access(path.parent, os.W_OK) else "error"
    return [
        {
            "name": name,
            "endpoints": [
                {
                    "role": role,
                    "port": ep["port"],
                    "tls": bool(ep.get("ca")),
                    "auth": bool(ep.get("username")),
                }
                for role, ep in settings.items()
            ],
        }
        for name, settings in data.items()
    ], raw


def change(path, roles, cfg, name, shadow=False):
    if not name:
        return
    profile = presets(path, roles)[0].get(name)
    if not profile:
        raise ValueError("unknown profile")
    for ep in profile.values():
        if shadow and (
            ep.get("isolated") is not True
            or ep["port"] == 1883
            or ep["host"] not in ("127.0.0.1", "::1", "localhost")
        ):
            raise ValueError("shadow broker must be isolated")
        if (
            ep.get("password_file")
            and not Path(ep["password_file"]).read_text(encoding="utf8").strip()
        ):
            raise ValueError("empty credentials")
        if ep.get("ca"):
            ssl.create_default_context(cafile=ep["ca"])
    cfg.update(profile)


def edit_request(body):
    if not isinstance(body, dict) or not {"revision", "devices", "action"} <= set(body) <= {
        "revision",
        "devices",
        "action",
        "remove",
        "profile",
    }:
        raise ValueError("invalid request")
    remove = body.get("remove", [])
    profile = body.get("profile", "")
    if (
        not isinstance(profile, str)
        or not isinstance(remove, list)
        or not all(isinstance(x, str) for x in remove)
        or len(remove) != len(set(remove))
    ):
        raise ValueError("invalid changes")
    if body["action"] == "restore" and (remove or profile):
        raise ValueError("mixed restore")
    return remove, profile


def create_profile(path, roles, body, shadow=False):
    """Save a new preset without contacting a host or changing the running configuration."""
    import secrets
    import shutil
    import tempfile

    if (
        set(body) != {"action", "revision", "name", "settings"}
        or not isinstance(body["settings"], dict)
        or set(body["settings"]) != set(roles)
    ):
        raise ValueError("profile")
    profiles, original = presets(path, roles)
    name = body["name"]
    if (
        not isinstance(name, str)
        or not name.strip()
        or not re.fullmatch(r"[\w -]{1,40}", name)
        or name in profiles
        or len(profiles) >= 24
    ):
        raise ValueError("profile name")
    output = path.with_name(path.name + ".brokers.json")
    folder = path.parent / ("mqtt-" + secrets.token_hex(8))
    folder.mkdir(mode=0o700)
    tmp = None
    try:
        result = {}
        for role in roles:
            spec = body["settings"][role]
            if not isinstance(spec, dict) or set(spec) != {
                "host",
                "port",
                "username",
                "secret",
                "certificate",
            }:
                raise ValueError("profile fields")
            host = spec["host"]
            port = spec["port"]
            if (
                not isinstance(host, str)
                or not re.fullmatch(r"[a-zA-Z0-9.:-]{1,253}", host)
                or type(port) != int
                or not 1 <= port <= 65535
            ):
                raise ValueError("address")
            local = host in ("localhost", "127.0.0.1", "::1")
            if shadow and (not local or port == 1883):
                raise ValueError("shadow")
            ep = {"host": host, "port": port}
            if shadow:
                ep["isolated"] = True
            user, secret, ca = spec["username"], spec["secret"], spec["certificate"]
            if (
                not all(isinstance(x, str) for x in [user, secret, ca])
                or bool(user) != bool(secret)
                or secret != secret.strip()
            ):
                raise ValueError("credentials")
            if not local and not ca:
                raise ValueError("certificate")
            if ca:
                ssl.create_default_context(cadata=ca)
                crt = folder / (role + ".pem")
                crt.write_text(ca, encoding="ascii")
                ep["ca"] = str(crt)
            if user:
                if not user.strip():
                    raise ValueError("username")
                target = folder / (role + ".token")
                with os.fdopen(
                    os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
                ) as f:
                    f.write(secret.encode())
                ep.update(username=user, password_file=str(target))
            result[role] = ep
        profiles[name] = result
        raw = json.dumps(profiles, ensure_ascii=False, allow_nan=False).encode()
        if len(raw) > 65536:
            raise ValueError("profile limit")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if presets(path, roles)[1] != original:
            raise ValueError("changed")
        os.replace(tmp, output)
    except Exception:
        shutil.rmtree(folder)
        raise
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
