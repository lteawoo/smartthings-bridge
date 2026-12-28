"""Run in the same disposable network as an externally restarted test broker."""

import os

if os.environ.get("CAPBRIDGE_DISPOSABLE_HA") != "1" or set(os.listdir("/sys/class/net")) != {
    "lo"
}:
    raise SystemExit("requires isolated broker and test runtime")
import asyncio
import time

from capbridge.adapters.mqtt import HomeMQTT
from capbridge.core import Bridge


async def main():
    b = Bridge(
        {
            "mode": "active",
            "instance": "lab",
            "mqtt": {"host": "127.0.0.1", "port": 21883},
            "devices": {
                "meter": {
                    "origin": "st",
                    "name": "Test meter",
                    "device": "sim0",
                    "kind": "meter",
                    "traits": ["switch", "power", "energy"],
                    "write": ["switch"],
                },
                "room": {
                    "origin": "st",
                    "name": "Test room",
                    "device": "sim1",
                    "kind": "room",
                    "traits": ["temperature", "humidity", "battery"],
                    "write": [],
                },
                "lamp": {
                    "origin": "st",
                    "name": "Test lamp",
                    "device": "sim2",
                    "kind": "light",
                    "traits": ["switch", "level", "kelvin"],
                    "write": ["switch", "level", "kelvin"],
                },
                "shade": {
                    "origin": "st",
                    "name": "Test shade",
                    "device": "sim3",
                    "kind": "shade",
                    "traits": ["shade", "position"],
                    "write": ["shade", "position"],
                },
                "button": {
                    "origin": "st",
                    "name": "Test button",
                    "device": "sim4",
                    "kind": "button",
                    "traits": ["button"],
                    "write": [],
                },
                "door": {
                    "origin": "st",
                    "name": "Test door",
                    "device": "sim5",
                    "kind": "door",
                    "traits": ["contact"],
                    "write": [],
                },
                "pir": {
                    "origin": "st",
                    "name": "Test pir",
                    "device": "sim6",
                    "kind": "pir",
                    "traits": ["motion"],
                    "write": [],
                },
            },
        }
    )
    m = HomeMQTT(b)
    m.start()

    async def until(value):
        async with asyncio.timeout(35):
            while m.connected != value:
                await asyncio.sleep(0.05)

    try:
        await until(True)
        for k in range(3):
            print("ready", k, flush=True)
            await until(False)
            t = time.monotonic()
            await until(True)
            print("reconnected", k, round(time.monotonic() - t, 2), flush=True)
            assert not b.take("st")
        print("done", flush=True)
    finally:
        m.stop()
        b.close()


asyncio.run(main())
