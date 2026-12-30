local original=package.path
package.path="src/runtime/?.lua;src/ui/?.lua;"..original
local Session=require("host_session")
local Model=require("menu_model")
package.path=original

local function graphics()
    local g={state="host",depth=0,clears=0}
    function g.newFont(n) return n end
    function g.getDimensions() return 1160,760 end
    function g.getCanvas() return g.canvas end
    function g.push(mode) assert(mode=="all" and g.depth==0); g.saved=g.state; g.depth=1 end
    function g.pop() assert(g.depth==1); g.state=g.saved; g.depth=0 end
    for _,name in ipairs({"origin","setScissor","setShader","setBlendMode","setColorMask",
        "setWireframe","setStencilTest","setDepthMode","setLineWidth","setColor","setFont",
        "translate","scale"}) do g[name]=function() g.state="overlay" end end
    function g.printf() if g.fail then error("render failure") end end
    function g.rectangle() end
    function g.clear() g.clears=g.clears+1 end
    return g
end
local approval=string.rep("a",64)
local function setup()
    local client={view={mode="persistent",runtime_allowed=false,profile="default",
        plan_status="plan_valid",profiles={"default"},mods={{id="test.core",name="Core",version="1",
        status="Requested",installed=true,order="1",requested=true,description="",config="{}"}},
        history={},backups={},plan={},errors={},settings={},compatibility="not_checked",build="",message="Ready"}}
    function client.refresh() return true end
    local forwarded=false
    local g=graphics()
    local now=approval
    local options={contract_version=1,host_kind="independent",runtime_allowed=false,profile="default",
        approval_sha256=approval,current_approval=function() return now end,
        packages={{id="test.core",requires={},config={},source=[[
          return {on_load=function(api)
            api.log("info","loaded")
            api.subscribe("host.frame",function() api.log("info","frame") end)
            api.subscribe("wave.started",function(e) api.log("info","wave "..e.number) end)
          end,on_unload=function(api) api.log("info","unloaded") end}
        ]]}}}
    function client.send() forwarded=true; return true end
    local a=Session.new(client,g,options)
    return a,client,g,options,function(v) now=v end,function() return forwarded end
end
local count=0
local function test(name,fn) fn(); count=count+1; print("PASS "..name) end
local function logs(a)
    local out={}
    for _,e in ipairs(a.report().package_runtime.logs) do out[#out+1]=e.message end
    return table.concat(out,";")
end

test("combined host rejects game mode, unapproved or mismatched plans",function()
    local _,c,g,o=setup()
    o.host_kind="slotbound"; assert(not pcall(Session.new,c,g,o))
    o.host_kind="independent"; o.runtime_allowed=true; assert(not pcall(Session.new,c,g,o))
    o.runtime_allowed=false; c.view.mods[1].order="2"; assert(not pcall(Session.new,c,g,o))
end)
test("combined host requires current approval before executing any Lua",function()
    local a,_,_,_,set=setup(); set(false)
    assert(not a.start() and a.report().phase=="faulted" and logs(a)=="")
end)
test("combined package lifecycle and explicit host event delivery",function()
    local a,c,g=setup()
    assert(not a.emit("wave.started",{number=1}) and a.start())
    assert(not a.start() and a.update(.01) and a.set_state({wave=1}))
    assert(a.emit("wave.started",{number=1}))
    assert(a.keypressed("f10",false) and a.draw() and g.state=="host" and g.depth==0)
    assert(a.keypressed("escape",false) and a.shutdown() and a.shutdown())
    assert(logs(a)=="loaded;frame;wave 1;unloaded")
    assert(a.report().phase=="stopped" and not a.report().runtime_allowed)
end)
test("changed approval unloads scripts but leaves manager usable",function()
    local a,_,_,_,set=setup(); assert(a.start())
    set(string.rep("b",64)); assert(a.update(.1))
    assert(a.report().phase=="review_required" and logs(a)=="loaded;unloaded")
    assert(a.keypressed("f10",false) and a.draw())
    assert(not a.emit("wave.started",{number=2}))
    set(approval)
    assert(not a.start() and a.update(.1) and logs(a)=="loaded;unloaded")
    assert(a.shutdown())
end)
test("manager command unloads before transport is called",function()
    local a,c=setup(); assert(a.start())
    local observed
    c.send=function(command,args) observed=logs(a); return command=="unrequest" and args[1]=="test.core" end
    assert(a.keypressed("f10",false) and a.draw())
    assert(a.mousepressed(820,490,1))
    assert(observed=="loaded;unloaded" and a.report().phase=="review_required")
    assert(a.is_open() and a.shutdown())
end)
test("manager authorization flag or draw error faults and stops packages",function()
    local a,c=setup(); assert(a.start()); c.view.runtime_allowed=true
    assert(not a.update(.1) and a.report().phase=="faulted" and logs(a)=="loaded;unloaded")
    local b,_,g=setup(); assert(b.start() and b.keypressed("f10",false))
    g.fail=true; assert(not b.draw() and b.report().phase=="faulted" and logs(b)=="loaded;unloaded")
    assert(g.depth==0 and g.state=="host")
end)
test("manager plan changes revoke activation before frame delivery",function()
    local a,c=setup(); assert(a.start()); c.view.profile="other"
    assert(a.update(.1) and a.report().phase=="review_required" and logs(a)=="loaded;unloaded")
end)
assert(count==7)
print("PASS: "..count.." combined host lifecycle tests")

-- Real persistent mailbox and reviewed installed packages; only graphics is a
-- stub. The caller polls the ordinary manager service after the menu action.
return function(mailbox,packages,sha,profile,current)
    local client=Model.new(mailbox,"persistent")
    assert(client.refresh())
    local a=Session.new(client,graphics(),{contract_version=1,host_kind="independent",
        runtime_allowed=false,profile=profile,approval_sha256=sha,packages=packages,
        current_approval=function() return current() end})
    assert(a.start())
    assert(a.emit("wave.started",{number=2}))
    assert(a.keypressed("f10",false) and a.draw())
    assert(a.mousepressed(300,300,1) and a.draw()) -- select Hello
    assert(a.mousepressed(820,490,1)) -- unrequest Hello
    local r=a.report()
    assert(r.phase=="review_required" and r.package_runtime.phase=="stopped" and client.pending)
    assert(r.package_runtime.plugins[1].status=="stopped" and r.package_runtime.plugins[2].status=="stopped")
    assert(logs(a):find("Wave 2: 7 notices",1,true))
    return a,client
end
