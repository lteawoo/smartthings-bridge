"""Refresh an owned SmartThings candidate file. No commands or automatic removals."""

import json
import subprocess
import time
from pathlib import Path

from .adapters.rules import cli, sync
from .guided import candidates, parse_config, read, write


def refresh(opts):
    cfg = parse_config(read(Path(opts.config)))
    raw = cli(opts.cli, ["devices", "-l", cfg["location"]])
    if not isinstance(raw, list):
        raise TypeError("expected device list")
    items = [
        {k: d[k] for k in ("type", "name", "label", "deviceId", "components") if k in d}
        for d in raw
    ]
    path = opts.output
    origin = {"instance": cfg["instance"], "location": cfg["location"]}
    old = {}
    if path.exists():
        old = json.loads(read(path, 2**25))
        if old.get("watch") != origin or set(old) != {"watch", "st"}:
            raise ValueError("use a dedicated watch output")
    data = {"watch": origin, "st": items}
    report = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    if len(report) > 2**25:
        raise ValueError("inventory too large")
    total = len(list(candidates(report)))
    if old != data:
        write(path, report)
    print("supported components", total, flush=True)
    if opts.driver:
        changes = sync(cfg, opts.driver, opts.cli, opts.journal, apply=opts.apply)
        print(
            {key: sum(op == key for op, _ in changes) for key in ["keep", "add", "remove"]},
            flush=True,
        )


def watch_devices(opts):
    if (
        (opts.interval and opts.interval < 60)
        or bool(opts.driver) != bool(opts.journal)
        or (opts.apply and not opts.driver)
    ):
        raise ValueError("use --driver with --journal and an interval of at least 60 seconds")
    paths = [Path(opts.config), opts.output] + ([opts.journal] if opts.journal else [])
    if len({p.resolve() for p in paths}) != len(paths):
        raise ValueError("separate paths required")
    while True:
        try:
            refresh(opts)
        except (
            ValueError,
            TypeError,
            OSError,
            KeyError,
            RuntimeError,
            subprocess.TimeoutExpired,
        ):
            if not opts.interval:
                raise
            print(
                "Refresh failed. Check CLI access, location and device bindings. Retrying.",
                flush=True,
            )
        if not opts.interval:
            return
        time.sleep(opts.interval)


def retired(before, current):
    from .adapters.mqtt import discovery

    if before["instance"] != current["instance"] or before.get("mqtt") != current.get("mqtt"):
        raise ValueError("changed broker or instance")
    return sorted(set(discovery(before)) - set(discovery(current)))


def cleanup(path, apply=False):
    import asyncio
    import os
    import threading
    from types import SimpleNamespace

    from .adapters.mqtt import HomeMQTT
    from .guided import Setup

    store = Setup(path)
    fd = os.open(store.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.close(fd)
        _, _, cfg, _, previous = store.load()
        if not previous:
            raise ValueError("need matching backup")
        topics = retired(parse_config(previous), cfg)
        print("retired Discovery topics", len(topics))
        if not apply or not topics:
            return

        async def send():
            import secrets

            ep = cfg["mqtt"]
            # Use the same transport policy with a distinct client identity and no will.
            broker = HomeMQTT(
                SimpleNamespace(cfg={**cfg, "instance": "cleanup" + secrets.token_hex(6)})
            )
            client = broker.client
            client.will_clear()
            ready = threading.Event()

            def up(c, user, flags, code, props):
                if not code.is_failure:
                    ready.set()

            client.on_connect = up
            client.on_disconnect = None
            client.connect(ep["host"], ep.get("port", 1883))
            client.loop_start()
            try:
                if not ready.wait(8):
                    raise TimeoutError("check MQTT login")
                for topic in topics:
                    result = client.publish(topic, b"", qos=1, retain=True)
                    result.wait_for_publish(timeout=5)
                    if not result.is_published():
                        raise TimeoutError("cleanup incomplete")
            finally:
                client.disconnect()
                client.loop_stop()

        asyncio.run(send())
    finally:
        store.lock.unlink(missing_ok=True)
