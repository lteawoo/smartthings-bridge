"""Local status and optional setup, separate from the Edge receiver."""

import json
import math
import re
import time
from importlib.resources import files

from aiohttp import web

from .guided import register_routes
from .model import TRAITS

_LINKS = {"hub": "hub_online", "ha": "ha_online", "mqtt": "mqtt"}
_FIELDS = {"current", "waiting", "offline", "stale"}
_COUNTERS = ("counter_drops", "check_errors", "denied")


def _timestamp(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("invalid timestamp")
    return value


def _empty(state):
    return {
        "schema": 1,
        "product": "bridge",
        "demo": False,
        "updated_at": None,
        "stale": True,
        "mode": None,
        "counts": {key: None for key in _COUNTERS},
        "connections": [{"id": k, "status": state} for k in _LINKS],
        "devices": [],
    }


def _project(doc, now):
    at = _timestamp(doc["updated_at"])
    result = _empty("waiting")
    stale = not -5 <= now - at < 30
    result.update(updated_at=at, stale=stale)
    if doc["mode"] not in ("active", "shadow"):
        raise ValueError("invalid mode")
    result["mode"] = doc["mode"]
    for key in _COUNTERS:
        value = doc.get(key)
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("invalid counter")
        result["counts"][key] = value
    enabled = doc["integration_enabled"]
    for link in result["connections"]:
        key = link["id"]
        active = enabled[key]
        online = doc[_LINKS[key]]
        if type(active) is not bool or type(online) is not bool:
            raise ValueError("invalid connection status")
        link["status"] = (
            "disabled"
            if not active
            else "stale"
            if stale
            else "current"
            if online
            else "offline"
        )

    ids = set()
    for item in doc["items"]:
        uid, name = item["public_id"], item["name"]
        if not re.fullmatch("[0-9a-f]{24}", uid) or uid in ids:
            raise ValueError("invalid public id")
        ids.add(uid)
        if not isinstance(name, str) or not 1 <= len(name) <= 64:
            raise ValueError("invalid name")
        if item["origin"] not in ("st", "ha") or type(item["protected"]) is not bool:
            raise ValueError("invalid device")
        fields = []
        for key, row in item["traits"].items():
            state = row["status"]
            stamp = _timestamp(row["at"]) if row["at"] is not None else None
            if state not in _FIELDS or (state == "current" and stamp is None):
                raise ValueError("invalid field")
            if not enabled[{"st": "hub", "ha": "ha"}[item["origin"]]]:
                state = "disabled"
            elif stale or (state == "current" and now >= _timestamp(row["valid_until"])):
                state = "stale"
            fields.append(
                {
                    "id": key,
                    "status": state,
                    "at": stamp,
                    "received_at": _timestamp(row["received_at"])
                    if row.get("received_at") is not None and stamp is not None
                    else None,
                    "time_basis": row.get("source")
                    if row.get("source") in ("source", "edge_event")
                    else None,
                    "unit": TRAITS[key].unit or None,
                    "value": None,
                    "writable": (
                        state == "current"
                        and doc["mode"] == "active"
                        and not item["protected"]
                        and row.get("writable") is True
                        and bool(TRAITS[key].commands)
                        and now <= _timestamp(row.get("write_until", 0))
                    ),
                }
            )
        result["devices"].append(
            {
                "id": uid,
                "name": name,
                "model": None,
                "fields": fields,
                "origin": item["origin"],
                "protected": item["protected"],
            }
        )
    return result


def _demo(now):
    result = _empty("current")
    result.update(demo=True, updated_at=now, stale=False)
    result["mode"] = "shadow"
    result["counts"] = dict.fromkeys(_COUNTERS, 0)
    for uid, name, readings in (
        (
            "meter",
            "Desk outlet",
            [("switch", "on", 12), ("power", 0, 12), ("energy", 2.312, 30)],
        ),
        ("climate", "Climate sensor", [("temperature", 22.5, 30), ("humidity", None, 930)]),
        ("lamp", "Reading lamp", [("switch", "off", 45), ("level", None, None)]),
    ):
        fields = []
        for key, value, age in readings:
            fields.append(
                {
                    "id": key,
                    "unit": TRAITS[key].unit or None,
                    "value": value,
                    "status": "waiting"
                    if age is None
                    else "stale"
                    if value is None
                    else "current",
                    "at": now - age if age is not None else None,
                    "received_at": now - age + 1 if age is not None else None,
                    "time_basis": "edge_event" if uid != "lamp" else "source",
                    "writable": False,
                }
            )
        result["devices"].append(
            {
                "id": uid,
                "name": name,
                "model": None,
                "fields": fields,
                "origin": "ha" if uid == "lamp" else "st",
                "protected": uid == "meter",
            }
        )
    return result


def snapshot(report, now):
    if report is None:
        return _demo(now)
    try:
        return _project(json.loads(report.read_text(encoding="utf-8")), now)
    except FileNotFoundError:
        return _empty("waiting")
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        return _empty("error")


def application(report, ui_dir=None, setup=None):
    if setup and report is None:
        report = setup.path.parent / "health.json"
    # The administrator selects one trusted static bundle. No file path comes from HTTP.
    index = None
    if ui_dir is not None:
        path = ui_dir.resolve(strict=True) / "index.html"
        if path.is_symlink() or not path.is_file():
            raise ValueError("expected a regular index.html")
        index = path.read_bytes()
    else:
        bundled = files("capbridge").joinpath("web", "dist", "index.html")
        if bundled.is_file():
            index = bundled.read_bytes()

    @web.middleware
    async def guard(request, handler):
        port = request.transport.get_extra_info("sockname")[1]
        expected = f"127.0.0.1:{port}"
        if (
            request.headers.getall("Host", []) != [expected]
            or request.headers.get("Origin", "http://" + expected) != "http://" + expected
            or request.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin")
        ):
            raise web.HTTPForbidden()
        response = await handler(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": (
                    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                    "connect-src 'self'; img-src data:; font-src data:; frame-ancestors 'none'; "
                    "base-uri 'none'; form-action 'none'"
                ),
            }
        )
        return response

    async def status(request):
        return web.json_response(snapshot(report, time.time()))

    async def home(request):
        return web.Response(body=index, content_type="text/html", charset="utf-8")

    app = web.Application(middlewares=[guard])
    register_routes(app, setup)
    app.router.add_get("/api/v1/status", status, allow_head=False)
    if index is not None:
        app.router.add_get("/", home, allow_head=False)
    return app


def run(report, ui_dir, port, setup=None):
    web.run_app(
        application(report, ui_dir, setup), host="127.0.0.1", port=port, access_log=None
    )
