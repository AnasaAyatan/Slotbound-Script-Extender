local prior=package.path
package.path="src/runtime/?.lua;src/ui/?.lua;"..prior
local Adapter=require("cooperative_adapter")
package.path=prior
local function options()
    return {contract_version=1,host_kind="independent_test",engine="love-11.5",runtime_allowed=false}
end
local function setup()
    local c={view={mode="demo",runtime_allowed=false,profiles={},mods={},history={},backups={},errors={},settings={},plan={},
        profile="default",compatibility="not_checked",build="",message="Ready",status="plan_valid"}}
    function c.refresh() return true end
    function c.send() return true end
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
    return Adapter.new(c,g,options()),c,g
end
local count=0
local function test(name,fn) fn(); count=count+1; print("PASS "..name) end
test("reject unknown contract and actual game mode",function()
    local _,c,g=setup()
    for k,v in pairs({contract_version=2,host_kind="slotbound",engine="love-12",runtime_allowed=true}) do
        local o=options(); o[k]=v
        assert(not pcall(Adapter.new,c,g,o))
    end
end)
test("reject persistent or authorizing view",function()
    local _,c,g=setup()
    c.view.mode="persistent"; assert(not pcall(Adapter.new,c,g,options()))
    c.view.mode="demo"; c.view.runtime_allowed=true
    assert(not pcall(Adapter.new,c,g,options()))
end)
test("start exactly once and no events before startup",function()
    local a=setup()
    assert(not a.update(1) and not a.keypressed("f10",false) and not a.shutdown())
    assert(a.report().phase=="new" and a.report().started==0)
    assert(a.start() and not a.start())
    assert(a.report().started==1 and a.report().plugin_status=="active")
end)
test("complete frame, modal, render and shutdown lifecycle",function()
    local a,c,g=setup()
    assert(a.start() and a.update(0.1) and not a.draw())
    assert(not a.keypressed("space",false))
    assert(a.keypressed("f10",false) and a.is_open())
    assert(a.keypressed("f10",true) and a.report().opens==1)
    assert(a.draw() and g.depth==0 and g.state=="host" and g.clears==0)
    assert(a.keypressed("escape",false) and not a.is_open())
    assert(a.shutdown() and a.shutdown())
    local r=a.report()
    assert(r.phase=="stopped" and r.started==1 and r.stopped==1 and r.frames==1)
    assert(r.opens==1 and r.closes==1 and r.draws==1 and r.plugin_status=="stopped")
    assert(r.runtime_allowed==false and not a.update(1) and not a.start())
end)
test("shutdown closes an open menu",function()
    local a=setup(); assert(a.start()); a.keypressed("f10",false)
    assert(a.shutdown() and not a.is_open())
    assert(a.report().opens==1 and a.report().closes==1)
end)
test("view revocation stops plugin and disables callbacks",function()
    local a,c=setup(); assert(a.start()); a.keypressed("f10",false)
    c.view.runtime_allowed=true
    assert(not a.update(1) and not a.is_open() and not a.draw() and not a.shutdown())
    local r=a.report(); assert(r.phase=="faulted" and r.stopped==1 and r.plugin_status=="stopped")
end)
test("invalid duration fails closed even while menu is hidden",function()
    local a=setup(); assert(a.start())
    assert(not a.update(0/0)); assert(a.report().phase=="faulted" and a.report().frames==0)
end)
test("screen target guard stops diagnostic without changing host canvas",function()
    local a,c,g=setup(); assert(a.start()); a.keypressed("f10",false)
    g.canvas={}; assert(not a.draw() and a.report().phase=="faulted" and g.canvas)
    assert(g.depth==0 and a.report().stopped==1)
end)
test("render failure restores graphics and stops diagnostic",function()
    local a,c,g=setup(); assert(a.start()); a.keypressed("f10",false); g.fail=true
    assert(not a.draw() and a.report().phase=="faulted" and g.depth==0 and g.state=="host")
    assert(a.report().draws==0 and a.report().stopped==1)
end)
test("focus loss records one transition and clears input",function()
    local a=setup(); assert(a.start()); a.keypressed("f10",false)
    assert(a.keypressed("space",false) and a.focus_lost() and a.focus_lost())
    assert(not a.keyreleased("space") and a.report().closes==1)
end)
test("report is a defensive copy and adapter has no package loader",function()
    local a=setup(); assert(a.start()); local r=a.report(); r.phase="fake"; r.started=99
    assert(a.report().phase=="running" and a.report().started==1)
    assert(a.register==nil and a.emit==nil and a.load_package==nil)
end)
assert(count==11)
print("PASS: "..count.." cooperative adapter Lua tests")

-- Optional cross-language integration check: real demo mailbox with the
-- reference main.lua and a stub graphics surface. The Python runner reads
-- the actual quit receipt; no game or graphical engine is required.
return function(mailbox)
    local _,_,g=setup()
    local old_love,old_path=love,package.path
    love={graphics=g, getVersion=function() return 11,5 end,
        window={setTitle=function() end}, event={quit=function() end}}
    package.path="src/runtime/?.lua;src/ui/?.lua;"..old_path
    dofile("sdk/native_preview/main.lua")
    love.load({mailbox,"embedded","demo"})
    love.update(0.25)
    love.keypressed("f10","f10",false)
    love.draw()
    love.keypressed("escape","escape",false)
    love.quit()
    love,package.path=old_love,old_path
end
