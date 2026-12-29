-- CAPBRIDGE Edge. Connect only to the per-install TLS root, never follow redirects.
local Driver=require "st.driver"
local caps=require "st.capabilities"
local json=require "st.json"
local cosock=require "cosock"
local socket=require "cosock.socket"
local function tls() return require "cosock.ssl" end
local cfg=json.decode([==[__CONFIG__]==])
local function rpc(driver,data)
  local text=json.encode(data)
  local client=assert(socket.tcp())
  local ok,res=pcall(function()
    client:settimeout(5)
    assert(client:connect(cfg.host,cfg.port))
    client=assert(tls().wrap(client,{mode="client",protocol="any",verify="peer",options="all",cafile=cfg.ca}))
    client:settimeout(5)
    assert(client:dohandshake())
    local key=driver.datastore.key or "enroll"
    local headers={"POST /edge HTTP/1.1","Host: "..cfg.host,"Connection: close",
      "Content-Type: application/json","Authorization: Bearer "..key,"Content-Length: "..#text,"",text}
    assert(client:send(table.concat(headers,"\r\n")))
    local status=assert(client:receive("*l"))
    if not status:match("^HTTP/1%.[01] 200 ") then error("request rejected") end
    local length
    for _=1,32 do
      local h=assert(client:receive("*l"))
      if h=="" then break end
      length=length or tonumber(h:lower():match("^content%-length:%s*(%d+)"))
    end
    assert(length and length>0 and length<=131072)
    return json.decode(assert(client:receive(length)))
  end)
  pcall(function() client:close() end)
  if not ok then error(res) end
  return res
end
local function enroll(driver)
  if driver.datastore.key then return end
  local response=rpc(driver,{op="enroll",instance=cfg.instance})
  assert(type(response.key)=="string" and #response.key>=32)
  driver.datastore.key=response.key
  driver.datastore:save()
end
local pending,last={},{}
local function identity(dev)
  if cfg.bootstrap and dev.label==cfg.bootstrap then return cfg.master end
  return dev.device_network_id
end
local function ensure(driver)
  local seen={}
  for _,dev in ipairs(driver:get_devices()) do seen[identity(dev)]=true end
  for _,row in ipairs(cfg.nodes) do
    if not seen[row.dni] and (pending[row.dni] or 0)<os.time() then
      pending[row.dni]=os.time()+90
      driver:try_create_device({type="LAN",device_network_id=row.dni,label=row.name,profile=row.profile,
        manufacturer="SmartThings Bridge",model=row.profile})
      return
    end
  end
end
local function discover(driver)
  print("CAPBRIDGE discovery")
  -- A setup error must not prevent creation of the hub's input device.
  if not driver.datastore.key and cfg.nodes[1].dni==cfg.master then
    ensure(driver)
  end
  enroll(driver)
  ensure(driver)
end
local function emit(dev,k,v)
  local f=cfg.features[k]
  local c=caps[f.capability]
  if k=="button" then
    dev:emit_event(c.button(v,{state_change=true}))
  elseif f.unit~="" then
    dev:emit_event(c[f.attribute]({value=v,unit=f.unit}))
  else dev:emit_event(c[f.attribute](v)) end
end
local function poll(driver)
  if not driver.datastore.key then
    if #driver:get_devices()==0 and (cfg.auto_enroll_until or 0)<os.time() then return end
    enroll(driver)
  end
  local r=rpc(driver,{op="sync"})
  -- A new selected mirror can reuse an installed profile with exactly the same capabilities.
  for _,row in ipairs(r.mirrors or {}) do
    local profile=cfg.layouts[row.layout]
    local dni="capbridge-"..cfg.instance.."-mirror-"..row.id:gsub("_","-")
    if profile and not cfg.mirrors[dni] then
      cfg.mirrors[dni]=row.id
      if row.outlet and row.outlet~="" then cfg.outlets[row.id]=row.outlet end
      if row.layout:find(":button") then cfg.buttons[row.id]=true end
      table.insert(cfg.nodes,{dni=dni,name=row.name,profile=profile})
    end
  end
  ensure(driver)
  for _,dev in ipairs(driver:get_devices()) do
    local dni=identity(dev)
    local id=cfg.mirrors[dni]
    if id then
      local any=false
      local row=r.rows[id] or {}
      local old=last[dni] or {}
      for k,v in pairs(row) do
        any=true
        if old[k]~=v then emit(dev,k,v) end
      end
      -- Meter values can outlive the relay. Do not show stale feedback as online.
      if cfg.outlets[id] and not row.switch then dev:offline()
      elseif any or cfg.buttons[id] then dev:online() else dev:offline() end
      last[dni]=row
      for _,e in ipairs(r.events or {}) do
        if e.id==id then emit(dev,e.key,e.value) end
      end
    elseif dni==cfg.master then
      dev:online()
    elseif cfg.relays[dni] then
      for _,a in ipairs(r.actions or {}) do
        if cfg.relays[dni]==a.id then
          local v=a.value
          if a.key=="switch" then emit(dev,"button",v=="on" and "pushed" or "held")
          elseif a.key=="shade" then emit(dev,"button",({open="pushed",close="held",pause="double"})[v])
          else emit(dev,a.key,v) end
        end
      end
    end
  end
end
local seq=0
local function receive(driver,dev,cmd)
  local dni=identity(dev)
  local args=cmd.args or {}
  local op,id,k,v
  if dni==cfg.master then
    op="sample"
    id=cfg.inputs[cmd.component or "main"]
    if cmd.command=="on" or cmd.command=="off" then k="switch"; v=cmd.command
    elseif cmd.command=="receiveNumber" or cmd.command=="receiveText" then
      k=args.feature or args[1]; v=args.reading or args[2]
    end
  elseif cfg.mirrors[dni] then
    op="command"; id=cfg.mirrors[dni]
    k=cfg.commands[cmd.command]
    if k=="switch" and cfg.outlets[id]=="status" then
      -- Standard switch presentations can offer a toggle even for a status view.
      local observed=(last[dni] or {}).switch
      if observed then emit(dev,"switch",observed) end
      return
    end
    if k=="switch" or k=="shade" then v=cmd.command
    elseif cmd.command=="setColor" and type(args.color)=="table" then
      k="hs"; v={args.color.hue,args.color.saturation}
    else v=args.level or args.temperature or args.shadeLevel or args.colorTemperature or args.hue or args.saturation or args[1] end
  end
  if not (op and id and k and v~=nil and driver.datastore.key) then return end
  seq=seq+1
  local body={op=op,id=id,key=k,value=v,at=os.time(),boot=driver.datastore.boot,seq=seq}
  for attempt=1,(op=="command" and 1 or 3) do
    local ok,reply=pcall(rpc,driver,body)
    if ok and reply.seq==body.seq then return end
    if attempt<3 and op=="sample" then socket.sleep(attempt) end
  end
  print("CAPBRIDGE delivery unconfirmed",op)
end
local handlers={}
for k,f in pairs(cfg.features) do
  for _,command in ipairs(f.commands) do
    handlers[f.capability]=handlers[f.capability] or {}
    handlers[f.capability][command]=receive
  end
end
handlers.colorControl.setColor=receive
if cfg.input_cap then
  handlers[cfg.input_cap]={receiveNumber=receive,receiveText=receive}
end
local driver=Driver("capbridge-"..cfg.instance,{
  discovery=discover,capability_handlers=handlers,
  lifecycle_handlers={init=function(_,d) last[d.device_network_id]=nil end,
    removed=function(_,d) last[d.device_network_id]=nil; pending[d.device_network_id]=os.time()+86400 end}
})
print("CAPBRIDGE started")
local function nextboot()
  driver.datastore.boot=(driver.datastore.boot or 0)+1
  driver.datastore:save()
end
nextboot()
cosock.spawn(function()
  local failures=0
  while true do
    local ok,err=pcall(poll,driver)
    if ok then failures=0
    else
      failures=failures+1
      if failures<=6 or failures%12==0 then
        local what=tostring(err):lower()
        local code="other"
        for _,name in ipairs({"certificate","timeout","module","connect","closed","handshake","rejected","permission","argument","nil value"}) do
          if what:find(name,1,true) then code=name; break end
        end
        local positions={}
        for pos in what:gmatch("init.lua:%d+") do table.insert(positions,pos) end
        print("CAPBRIDGE sync error",table.concat(positions," "),code)
      end
      if failures==4 then
        for _,d in ipairs(driver:get_devices()) do d:offline() end
        last={}
      end
    end
    socket.sleep(math.min(20,3*2^math.min(failures,3)))
  end
end,"bridge sync")
driver:run()
