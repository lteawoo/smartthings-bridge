"""Local operational counters, including empty periods with no sensor changes."""

import hashlib
import json

from .model import TRAITS, TTL


def revision(cfg):
    data = json.dumps([cfg["instance"], list(cfg["devices"].items())], sort_keys=True)
    return hashlib.sha256(data.encode()).hexdigest()


def diagnostics(b):
    now = b.clock()
    status = b.report()
    status["updated_at"] = now
    status["hub_online"] = bool(b.last_edge and 0 <= now - b.last_edge < 20)
    status["integration_enabled"] = {
        "hub": True,
        "ha": bool(b.cfg.get("ha") or b.cfg.get("ha_snapshot")),
        "mqtt": bool(b.cfg.get("mqtt")),
    }
    status["counter_drops"] = b.counter_drops
    status["discovery"] = getattr(b, "discovery_summary", {})
    status["items"] = []
    status["freshness"] = {"current": 0, "stale": 0, "waiting": 0, "offline": 0}
    status["source_age_s"] = int(max(0, now - b.last_check)) if b.last_check else None
    status["revision"] = revision(b.cfg)
    for i, d in b.devices.items():
        online = status["hub_online"] if d["origin"] == "st" else b.ha_online
        traits = {}
        for k in d["traits"]:
            a = b.get(i, k)
            traits[k] = {
                "status": "offline"
                if not online
                else "waiting"
                if not a
                else "stale"
                if not a["fresh"]
                else "current",
                "at": a["at"] if a else None,
                "received_at": a["received"] if a else None,
                "valid_until": a["checked"] + d.get("ttl", {}).get(k, TTL[TRAITS[k].kind])
                if a
                else None,
                "source": a["stamp"] if a else None,
                "write_until": a["checked"] + 300 if a else None,
                "writable": bool(
                    online
                    and status["mode"] == "active"
                    and k in d.get("write", [])
                    and not d.get("protected")
                    and a
                    and a["fresh"]
                    and now - a["checked"] <= 300
                ),
            }
            status["freshness"][traits[k]["status"]] += 1
        status["items"].append(
            {
                "public_id": hashlib.sha256(f"{b.cfg['instance']}/{i}".encode()).hexdigest()[
                    :24
                ],
                "name": d["name"],
                "origin": d["origin"],
                "protected": bool(d.get("protected")),
                "can_request": not d.get("protected")
                and any(TRAITS[k].commands for k in d["traits"]),
                "configured": bool(d.get("write")),
                "traits": traits,
            }
        )
    return status


class Monitor:
    def __init__(self, bridge):
        self.bridge = bridge
        self.previous = (0, 0)
        sql = bridge.db
        sql.executescript("""
        CREATE TABLE IF NOT EXISTS windows (
            bucket INTEGER PRIMARY KEY, checks INTEGER, hub_online INTEGER,
            samples INTEGER, denied INTEGER, max_gap INTEGER, boots INTEGER);
        """)
        self.boot = 1

    def record(self):
        b = self.bridge
        now = int(b.clock())
        gap = max(0, now - int(b.last_edge)) if b.last_edge else None
        online = int(gap is not None and gap < 20)
        hour = now // 3600 * 3600
        last, denied = self.previous
        with b.db:
            b.db.execute(
                """
              INSERT INTO windows VALUES(?,1,?,?,?,?,?)
              ON CONFLICT(bucket) DO UPDATE SET
               checks=checks+1, hub_online=hub_online+excluded.hub_online,
               samples=samples+excluded.samples, denied=denied+excluded.denied,
               max_gap=max(max_gap,excluded.max_gap),boots=boots+excluded.boots
            """,
                (
                    hour,
                    online,
                    b.changes - last,
                    b.denied - denied,
                    gap or 0,
                    self.boot,
                ),
            )
            b.db.execute("delete from windows where bucket<?", (hour - 31 * 86400,))
        self.boot = 0
        self.previous = b.changes, b.denied
