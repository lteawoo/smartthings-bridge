"""Read-only migration rehearsal. No MQTT client or publishing permissions required."""

import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path

from .model import TRAITS, validate, value_of


def bindings(cfg, rows):
    devices = validate(cfg)
    expected = {
        (alias, k)
        for alias, d in devices.items()
        if d["origin"] == "st"
        for k in d["traits"]
        if k in ("energy", "power")
    }
    seen = set()
    distinct = {key: set() for key in ("topic", "entity", "unique_id", "statistic")}
    for row in rows:
        pair = (row["alias"], row["trait"])
        if pair not in expected or pair in seen:
            raise ValueError("duplicate or unselected meter")
        seen.add(pair)
        for key, used in distinct.items():
            value = row[key]
            if not isinstance(value, str) or not value.strip() or value in used:
                raise ValueError("missing or shared " + key)
            used.add(value)
        if (
            row.get("command_topic")
            or any(c in row["topic"] for c in ("+", "#", "\0"))
            or row["topic"].startswith(("homeassistant/", "$"))
            or not row["entity"].startswith("sensor.")
            or row["statistic"] != row["entity"]
            or row["unit"] != TRAITS[pair[1]].unit
            or row["device_class"] != pair[1]
        ):
            raise ValueError("incompatible identity, topic or unit")
    if not expected or seen != expected:
        raise ValueError("incomplete meter selection")
    return {"bindings": len(seen), "publish": False}


def compare(cfg, rows):
    devices = validate(cfg)
    result = {}
    for row in rows:
        alias, k = row["alias"], row["trait"]
        if k not in devices[alias]["traits"] or k not in ("switch", "energy", "power"):
            raise ValueError("unselected comparison")
        values = []
        for side in ("source", "candidate"):
            item = row.get(side)
            if not item or item.get("value") is None:
                break
            at = item["at"]
            if type(at) not in (float, int) or not math.isfinite(at) or at <= 0:
                raise ValueError("invalid time")
            values.append((at, value_of(k, item["value"], item.get("unit"))))
        if len(values) != 2:
            outcome = "missing"
        elif abs(values[0][0] - values[1][0]) > 10:
            outcome = "unaligned"
        else:
            outcome = "match" if values[0][1] == values[1][1] else "difference"
        counts = result.setdefault(alias, {}).setdefault(k, {})
        counts[outcome] = counts.get(outcome, 0) + 1
    if not result:
        raise ValueError("no measurements")
    return result


def observation(cfg):
    path = Path(cfg["data"]) / "bridge.sqlite"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        checks, online, samples, denied, boots = db.execute(
            "SELECT sum(checks),sum(hub_online),sum(samples),sum(denied),sum(boots) FROM windows"
        ).fetchone()
        summary = {
            "checks": checks or 0,
            "online_checks": online or 0,
            "samples": samples or 0,
            "denied": denied or 0,
            "boots": boots or 0,
        }
        # Arrival times and event times are different clocks. Measure only
        # intervals between observed arrivals, without assuming a report rate.
        rows = db.execute(
            """WITH arrivals AS (
                SELECT id, k, at, seen,
                       seen - lag(seen) OVER (PARTITION BY id,k ORDER BY seen,rowid) AS gap
                FROM evidence
            )
            SELECT id,k,count(*),min(at),max(at),max(seen),avg(gap),max(gap)
            FROM arrivals GROUP BY id,k ORDER BY id,k"""
        )
        summary["events"] = [
            {
                "alias": i,
                "trait": k,
                "count": n,
                "first": a,
                "last": b,
                "last_received": seen,
                "mean_gap_seconds": mean,
                "max_gap_seconds": maximum,
            }
            for i, k, n, a, b, seen, mean, maximum in rows
        ]
        return summary


def evidence(b, i, k, v, at):
    if not b.cfg.get("observe_events") or b.cfg.get("mode") != "shadow":
        return
    with b.db:
        b.db.execute(
            "insert into evidence values(?,?,?,?,?)", (i, k, at, b.clock(), json.dumps(v))
        )


def reconcile_samples(cfg, doc):
    """Compare source history with nearest recorded Edge events, never merged cache."""
    rows = []
    path = Path(cfg["data"]) / "bridge.sqlite"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for row in doc:
            source = row["source"]
            at = source["at"]
            hit = db.execute(
                """select at,val from evidence where id=? and k=? and at between ? and ?
                order by abs(at-?),rowid limit 1""",
                (row["alias"], row["trait"], at - 60, at + 60, at),
            ).fetchone()
            rows.append(
                {
                    **row,
                    "candidate": {"at": hit[0], "value": json.loads(hit[1])} if hit else None,
                }
            )
    return compare(cfg, rows)
