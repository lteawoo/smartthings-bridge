"""Execute the generated driver with fake Edge sockets and a real Python endpoint."""

import json
import tempfile
import time
import unittest
from datetime import UTC
from pathlib import Path

from lupa.lua54 import LuaRuntime, lua_type
from test_core import demo

from capbridge.adapters.edgepack import generate
from capbridge.adapters.ha import HomeAssistant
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

            def call(token, raw):
                return json.dumps(edge.packet(cfg["hub"], token, json.loads(raw)))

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
