"""MQTT discovery and state output. Only an explicitly permitted command topic is subscribed."""

import asyncio
import json
import ssl
import uuid
from pathlib import Path

from paho.mqtt import client as mqtt

from ..model import TRAITS


def discovery(cfg):
    result = {}
    prefix = "capbridge/" + cfg["instance"]
    for i, d in cfg["devices"].items():
        if d["origin"] != "st":
            continue
        ident = "capbridge_" + cfg["instance"] + "_" + i
        dev = {
            "identifiers": [ident],
            "name": d["name"],
            "manufacturer": "SmartThings Bridge",
        }
        if d.get("area"):
            dev["suggested_area"] = d["area"]
        root = prefix + "/" + i
        writable = set(d.get("write", [])) if cfg["mode"] == "active" else set()
        for k in d["traits"]:
            t = TRAITS[k]
            platform = "sensor"
            uid = ident + "_" + k
            cfgitem = {
                "unique_id": uid,
                "device": dev,
                "name": k.replace("_", " ").title(),
                "availability": [
                    {"topic": prefix + "/online"},
                    {"topic": root + "/" + k + "/online"},
                ],
                "availability_mode": "all",
                "state_topic": root + "/" + k,
            }
            if (
                k in ("hue", "saturation")
                and d.get("kind") == "light"
                and "switch" in writable
                and k in writable
            ):
                continue
            if (
                k == "level"
                and d.get("kind") == "light"
                and "switch" in writable
                and k in writable
            ):
                continue
            if (
                k == "kelvin"
                and d.get("kind") == "light"
                and "switch" in writable
                and k in writable
            ):
                continue
            if k == "position" and "shade" in writable and k in writable:
                continue
            if k == "button":
                platform = "event"
                cfgitem["event_types"] = list(t.choices)
                cfgitem["availability"] = cfgitem["availability"][:1]
            elif k in ("switch", "contact", "motion"):
                platform = "binary_sensor"
                if k == "switch" and k in writable:
                    platform = "light" if d.get("kind") == "light" else "switch"
                    cfgitem["command_topic"] = root + "/set/" + k
                cfgitem.update(payload_on=t.choices[0], payload_off=t.choices[1])
                if k != "switch":
                    cfgitem["device_class"] = "door" if k == "contact" else "motion"
                if platform == "light":
                    if "level" in writable:
                        cfgitem.update(
                            brightness_scale=100,
                            brightness_state_topic=root + "/level",
                            brightness_command_topic=root + "/set/level",
                        )
                    if "hue" in writable:
                        cfgitem.update(
                            hs_state_topic=root + "/hs",
                            hs_command_topic=root + "/set/hs",
                        )
                    if "kelvin" in writable:
                        cfgitem.update(
                            color_temp_state_topic=root + "/kelvin",
                            color_temp_kelvin=True,
                            color_temp_command_topic=root + "/set/kelvin",
                        )
            elif k == "shade" and k in writable:
                platform = "cover"
                cfgitem.update(
                    command_topic=root + "/set/shade",
                    payload_open="open",
                    payload_close="close",
                    payload_stop="pause",
                )
                if "position" in writable:
                    cfgitem.update(
                        position_topic=root + "/position",
                        set_position_topic=root + "/set/position",
                    )
            elif t.unit:
                cfgitem.update(
                    unit_of_measurement="°C" if t.unit == "C" else t.unit,
                    state_class="total_increasing" if k == "energy" else "measurement",
                )
                if k in ("temperature", "power", "energy", "battery", "humidity"):
                    cfgitem["device_class"] = k
            result[f"homeassistant/{platform}/{uid}/config"] = cfgitem
    return result


class HomeMQTT:
    def __init__(self, b):
        self.b = b
        self.cfg = b.cfg["mqtt"]
        if b.cfg.get("mode") != "active" and (
            not self.cfg.get("isolated")
            or self.cfg.get("host") not in ("localhost", "127.0.0.1", "::1")
            or self.cfg.get("port", 1883) == 1883
        ):
            raise ValueError(
                "shadow output requires a separate, explicitly isolated loopback broker"
            )
        self.root = "capbridge/" + b.cfg["instance"]
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id="capbridge-" + b.cfg["instance"],
            clean_session=True,
        )
        self.connected = False
        self.last = {}
        self.refresh_at = None
        self.loop = asyncio.get_running_loop()
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = lambda *_: self.loop.call_soon_threadsafe(self.down)
        self.client.on_message = self.on_message
        self.client.will_set(self.root + "/online", "offline", 1, True)
        self.client.reconnect_delay_set(1, 20)
        if self.cfg.get("username"):
            self.client.username_pw_set(
                self.cfg["username"],
                Path(self.cfg["password_file"]).read_text().strip(),
            )
        if self.cfg.get("ca"):
            self.client.tls_set_context(ssl.create_default_context(cafile=self.cfg["ca"]))
        elif self.cfg["host"] not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("remote MQTT requires CA")

    def start(self):
        self.client.connect_async(self.cfg["host"], self.cfg.get("port", 1883), 30)
        self.client.loop_start()

    def down(self):
        self.refresh_at = None
        self.connected = False
        self.last.clear()

    def on_connect(self, client, userdata, flags, code, props):
        if not code.is_failure:
            self.loop.call_soon_threadsafe(self.up)

    def up(self):
        self.connected = True
        self.last.clear()
        self.client.subscribe("homeassistant/status")
        if self.b.cfg["mode"] == "active":
            for i, d in self.b.devices.items():
                if d["origin"] == "st":
                    topics = set(d.get("write", []))
                    if "hue" in topics:
                        topics = (topics - {"hue", "saturation"}) | {"hs"}
                    for k in topics:
                        self.client.subscribe(f"{self.root}/{i}/set/{k}", 0)
        self.announce()

    def announce(self):
        if not self.connected:
            return
        # A reconnect is not permission to remove retained entities. Only
        # the explicit cleanup command may publish Discovery tombstones.
        for topic, data in discovery(self.b.cfg).items():
            self.client.publish(topic, json.dumps(data), 1, True)
        # Clients subscribe to state asynchronously after parsing Discovery.
        # Repeat the current snapshot once, never button events or commands.
        if self.refresh_at is None:
            self.refresh_at = self.loop.time() + 2
        self.last.clear()
        self.tick()
        self.client.publish(self.root + "/online", "online", 1, True)

    def on_message(self, client, userdata, msg):
        if not msg.retain and not msg.dup and len(msg.payload) <= 128:
            self.loop.call_soon_threadsafe(self.message, msg.topic, msg.payload)

    def message(self, topic, payload):
        if topic == "homeassistant/status":
            if payload == b"online":
                self.announce()
            return
        try:
            root, instance, i, action, k = topic.split("/")
            if action != "set" or root + "/" + instance != self.root:
                return
            v = payload.decode()
            if k == "hs":
                h, s = map(float, v.split(","))
                self.b.color("ha", i, [h / 3.6, s], uuid.uuid4().hex)
                return
            if TRAITS[k].bounds:
                v = float(v)
            self.b.command("ha", i, k, v, uuid.uuid4().hex)
        except (KeyError, TypeError, ValueError, OverflowError):
            return

    def tick(self):
        if not self.connected:
            return
        if self.refresh_at is not None and self.loop.time() >= self.refresh_at:
            self.refresh_at = None
            self.last.clear()
        for i, d in self.b.devices.items():
            if d["origin"] == "st":
                for k in d["traits"]:
                    if TRAITS[k].kind != "event":
                        self.publish(i, k, None)

    def publish(self, i, k, v):
        if not self.connected:
            return
        topic = self.root + "/" + i + "/" + k
        if TRAITS[k].kind == "event":
            self.client.publish(topic, json.dumps({"event_type": v}), 0, False)
            return
        a = self.b.get(i, k)
        fresh = bool(a and a["fresh"] and self.b.clock() - self.b.last_edge < 20)
        state = (a["at"] if a else 0, fresh, a["value"] if a else None)
        if self.last.get(topic) == state:
            return
        if fresh:
            self.client.publish(topic, str(a["value"]), 1, False)
            if k in ("hue", "saturation"):
                h, s = (self.b.get(i, x) for x in ("hue", "saturation"))
                if h and s and h["fresh"] and s["fresh"]:
                    self.client.publish(
                        self.root + "/" + i + "/hs",
                        str(round(h["value"] * 3.6, 4)) + "," + str(s["value"]),
                        1,
                        False,
                    )
        self.client.publish(topic + "/online", "online" if fresh else "offline", 1, False)
        self.last[topic] = state

    def stop(self):
        if self.connected:
            self.client.publish(self.root + "/online", "offline", 1, True).wait_for_publish(2)
        self.client.disconnect()
        self.client.loop_stop()
