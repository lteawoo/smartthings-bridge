"""Read-only migration rehearsal. No MQTT client or publishing permissions required."""

import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path

from .model import TRAITS, validate, value_of

OBSERVED = ("switch", "energy", "power")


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
        if k not in devices[alias]["traits"] or k not in OBSERVED:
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
        # The receiver can accept an event before the first monitor tick.
        checks = online = samples = denied = boots = 0
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='windows'"
        ).fetchone():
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
        # Edge timestamps are assigned by the driver, not by the physical device.
        # A repeated value in the same second need not be a transport duplicate.
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """WITH readings AS (
                SELECT id, k, at, seen, rowid AS sequence,
                       CASE WHEN k='switch' THEN val ELSE cast(val AS REAL) END AS val
                FROM evidence
            ), arrivals AS (
                SELECT id, k, at, seen, val,
                       lag(at) OVER w AS prior_at, lag(val) OVER w AS prior_val,
                       seen - lag(seen) OVER w AS gap
                FROM readings
                WINDOW w AS (PARTITION BY id,k ORDER BY seen,sequence)
            )
            SELECT id AS alias, k AS trait, count(*) AS count,
                   min(at) AS first, max(at) AS last, max(seen) AS last_received,
                   avg(gap) AS mean_gap_seconds, max(gap) AS max_gap_seconds,
                   min(seen-at) AS min_clock_offset_seconds,
                   max(seen-at) AS max_clock_offset_seconds,
                   count(CASE WHEN at < prior_at THEN 1 END) AS edge_time_reversals,
                   count(CASE WHEN at = prior_at AND val = prior_val THEN 1 END)
                       AS repeated_reports,
                   count(CASE WHEN at = prior_at AND val != prior_val THEN 1 END)
                       AS same_second_changes,
                   count(CASE WHEN k='energy' AND val < prior_val
                              THEN 1 END) AS energy_decreases,
                   max(CASE WHEN k='energy' AND val < prior_val THEN prior_val-val END)
                       AS largest_decrease_kwh
            FROM arrivals GROUP BY id,k ORDER BY id,k"""
        )
        summary["events"] = [dict(row) for row in rows]
        recorded = {(row["alias"], row["trait"]) for row in summary["events"]}
        summary["unobserved"] = [
            {"alias": alias, "trait": trait}
            for alias, device in cfg["devices"].items()
            if device["origin"] == "st"
            for trait in device["traits"]
            if trait in OBSERVED and (alias, trait) not in recorded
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
            source = row.get("source")
            if not source or source.get("value") is None:
                rows.append({**row, "candidate": None})
                continue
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
