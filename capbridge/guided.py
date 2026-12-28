"""Local, opt-in setup for adding monitored devices. No platform calls."""

import hashlib
import json
import os
import secrets
import tempfile
import time
from pathlib import Path
from uuid import UUID

from aiohttp import web

from .adapters.edgepack import inputs
from .adapters.ha import inventory
from .adapters.setup import scan
from .connections import change, edit_request
from .connections import options as broker_options
from .doctor import inspect
from .model import validate
from .onboard import key_for

INVALID = (
    TypeError,
    KeyError,
    ValueError,
    OSError,
    AttributeError,
    RecursionError,
    OverflowError,
)


def sample(path):
    rows = {
        "ha": [
            {
                "device_id": "sensor-1",
                "device_name": "Study sensor",
                "entity_id": "sensor.study_temperature",
                "device_class": "temperature",
            },
            {
                "device_id": "sensor-1",
                "device_name": "Study sensor",
                "entity_id": "sensor.study_humidity",
                "device_class": "humidity",
            },
            {
                "device_id": "lamp-1",
                "device_name": "Desk lamp",
                "entity_id": "light.desk",
                "capabilities": {"supported_color_modes": ["color_temp"]},
            },
        ],
        "st": [
            {
                "type": "ZIGBEE",
                "name": name,
                "deviceId": f"20000000-0000-4000-8000-{index:012d}",
                "components": [{"id": "main", "capabilities": [{"id": cap} for cap in caps]}],
            }
            for index, (name, caps) in enumerate(
                [
                    ("Office plug", ["switch", "powerMeter", "energyMeter"]),
                    ("Hall sensor", ["motionSensor", "battery"]),
                ],
                1,
            )
        ],
    }
    with path.open("x", encoding="utf-8") as stream:
        json.dump(rows, stream, indent=2)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def unique_keys(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate key")
    return data


def read(path, limit=2**21):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("invalid setup file")
    return path.read_bytes()


def write(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        except Exception:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def parse_config(raw):
    cfg = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    validate(cfg)
    inputs(cfg)
    for d in cfg["devices"].values():
        if not isinstance(d["name"], str) or not isinstance(d["traits"], list):
            raise TypeError("invalid device")
    if cfg.get("mode") not in ("active", "shadow"):
        raise ValueError("invalid mode")
    return cfg


def candidates(raw):
    doc = json.loads(raw, object_pairs_hook=unique_keys)
    if isinstance(doc, list):
        doc = {"st": doc}
    if "data" in doc:
        doc = {"ha": doc["data"]["entities"]}
    if "items" in doc:
        doc = {"st": doc["items"]}
    if not isinstance(doc, dict) or not set(doc) & {"ha", "st"}:
        raise ValueError("unknown inventory")
    entities = doc.get("ha", [])
    if not isinstance(entities, list) or not isinstance(doc.get("st", []), list):
        raise TypeError("expected arrays")
    names = {r.get("device_id"): r.get("device_name") for r in entities if r.get("device_name")}
    for uid, group in inventory(entities).items():
        if any(len(handles) != 1 for handles in group.values()):
            raise ValueError("ambiguous device")
        alias = key_for("ha", uid)
        bindings = {k: v[0] for k, v in group.items()}
        d = {
            "origin": "ha",
            "name": names.get(uid, "HA " + alias[-6:]),
            "traits": list(bindings),
            "entities": bindings,
            "ha_device": uid,
        }
        if bindings.get("switch", "").startswith("light."):
            d["kind"] = "light"
        yield alias, d
    for d in scan(doc.get("st", [])):
        UUID(d["device"])
        yield key_for("st", d["device"], d["component"]), d


def identity(d):
    if d["origin"] == "st":
        return ("st", d["device"], d.get("component", "main"))
    return ("ha", d.get("ha_device"))


def discover(cfg, raw):
    known = {identity(d) for d in cfg["devices"].values()}
    used = {e for d in cfg["devices"].values() for e in d.get("entities", {}).values()}
    result = {}
    if raw:
        for key, d in candidates(raw):
            if identity(d) in known or used.intersection(d.get("entities", {}).values()):
                continue
            if key in cfg["devices"] or key in result:
                raise ValueError("alias collision")
            if not isinstance(d["name"], str):
                raise TypeError("invalid device name")
            d["protected"] = True
            validate({"instance": cfg["instance"], "devices": {key: d}})
            result[key] = d
    return result


def checks(cfg, options):
    issues = inspect(cfg)["issues"]
    proposed = list(cfg["devices"].values()) + list(options.values())
    st = any(d["origin"] == "st" for d in proposed)
    ha = any(d["origin"] == "ha" for d in proposed)
    typed = any(d["origin"] == "st" and set(d["traits"]) != {"switch"} for d in proposed)
    return {
        "tls": not any(x in issues for x in ("missing-installation", "invalid-tls-material")),
        "ha": (not ha or bool(cfg.get("ha") or cfg.get("ha_snapshot")))
        and not any(x.startswith("invalid-ha-") for x in issues),
        "mqtt": (
            not st
            or bool(cfg.get("mqtt") or (cfg["mode"] == "shadow" and cfg.get("observe_events")))
        )
        and not any(x.startswith("invalid-mqtt-") or x == "unsafe-shadow-mqtt" for x in issues),
        "input_cap": not typed
        or bool(cfg.get("input_cap") and not cfg["input_cap"].startswith("example123.")),
    }


class Conflict(Exception):
    pass


class Setup:
    def __init__(self, path, source=None):
        self.path = path.absolute()
        self.source = source.absolute() if source else None
        self.backup = self.path.with_name(self.path.name + ".setup-backup")
        self.lock = self.path.with_name(self.path.name + ".setup-lock")
        if self.source in (self.path, self.backup, self.lock):
            raise ValueError("use separate config and inventory paths")
        self.token = secrets.token_urlsafe(32)
        self.review = None

    def read_backup(self, raw):
        try:
            data = json.loads(read(self.backup, 2**24))
            body = data["previous"].encode()
            if data["after"] == digest(raw) and digest(body) == data["before"]:
                parse_config(body)
                return body
        except INVALID:
            pass
        return None

    def load(self):
        raw = inv = b""
        cfg = None
        options = {}
        report = {"config": "error", "inventory": "warning"}
        try:
            raw = read(self.path)
            cfg = parse_config(raw)
            report["config"] = "ok"
        except INVALID:
            pass
        if cfg and self.source:
            try:
                inv = read(self.source, 2**25)
                if not inv:
                    raise ValueError("empty inventory")
                options = discover(cfg, inv)
                report["inventory"] = "ok"
            except INVALID:
                report["inventory"] = "error"
        observed = {}
        doc = {}
        if report["inventory"] == "ok":
            doc = json.loads(inv)
            observed = {identity(d): d for _, d in candidates(inv)}

        def drift(d):
            if report["inventory"] != "ok" or d["origin"] != "st":
                return None
            if isinstance(doc, dict) and "st" not in doc and "items" not in doc:
                return None
            live = observed.get(identity(d))
            if not live:
                return "missing"
            if live["name"] != d["name"] or not set(d["traits"]) <= set(live["traits"]):
                return "changed"
            return None

        rows = {}
        if cfg:
            try:
                report.update(
                    {k: "ok" if v else "warning" for k, v in checks(cfg, options).items()}
                )
                for key, d in (cfg["devices"] | options).items():
                    uid = digest((cfg["instance"] + "/" + key).encode())[:24]
                    rows[uid] = (key, d)
            except INVALID:
                report["config"] = "error"
        prev = self.read_backup(raw)
        profiles, profile_raw = broker_options(self.path, ("mqtt",), report)
        revision = digest(
            (digest(profile_raw) + digest(raw) + digest(inv) + digest(prev or b"")).encode()
        )
        response = {
            "enabled": True,
            "profiles": profiles,
            "shadow": bool(cfg and cfg["mode"] == "shadow"),
            "token": self.token,
            "revision": revision,
            "can_restore": prev is not None,
            "checks": [{"id": k, "status": v} for k, v in report.items()],
            "devices": [
                {
                    "id": uid,
                    "name": d["name"],
                    "model": None,
                    "origin": d["origin"],
                    "fields": d["traits"],
                    "selected": k not in options,
                    "drift": drift(d) if k not in options else None,
                }
                for uid, (k, d) in rows.items()
            ],
        }
        return response, raw, cfg, rows, prev

    def transact(self, body):
        if isinstance(body, dict) and body.get("action") == "create_profile":
            from .connections import create_profile

            try:
                fd = os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError as exc:
                raise Conflict("stale") from exc
            try:
                os.close(fd)
                state, _, cfg, _, _ = self.load()
                if not cfg or body.get("revision") != state["revision"]:
                    raise Conflict("stale")
                create_profile(self.path, ("mqtt",), body, shadow=cfg["mode"] != "active")
                self.review = None
                return self.load()[0]
            finally:
                self.lock.unlink(missing_ok=True)
        remove, profile = edit_request(body)
        if not isinstance(body["devices"], list):
            raise TypeError("invalid devices")
        state, raw, cfg, rows, previous = self.load()
        if body["revision"] != state["revision"]:
            raise Conflict("stale")
        restore = body["action"] == "restore"
        if restore:
            if body["devices"] or previous is None:
                raise ValueError("nothing to restore")
            target = previous
        else:
            if (
                body["action"] not in ("review", "apply")
                or not (body["devices"] or remove or profile)
                or any(c["status"] == "error" for c in state["checks"])
            ):
                raise ValueError("invalid plan")
            from .adapters.mqtt import discovery

            change(self.path, ("mqtt",), cfg, profile, shadow=cfg["mode"] != "active")
            previous_topics = set(discovery(cfg))
            for uid in remove:
                key, _ = rows[uid]
                if key not in cfg["devices"]:
                    raise ValueError("unknown removal")
                del cfg["devices"][key]
            slots = inputs(cfg)
            for item in body["devices"]:
                if not isinstance(item, dict) or set(item) != {"id", "fields"}:
                    raise ValueError("invalid selection")
                key, d = rows[item["id"]]
                fields = item["fields"]
                if (
                    item["id"] in remove
                    or key in cfg["devices"]
                    or not isinstance(fields, list)
                    or not set(fields) <= set(d["traits"])
                ):
                    raise ValueError("unknown fields or existing device")
                d["traits"] = fields
                if d["origin"] == "st":
                    if len(slots) == 1:
                        cfg["devices"][next(iter(slots))].setdefault("slot", "main")
                    d["slot"] = key if slots else "main"
                    slots[key] = d["slot"]
                else:
                    d["entities"] = {f: d["entities"][f] for f in fields}
                cfg["devices"][key] = d
            target = (
                json.dumps(cfg, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
            ).encode()
            parse_config(target)
            if len(target) > 2**21:
                raise ValueError("oversize")
            plan = (body["revision"], digest(target))
            if body["action"] == "review":
                self.review = (plan, time.monotonic() + 600)
                topics = set(discovery(cfg))
                return {
                    **state,
                    "checks": [
                        c
                        for c in state["checks"]
                        if c["id"] not in ("tls", "ha", "input_cap", "mqtt")
                    ]
                    + [
                        {"id": k, "status": "ok" if v else "warning"}
                        for k, v in checks(cfg, {}).items()
                    ],
                    "plan": {
                        "added": len(body["devices"]),
                        "removed": len(remove),
                        "total": len(cfg["devices"]),
                        "entities": len(topics),
                        "retired": len(previous_topics - topics),
                        "bindings": sum(
                            len(d["traits"])
                            for d in cfg["devices"].values()
                            if d["origin"] == "st"
                        ),
                    },
                }
            if not self.review or self.review[0] != plan or self.review[1] < time.monotonic():
                raise Conflict("review_required")
        try:
            fd = os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise Conflict("stale") from exc
        try:
            os.close(fd)
            if self.load()[0]["revision"] != state["revision"]:
                raise Conflict("stale")
            if not restore:
                prior = read(self.backup, 2**24) if self.backup.exists() else None
                backup = json.dumps(
                    {"before": digest(raw), "after": digest(target), "previous": raw.decode()},
                    ensure_ascii=False,
                ).encode()
                write(self.backup, backup)
            try:
                write(self.path, target)
            except OSError:
                if not restore:
                    if prior is None:
                        self.backup.unlink(missing_ok=True)
                    else:
                        write(self.backup, prior)
                raise
            self.review = None
            if restore:
                self.backup.unlink(missing_ok=True)
        finally:
            self.lock.unlink(missing_ok=True)
        return self.load()[0]


def register_routes(app, setup):
    async def get(request):
        if setup is None:
            return web.json_response({"enabled": False})
        return web.json_response(setup.load()[0])

    async def post(request):
        headers = request.headers
        if (
            not setup
            or headers.getall("Origin", []) != ["http://" + request.host]
            or headers.getall("X-Setup-Token", []) != [setup.token]
        ):
            return web.json_response({"error": "forbidden"}, status=403)
        if (
            request.content_type != "application/json"
            or len(headers.getall("Content-Type", [])) != 1
            or "Content-Encoding" in headers
            or request.content_length is None
            or request.content_length > 65536
        ):
            return web.json_response({"error": "invalid"}, status=400)
        try:
            payload = json.loads((await request.read()).decode(), object_pairs_hook=unique_keys)
            return web.json_response(setup.transact(payload))
        except Conflict as exc:
            return web.json_response({"error": str(exc)}, status=409)
        except INVALID:
            return web.json_response({"error": "invalid"}, status=400)

    app.router.add_get("/api/v1/setup", get, allow_head=False)
    if setup:
        app.router.add_post("/api/v1/setup", post)
