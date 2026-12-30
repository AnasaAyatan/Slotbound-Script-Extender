local oldpath=package.path
package.path="src/ui/?.lua;"..oldpath
local Overlay=require("host_overlay")
local Model=require("menu_model")
package.path=oldpath
local fixture=table.concat({
    "SBSE_MENU\t1\t0\tdefault\tplan_valid\tnot_checked\t\tfalse\tReady",
    "PROFILE\tdefault",
    "MOD\texample.hello\tExample%20Hello\t1.0.0\tRequested\t1\ttrue\tTest\t%7B%7D\ttrue",
    "HISTORY\tsnapshot-a\texample.hello\t1.0.0",
    "END","",
},"\n")
local function setup()
    local c={view=Model.parse(fixture),refreshes=0,actions={}}
    function c.refresh() c.refreshes=c.refreshes+1; return true end
    function c.send(command,args) c.actions[#c.actions+1]={command=command,args=args}; return true end
    local g={state="host",depth=0,clears=0,rects=0}
    function g.newFont(n) return n end
    function g.getCanvas() return g.canvas end
    function g.getDimensions() return 1160,760 end
    function g.push(mode)
        assert(mode=="all" and g.depth==0)
        g.saved=g.state; g.depth=1
    end
    function g.pop()
        assert(g.depth==1)
        g.state=g.saved; g.saved=nil; g.depth=0
    end
    for _,name in ipairs({"origin","setScissor","setShader","setBlendMode","setColorMask",
        "setWireframe","setStencilTest","setDepthMode","setLineWidth","setColor",
        "setFont","translate","scale"}) do
        g[name]=function() g.state="overlay" end
    end
    function g.printf() if g.fail then error("render failure") end end
    function g.rectangle() g.rects=g.rects+1 end
    function g.clear() g.clears=g.clears+1 end
    return Overlay.new(c,g,{mode="cooperative_preview"}),c,g
end
local count=0
local function test(name,fn) fn(); count=count+1; print("PASS "..name) end
test("overlay rejects unsupported host types",function()
    assert(not pcall(Overlay.new,{},{},{mode="game"}))
    assert(not pcall(Overlay.new,{refresh=function() end,send=function() end},{},{mode="cooperative_preview"}))
end)
test("closed overlay is passive",function()
    local o,c,g=setup()
    o.update(1); assert(not o.draw() and not o.is_open() and c.refreshes==0)
    assert(not o.keypressed("space",false) and not o.mousepressed(0,0,1))
    assert(not o.textinput() and not o.wheelmoved() and g.rects==0)
end)
test("F10 and Escape toggle modal without repeat or leaked releases",function()
    local o=setup()
    assert(o.keypressed("f10",false) and o.is_open())
    assert(o.keypressed("f10",true) and o.is_open())
    assert(o.keyreleased("f10"))
    assert(o.keypressed("space",false) and o.mousepressed(0,0,1))
    assert(o.keypressed("escape",false) and not o.is_open())
    assert(o.keyreleased("space") and o.mousereleased(1) and o.keyreleased("escape"))
    assert(not o.keypressed("space",false))
end)
test("overlay draw preserves host state and never clears",function()
    local o,c,g=setup(); assert(o.set_open(true)); assert(o.draw())
    assert(g.depth==0 and g.state=="host" and g.clears==0 and g.rects>0)
end)
test("canvas target guard leaves host canvas untouched",function()
    local o,c,g=setup(); o.set_open(true); g.canvas={}
    assert(not o.draw() and o.fault and not o.is_open())
    assert(g.depth==0 and g.rects==0 and g.canvas)
end)
test("render exception restores stack and disables overlay",function()
    local o,c,g=setup(); o.set_open(true); g.fail=true
    assert(not o.draw() and o.fault and not o.is_open() and not o.set_open(true))
    assert(g.depth==0 and g.state=="host" and not o.keypressed("space",false))
end)
test("focus loss closes and resets held input",function()
    local o=setup(); o.set_open(true); o.keypressed("space",false)
    o.focus_lost(); assert(not o.is_open() and not o.keyreleased("space"))
end)
test("pending service polls while hidden and disables on timeout",function()
    local o,c=setup(); c.pending=1; o.update(11)
    assert(c.disabled and c.refreshes==1)
end)
test("unexpected runtime authorizing view denies overlay",function()
    local o,c=setup(); c.view.runtime_allowed=true
    assert(not o.set_open(true) and o.fault)
    local second,client=setup(); second.set_open(true); client.view.runtime_allowed=nil
    assert(not second.draw() and second.fault)
end)
test("Escape dismisses confirmation first and actions route through service",function()
    local o,c=setup(); o.set_open(true); o.keypressed("f3",false); o.draw()
    o.mousepressed(300,650,1); o.keypressed("escape",false)
    assert(o.is_open() and #c.actions==0)
    o.keypressed("f1",false); o.draw(); o.mousepressed(850,490,1)
    assert(c.actions[1].command=="unrequest" and c.actions[1].args[1]=="example.hello")
    o.keypressed("escape",false); assert(not o.is_open())
end)
assert(count==10)
print("PASS: "..count.." cooperative host overlay Lua tests")
