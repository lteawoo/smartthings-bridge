"""Isolated HA integration test. Run with --network none in the Home Assistant image and a broker sharing only loopback."""

import asyncio
import logging
import os
import tempfile

if os.environ.get("CAPBRIDGE_DISPOSABLE_HA") != "1" or set(os.listdir("/sys/class/net")) != {
    "lo"
}:
    raise SystemExit("use only an isolated HA process with a private loopback broker")
from homeassistant import bootstrap, core


class Summary(logging.Handler):
    def emit(self, record):
        if record.exc_info:
            print("HA", record.name, str(record.exc_info[1])[:100])
        else:
            print("HA", record.getMessage()[:130])


logging.basicConfig(level=logging.WARNING, handlers=[Summary()])


async def run():
    with tempfile.TemporaryDirectory() as wd:
        from pathlib import Path

        Path(wd, "configuration.yaml").write_text("homeassistant: {}")
        hass = core.HomeAssistant(wd)
        bootstrap.loader.async_setup(hass)
        hass.config.skip_pip = True
        try:
            h = await bootstrap.async_from_config_dict(
                {
                    "homeassistant": {
                        "name": "Bridge test",
                        "latitude": 0,
                        "longitude": 0,
                        "elevation": 1,
                        "unit_system": "metric",
                        "time_zone": "UTC",
                    }
                },
                hass,
            )
            assert h
            await hass.async_start()
            flow = await hass.config_entries.flow.async_init("mqtt", context={"source": "user"})
            for step in range(5):
                print(
                    flow["type"],
                    flow.get("step_id"),
                    flow.get("errors"),
                    list(getattr(flow.get("data_schema"), "schema", [])),
                    flush=True,
                )
                if flow["type"] == "create_entry":
                    break
                if flow["type"] == "menu":
                    print(flow["menu_options"])
                    break
                if flow["type"] != "form":
                    break
                flow = await hass.config_entries.flow.async_configure(
                    flow["flow_id"],
                    {
                        "broker": "127.0.0.1",
                        "port": 21883,
                        "other_settings": {
                            "set_client_cert": False,
                            "set_ca_cert": "off",
                        },
                    },
                )
            await hass.async_block_till_done()
            import time

            from capbridge.adapters.mqtt import HomeMQTT
            from capbridge.core import Bridge

            cfg = {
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
            b = Bridge(cfg)
            broker = HomeMQTT(b)
            b.last_edge = time.time()
            broker.start()
            try:
                await asyncio.sleep(3)
                values = {
                    "switch": "on",
                    "power": 17.2,
                    "energy": 1.23,
                    "temperature": 21.6,
                    "humidity": 47,
                    "battery": 84,
                    "level": 60,
                    "kelvin": 3000,
                    "shade": "open",
                    "position": 75,
                    "button": "pushed",
                    "contact": "closed",
                    "motion": "active",
                }
                for i, d in b.devices.items():
                    for k in d["traits"]:
                        v = values[k]
                        b.ingest("st", i, k, v, time.time(), i + k)
                        broker.publish(i, k, v)
                await asyncio.sleep(2)
                await hass.async_block_till_done()
                states = [
                    (s.entity_id, s.state, s.attributes.get("event_type"))
                    for s in hass.states.async_all()
                    if s.entity_id.split(".")[0]
                    in ("sensor", "binary_sensor", "light", "cover", "event", "switch")
                    and not s.entity_id.startswith(
                        ("sensor.sun", "event.backup", "sensor.backup")
                    )
                ]
                print(
                    "broker",
                    broker.connected,
                    "mqtt",
                    [(x.state.value) for x in hass.config_entries.async_entries("mqtt")],
                )
                print("STATES", states, flush=True)
                got = {i: (s, v) for i, s, v in states}
                assert len(got) == 11 and got["event.test_button_button"][1] == "pushed"
                assert (
                    hass.states.get("cover.test_shade_shade").attributes["current_position"]
                    == 75
                )
                assert (
                    abs(
                        hass.states.get("light.test_lamp_switch").attributes["brightness"] - 153
                    )
                    <= 1
                )
                assert (
                    hass.states.get("light.test_lamp_switch").attributes["color_temp_kelvin"]
                    == 3000
                )
                assert got["sensor.test_meter_energy"][0] == "1.23"
                await hass.services.async_call(
                    "switch",
                    "turn_off",
                    {"entity_id": "switch.test_meter_switch"},
                    blocking=True,
                )
                await hass.services.async_call(
                    "cover",
                    "set_cover_position",
                    {"entity_id": "cover.test_shade_shade", "position": 45},
                    blocking=True,
                )
                await hass.services.async_call(
                    "light",
                    "turn_on",
                    {"entity_id": "light.test_lamp_switch", "brightness_pct": 40},
                    blocking=True,
                )
                await asyncio.sleep(1)
                outgoing = b.take("st")
                print(
                    "Actions",
                    [(t["id"], t["key"], t["value"]) for t in outgoing],
                    flush=True,
                )
                assert {t["key"] for t in outgoing} == {"switch", "position", "level"}
                assert not b.take("st")
                for t in outgoing:
                    b.ingest("st", t["id"], t["key"], t["value"], time.time(), t["token"])
                    broker.publish(t["id"], t["key"], t["value"])
                await asyncio.sleep(1)
                print("Confirmed", b.report()["counts"], flush=True)
                assert b.report()["counts"].get("observed") == 3
                assert hass.states.get("switch.test_meter_switch").state == "off"
                assert (
                    hass.states.get("cover.test_shade_shade").attributes["current_position"]
                    == 45
                )
            finally:
                broker.stop()
                b.close()
        finally:
            await hass.async_stop()


asyncio.run(run())
