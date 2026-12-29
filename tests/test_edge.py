"""Execute the generated driver with fake Edge sockets and a real Python endpoint."""

import json
import tempfile
import time
import unittest
from datetime import UTC
from pathlib import Path

import yaml
from lupa.lua54 import LuaRuntime, lua_type
from test_core import demo

from capbridge.adapters.edgepack import generate
from capbridge.adapters.ha import HomeAssistant, service
from capbridge.adapters.rules import plans
from capbridge.core import Bridge
from capbridge.service import Endpoint


class Driver(unittest.TestCase):
    def test_lua(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "root").write_text("-----BEGIN CERTIFICATE-----\nfixture")
            cfg = demo()
            cfg.update(
                mode="active",
                ha={"url": "ws://127.0.0.1"},
                enroll_until=time.time() + 900,
            )
            cfg["devices"]["lamp"]["write"] = ["switch", "level", "kelvin"]
            cfg["devices"]["shade"]["write"] = ["position"]
            for outlet, domain in (("control", "switch"), ("display", "binary_sensor")):
                cfg["devices"][outlet] = {
                    "origin": "ha",
                    "name": outlet.title(),
                    "traits": ["switch", "power", "energy"],
                    "entities": {
                        "switch": f"{domain}.{outlet}",
                        "power": f"sensor.{outlet}_power",
                        "energy": f"sensor.{outlet}_energy",
                    },
                    "write": ["switch"] if domain == "switch" else [],
                }
            mapping = generate(cfg, path / "driver", path / "root")
            b = Bridge(cfg)
            self.addCleanup(b.close)
            edge = Endpoint(b)
            ha = HomeAssistant(b, edge)
            b.ha_online = True
            from datetime import datetime

            now = datetime.now(UTC).isoformat()
            for entity, v, a in [
                ("sensor.room_temperature", "20.4", {"unit_of_measurement": "°C"}),
                ("sensor.room_humidity", "47", {"unit_of_measurement": "%"}),
                ("light.study", "on", {"brightness": 204, "color_temp_kelvin": 2800}),
                ("cover.blind", "open", {"current_position": 70}),
                ("binary_sensor.display", "on", {}),
                ("sensor.display_power", "0", {"unit_of_measurement": "W"}),
                ("sensor.display_energy", "100", {"unit_of_measurement": "Wh"}),
                ("switch.control", "off", {}),
                ("sensor.control_power", "7", {"unit_of_measurement": "W"}),
                ("sensor.control_energy", "2.5", {"unit_of_measurement": "kWh"}),
                ("event.remote", "now", {"event_type": "double"}),
            ]:
                ha.update(
                    {"entity_id": entity, "state": v, "attributes": a, "last_updated": now}
                )
            lua = LuaRuntime(
                unpack_returned_tuples=True,
                register_eval=False,
                register_builtins=False,
            )

            def decode(s):
                return lua.table_from(json.loads(s), recursive=True)

            def convert(val):
                return (
                    {k: convert(v) for k, v in val.items()} if lua_type(val) == "table" else val
                )

            commands = []

            def call(token, raw):
                body = json.loads(raw)
                if body["op"] == "command":
                    commands.append(body["id"])
                return json.dumps(edge.packet(cfg["hub"], token, body))

            g = lua.globals()
            g.http = call
            g.decode = decode
            g.encode = lambda t: json.dumps(convert(t))
            lua.execute(r"""
              package.preload['st.json']=function() return {decode=decode,encode=encode} end
              package.preload['st.driver']=function() return function(_,handlers)
                driver={handlers=handlers,datastore={save=function() end},devices={},events={}}
                function driver:run() end
                function driver:get_devices() return self.devices end
                function driver:try_create_device(d)
                  function d:emit_event(e) driver.events[self.device_network_id.."/"..e.key]=e.v end
                  function d:online() self.connected=true end
                  function d:offline() self.connected=false end
                  table.insert(self.devices,d)
                end
                return driver
              end end
              package.preload['st.capabilities']=function()
                return setmetatable({},{__index=function(_,cap)
                  return setmetatable({},{__index=function(_,attr)
                    return function(x) return {key=attr,v=type(x)=="table" and x.value or x} end
                  end})
                end})
              end
              package.preload['cosock']=function() return {spawn=function(f) worker=coroutine.create(f) end} end
              package.preload['cosock.ssl']=function()
                return {wrap=function(c,cfg) assert(cfg.verify=="peer" and cfg.cafile:find("fixture"));return c end}
              end
              package.preload['cosock.socket']=function()
                return {sleep=function() coroutine.yield() end,tcp=function()
                  local c={}
                  function c:connect(h,p) return true end
                  function c:settimeout() end
                  function c:dohandshake() return true end
                  function c:send(body)
                    self.body=http(body:match("Authorization: ([^\r]+)"),body:match("\r\n\r\n(.+)$"))
                    self.h={"HTTP/1.1 200 OK","Content-Type: application/json","Content-Length: "..#self.body,""}
                    return #body
                  end
                  function c:receive(n) if n=="*l" then return table.remove(self.h,1) end;return self.body end
                  function c:close() end
                  return c
                end}
              end
              function step() assert(coroutine.resume(worker)) end
              function act(i,cap,cmd,args)
                driver.handlers.capability_handlers[cap][cmd](driver,driver.devices[i],{component="main",command=cmd,args=args or {}})
              end
            """)
            lua.execute((path / "driver/src/init.lua").read_text(encoding="utf-8"))
            lua.execute("driver.handlers.discovery(driver);for n=1,7 do step() end")
            self.assertEqual(len(g.driver.devices), len(mapping["nodes"]))
            self.assertEqual(g.driver.events["capbridge-demo-mirror-climate/temperature"], 20.4)
            self.assertEqual(g.driver.events["capbridge-demo-mirror-lamp/level"], 80)
            self.assertEqual(g.driver.events["capbridge-demo-mirror-shade/shadeLevel"], 70)
            lua.execute(
                'act(1,"example123.bridgeInput","receiveNumber",{feature="power",reading=17.3})'
            )
            self.assertEqual(b.get("meter", "power")["value"], 17.3)
            lua.execute(
                'act(3,"switchLevel","setLevel",{level=30}); act(4,"windowShadeLevel","setShadeLevel",{shadeLevel=20})'
            )
            self.assertEqual(
                [(a["key"], a["value"]) for a in b.take("ha")],
                [("level", 30), ("position", 20)],
            )
            self.assertFalse(b.take("ha"))

            # Two metered HA devices produce separate, single-component mirrors.
            nodes = {row["dni"]: pos for pos, row in enumerate(mapping["nodes"], 1)}
            commands.clear()
            for alias, expected in [("display", ("on", 0, 0.1)), ("control", ("off", 7, 2.5))]:
                dni = "capbridge-demo-mirror-" + alias
                profile = path / "driver" / "profiles" / (dni + ".yml")
                components = yaml.safe_load(profile.read_text(encoding="utf-8"))["components"]
                self.assertEqual(len(components), 1)
                self.assertEqual(
                    {c["id"] for c in components[0]["capabilities"]},
                    {"switch", "powerMeter", "energyMeter"},
                )
                actual = tuple(
                    g.driver.events[dni + "/" + k] for k in ("switch", "power", "energy")
                )
                self.assertEqual(actual, expected)
            display = nodes["capbridge-demo-mirror-display"]
            control = nodes["capbridge-demo-mirror-control"]
            self.assertIn("[status]", g.driver.devices[display].label)
            lua.execute(f'act({display},"switch","off")')
            self.assertFalse(commands)
            lua.execute(f'act({control},"switch","on")')
            self.assertEqual(commands, ["control"])
            (request,) = b.take("ha")
            self.assertEqual(request["id"], "control")
            action = service(b.devices[request["id"]], request["key"], request["value"])
            self.assertEqual(action["service"], "turn_on")
            self.assertEqual(action["service_data"], {"entity_id": "switch.control"})
            ha.update({"entity_id": "binary_sensor.display", "state": "unavailable"})
            lua.execute("step()")
            self.assertFalse(g.driver.devices[display].connected)
            self.assertTrue(g.driver.devices[control].connected)
            ha.update(
                {"entity_id": "binary_sensor.display", "state": "on", "last_updated": now}, True
            )
            lua.execute("step()")
            self.assertTrue(g.driver.devices[display].connected)
            ha.update({"entity_id": "switch.control", "state": "unavailable"})
            lua.execute("step()")
            self.assertFalse(g.driver.devices[control].connected)

            # A newly discovered, read-only outlet may reuse the control profile.
            b.register_mirrors(
                {
                    "extra": {
                        "origin": "ha",
                        "name": "Extra",
                        "traits": ["switch", "power", "energy"],
                        "entities": {
                            "switch": "binary_sensor.extra",
                            "power": "sensor.extra_w",
                            "energy": "sensor.extra_kwh",
                        },
                        "protected": True,
                    }
                }
            )
            ha.refresh()
            ha.update({"entity_id": "binary_sensor.extra", "state": "off", "last_updated": now})
            lua.execute("step()")
            extra = len(g.driver.devices)
            self.assertEqual(extra, len(mapping["nodes"]) + 1)
            self.assertIn("[status]", g.driver.devices[extra].label)
            self.assertTrue(g.driver.devices[extra].connected)
            self.assertEqual(g.driver.devices[extra].profile, g.driver.devices[control].profile)
            lua.execute(f'act({extra},"switch","on")')
            self.assertEqual(commands, ["control"])

    def test_typed_rules(self):
        cfg = demo()
        d = cfg["devices"]["meter"]
        cfg["input_cap"] = "example123.bridgeInput"
        d["traits"] = [
            "temperature",
            "humidity",
            "battery",
            "button",
            "contact",
            "motion",
        ]
        from capbridge.adapters.smartthings import TRAITS

        def component(caps):
            return [{"id": "main", "capabilities": [{"id": k} for k in caps]}]

        src = {
            "deviceId": d["device"],
            "type": "ZIGBEE",
            "locationId": "loc",
            "components": component([TRAITS[k].capability for k in d["traits"]]),
        }
        sink = {
            "deviceId": "20000000-0000-4000-8000-000000000002",
            "type": "LAN",
            "locationId": "loc",
            "lan": {"driverId": "drv", "networkId": "capbridge-demo-input"},
            "components": component([cfg["input_cap"]]),
        }
        rows = plans(cfg, [src, sink], "drv")
        self.assertEqual(len(rows), 6)
        for row in rows:
            for step in row["actions"]:
                target = step["if"]["then"][0]["command"]
                self.assertEqual(target["devices"], [sink["deviceId"]])
        sink["locationId"] = "elsewhere"
        with self.assertRaises(ValueError):
            plans(cfg, [src, sink], "drv")
