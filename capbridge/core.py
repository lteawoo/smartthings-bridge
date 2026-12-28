"""Single event loop. Store the last sample, never replay buttons or commands."""

import json
import math
import secrets
import sqlite3
import time

from .model import TRAITS, TTL, validate, value_of


class Bridge:
    def __init__(self, cfg, path=":memory:", clock=time.time):
        self.devices = validate(cfg)
        self.clock = clock
        self.cfg = cfg
        self.run = secrets.token_hex(8)
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS evidence(id TEXT,k TEXT,at REAL,seen REAL,val TEXT);
        CREATE INDEX IF NOT EXISTS event_match ON evidence(id,k,at);
        CREATE INDEX IF NOT EXISTS event_age ON evidence(seen);
        CREATE TABLE IF NOT EXISTS registry(id TEXT PRIMARY KEY,binding TEXT);
        CREATE TABLE IF NOT EXISTS samples(id TEXT,k TEXT,val TEXT,at REAL,seen REAL,stamp TEXT,run TEXT,PRIMARY KEY(id,k));
        CREATE TABLE IF NOT EXISTS requests(token TEXT PRIMARY KEY,id TEXT,k TEXT,val TEXT,at REAL,status TEXT);
        CREATE TABLE IF NOT EXISTS receipts(source TEXT,token TEXT,at REAL,PRIMARY KEY(source,token));
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);
        CREATE TABLE IF NOT EXISTS source_clock(id TEXT,k TEXT,at REAL,val TEXT,PRIMARY KEY(id,k));
        UPDATE requests SET status='interrupted' WHERE status IN ('pending','sent');
        """)
        with self.db:
            for i, d in self.devices.items():
                binding = json.dumps(
                    [
                        d["origin"],
                        d.get("device"),
                        d.get("component", "main"),
                        d.get("entities"),
                    ],
                    sort_keys=True,
                )
                row = self.db.execute(
                    "select binding from registry where id=?", (i,)
                ).fetchone()
                if row and row[0] != binding:
                    raise ValueError("refusing to attach history to a different device")
                self.db.execute("insert or ignore into registry values(?,?)", (i, binding))
        self.unavailable = set()
        self.confirmed = {}
        self.denied = 0
        self.counter_drops = 0
        self.ha_online = False
        self.last_check = None
        self.check_errors = 0
        self.last_edge = 0
        self.changes = 0
        self.last_update = None
        self.clean()

    def register_mirrors(self, additions):
        """Persist identity guards before making new read-only bindings visible."""
        validate({**self.cfg, "devices": {**self.devices, **additions}})
        with self.db:
            for alias, d in additions.items():
                if (
                    alias in self.devices
                    or d["origin"] != "ha"
                    or not d.get("protected")
                    or d.get("write")
                ):
                    raise ValueError("invalid automatic binding")
                binding = json.dumps(["ha", None, "main", d["entities"]], sort_keys=True)
                prev = self.db.execute(
                    "select binding from registry where id=?", (alias,)
                ).fetchone()
                if prev and prev[0] != binding:
                    raise ValueError("changed automatic binding")
                self.db.execute("insert or ignore into registry values(?,?)", (alias, binding))
        self.devices.update(additions)

    def close(self):
        self.db.close()

    def clean(self):
        with self.db:
            now = self.clock()
            self.db.execute("delete from evidence where seen<?", (now - 7 * 86400,))
            self.db.execute("delete from receipts where at<?", (now - 86400,))
            self.db.execute(
                "update requests set status='timeout' where status in ('pending','sent') and at<?",
                (now - 30,),
            )
            self.db.execute("delete from requests where at<?", (now - 604800,))

    def get(self, i, k):
        row = self.db.execute(
            "select val,at,seen,stamp,run from samples where id=? and k=?", (i, k)
        ).fetchone()
        if not row:
            return None
        v, at, seen, stamp, run = row
        ttl = self.devices[i].get("ttl", {}).get(k, TTL[TRAITS[k].kind])
        checked = max(at, self.confirmed.get((i, k), 0))
        age = self.clock() - checked
        return {
            "value": json.loads(v),
            "at": at,
            "checked": checked,
            "received": seen,
            "stamp": stamp,
            "fresh": run == self.run and (i, k) not in self.unavailable and -10 <= age < ttl,
        }

    def ingest(self, origin, i, k, v, at, token, unit=None, stamp="source", checked=None):
        d = self.devices.get(i)
        if not d or d["origin"] != origin or k not in d["traits"]:
            raise ValueError("unknown input or reflection")
        now = self.clock()
        if type(at) not in (int, float) or not math.isfinite(at) or at > now + 10 or at <= 0:
            raise ValueError("invalid time")
        if not isinstance(token, str) or not 1 <= len(token) <= 160:
            raise ValueError("invalid event id")
        v = value_of(k, v, unit)
        if checked is not None and (
            stamp == "edge_event"
            or TRAITS[k].kind not in ("state", "setting")
            or type(checked) not in (float, int)
            or not 0 < checked <= now + 10
        ):
            raise ValueError("invalid confirmation")
        event = TRAITS[k].kind == "event"
        if event and now - at > 15:
            return "expired"
        with self.db:
            receipt = self.db.execute(
                "insert or ignore into receipts values(?,?,?)", (origin, token, now)
            )
            if not receipt.rowcount:
                return "duplicate"
            old = self.get(i, k)
            # Two clocks: a hub event is a hint. Only an identical, near-simultaneous
            # source value can replace it out of order. Never rewind the source clock.
            if not event and stamp != "edge_event":
                proof = self.db.execute(
                    "select at,val from source_clock where id=? and k=?", (i, k)
                ).fetchone()
                if proof and (at < proof[0] or (at == proof[0] and v != json.loads(proof[1]))):
                    return "older"
            if (
                old
                and at < old["at"]
                and not (
                    old["stamp"] == "edge_event"
                    and stamp == "source"
                    and v == old["value"]
                    and old["at"] - at <= 10
                )
            ):
                return "older"
            if TRAITS[k].kind == "counter" and old and v < old["value"]:
                self.counter_drops += 1
                if (
                    d.get("counter", self.cfg.get("extensions", {}).get("counter", "observe"))
                    == "hold"
                ):
                    return "lower_counter"
            if not event:
                if stamp != "edge_event":
                    self.db.execute(
                        "replace into source_clock values(?,?,?,?)", (i, k, at, json.dumps(v))
                    )
                self.confirmed[(i, k)] = checked or 0
                self.db.execute(
                    "replace into samples values(?,?,?,?,?,?,?)",
                    (i, k, json.dumps(v), at, now, stamp, self.run),
                )
                self.unavailable.discard((i, k))
                expected = v
                if k == "shade" and v == "closed":
                    expected = "close"
                self.db.execute(
                    """update requests set status='observed' where id=? and k=? and val=?
                    and status='sent' and at<=? and at>=?""",
                    (i, k, json.dumps(expected), at, now - 30),
                )
        self.changes += 1
        self.last_update = now
        return "event" if event else "accepted"

    def command(self, origin, i, k, v, token):
        d = self.devices.get(i)
        now = self.clock()
        if (
            self.cfg.get("mode") != "active"
            or origin not in ("st", "ha")
            or not d
            or d["origin"] == origin
        ):
            raise ValueError("commands disabled")
        if (
            k not in d.get("write", [])
            or d.get("protected")
            or not isinstance(token, str)
            or not 1 <= len(token) <= 160
        ):
            raise ValueError("command not allowed")
        v = value_of(k, v, command=True)
        if self.db.execute("select 1 from requests where token=?", (token,)).fetchone():
            return "duplicate"
        current = self.get(i, k)
        if not current or not current["fresh"] or now - current["checked"] > 300:
            raise ValueError("need current source state")
        if d["origin"] == "st" and now - self.last_edge > 20:
            raise ValueError("hub offline")
        if v == current["value"] or (
            k == "shade" and v == "close" and current["value"] == "closed"
        ):
            return "unchanged"
        self.clean()
        if self.db.execute(
            "select 1 from requests where id=? and k=? and status in ('pending','sent')",
            (i, k),
        ).fetchone():
            return "busy"
        with self.db:
            self.db.execute(
                "insert into requests values(?,?,?,?,?,?)",
                (token, i, k, json.dumps(v), now, "pending"),
            )
        return "pending"

    def color(self, origin, i, values, token):
        if not isinstance(values, (tuple, list)) or len(values) != 2:
            raise ValueError("two color channels required")
        keys = ("hue", "saturation")
        for k, v in zip(keys, values):
            value_of(k, v, command=True)
            reading = self.get(i, k)
            if not reading or not reading["fresh"] or self.clock() - reading["checked"] > 300:
                raise ValueError("stale color")
        if any(
            self.db.execute("select 1 from requests where token=?", (token + k,)).fetchone()
            for k in keys
        ):
            return "duplicate"
        if self.db.execute(
            "select 1 from requests where id=? and k in ('hue','saturation') and status in ('pending','sent')",
            (i,),
        ).fetchone():
            return "busy"
        results = [self.command(origin, i, k, v, token + k) for k, v in zip(keys, values)]
        return "pending" if "pending" in results else "unchanged"

    def take(self, origin):
        actions = []
        now = self.clock()
        with self.db:
            for token, i, k, v, t in self.db.execute(
                "select token,id,k,val,at from requests where status='pending'"
            ).fetchall():
                device = self.devices.get(i)
                if not device or device["origin"] != origin:
                    continue
                snapshot = self.get(i, k)
                ok = (
                    0 <= now - t <= 10
                    and self.cfg.get("mode") == "active"
                    and k in device.get("write", [])
                    and not device.get("protected")
                    and snapshot
                    and snapshot["fresh"]
                    and now - snapshot["checked"] <= 300
                )
                self.db.execute(
                    "update requests set status=? where token=?",
                    ("sent" if ok else "expired", token),
                )
                if ok:
                    actions.append({"id": i, "key": k, "value": json.loads(v), "token": token})
        return actions

    def dump(self, origin):
        result = {}
        for i, d in self.devices.items():
            if d["origin"] == origin:
                result[i] = {k: self.get(i, k) for k in d["traits"]}
        return result

    def report(self):
        return {
            "mode": self.cfg.get("mode", "shadow"),
            "devices": len(self.devices),
            "accepted": self.changes,
            "last_update": self.last_update,
            "edge_seen": self.last_edge,
            "denied": self.denied,
            "ha_online": self.ha_online,
            "checked_at": self.last_check,
            "check_errors": self.check_errors,
            "counts": dict(
                self.db.execute("select status,count(*) from requests group by status")
            ),
        }
