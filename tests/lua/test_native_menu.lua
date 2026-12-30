local Model = dofile("src/ui/menu_model.lua")
local Menu = dofile("src/ui/love_menu.lua")
local count=0
local function test(name,fn) fn(); count=count+1; print("PASS "..name) end
local function fails(fn) assert(not pcall(fn), "expected failure") end
local fixture=table.concat({
    "SBSE_MENU\t1\t0\tdefault\tplan_valid\tnot_checked\t\tfalse\tReady",
    "PROFILE\tdefault",
    "PROFILE\tother",
    "MOD\texample.core\tExample%20Core\t1.0.0\tDependency\t1\ttrue\tTest\t%7B%7D\tfalse",
    "MOD\texample.hello\tExample%20Hello\t1.0.0\tRequested\t2\ttrue\tTest\t%7B%7D\ttrue",
    "HISTORY\tsnapshot-a\texample.hello\t1.0.0",
    "BACKUP\tsave-a\t2026-12-21\tsave_fallback.dat",
    "END", "",
},"\n")

test("native menu parses data-only snapshot",function()
    local view=Model.parse(fixture)
    assert(view.profile=="default" and #view.profiles==2 and #view.mods==2 and view.ack==0)
    assert(view.mods[2].name=="Example Hello" and view.mods[2].requested and view.mods[2].installed)
    assert(view.runtime_allowed==false and view.history[1].snapshot=="snapshot-a")
end)
test("native menu rejects authorized and incomplete snapshots",function()
    fails(function() Model.parse(fixture:gsub("\tfalse\tReady","\ttrue\tReady",1)) end)
    fails(function() Model.parse(fixture:sub(1,-5)) end)
    fails(function() Model.parse(fixture.."END\n") end)
end)
test("native menu rejects invalid rows and escaping",function()
    fails(function() Model.parse(fixture:gsub("Example%%20Core","Example%%ZZCore")) end)
    fails(function() Model.parse(fixture:gsub("Example%%20Core","Example%%00Core")) end)
    fails(function() Model.parse(fixture:gsub("PROFILE\tother","PROFILE\tdefault")) end)
end)
test("native menu action encoding and guards",function()
    assert(Model.action(1,"profile",{"a b"})=="SBSE_ACTION\t1\tprofile\ta%20b\n")
    fails(function() Model.action(1,"execute",{}) end)
    fails(function() Model.action(0,"backup",{}) end)
    fails(function() Model.action(2,"profile",{"x","y"}) end)
end)

-- Exercise rendering and hit testing with a graphics contract stub, not a visual pixel test.
local function surface(scale)
    local calls={text=0, rect=0}
    local function noop() end
    local g={newFont=function(n) return n end, setFont=noop,
        setColor=function(r,g,b,a) assert(type(r)=="number" and type(g)=="number" and type(b)=="number" and type(a)=="number") end,
        printf=function(s,x,y,w) assert(type(s)=="string" and w>0); calls.text=calls.text+1 end,
        rectangle=function(mode,x,y,w,h) assert(w>0 and h>0); calls.rect=calls.rect+1 end,
        getDimensions=function() return 1160*scale,760*scale end,
        clear=noop,push=noop,pop=noop,translate=noop,scale=noop,origin=noop,
        setScissor=noop,setShader=noop,setBlendMode=noop,setColorMask=noop,
        setWireframe=noop,setStencilTest=noop,setDepthMode=noop,setLineWidth=noop}
    return g,calls
end
local function client()
    local c={view=Model.parse(fixture),actions={}}
    function c.send(command,args) c.actions[#c.actions+1]={command=command,args=args}; return true end
    return c
end
test("native renderer draws every tab using portable view",function()
    local c=client(); local g,calls=surface(1)
    local menu=Menu.new(c,g)
    for i=1,4 do assert(menu.key("f"..i)); menu.draw() end
    assert(calls.text>40 and calls.rect>30)
end)
test("native scaled hit testing requests selected package",function()
    local c=client(); local g=surface(0.75)
    local menu=Menu.new(c,g); menu.draw()
    menu.click(300*0.75,300*0.75,1); menu.draw()
    menu.click(850*0.75,490*0.75,1)
    assert(c.actions[1].command=="unrequest" and c.actions[1].args[1]=="example.hello")
end)
test("native recovery confirmation dispatches only on continue",function()
    local c=client(); local g=surface(1)
    local menu=Menu.new(c,g); menu.key("f3"); menu.draw()
    menu.click(300,650,1); assert(menu.confirm and #c.actions==0)
    menu.draw(); menu.click(650,430,1)
    assert(not menu.confirm and c.actions[1].command=="restore")
end)
test("native unavailable service disables actions",function()
    local c=client(); local g=surface(1)
    c.error="Missing state"
    local menu=Menu.new(c,g); menu.draw()
    menu.click(850,490,1)
    assert(#c.actions==0)
    c.error=nil; c.pending=1; menu.draw(); menu.click(850,490,1)
    assert(#c.actions==0)
end)
local persistent_fixture=fixture:gsub("PROFILE\tdefault\n", "MODE\tpersistent\nPROFILE\tdefault\n",1)
test("persistent mode marker and rejection",function()
    assert(Model.parse(fixture).mode=="demo")
    assert(Model.parse(persistent_fixture).mode=="persistent")
    fails(function() Model.parse(persistent_fixture:gsub("MODE\tpersistent","MODE\tunknown",1)) end)
    fails(function() Model.parse(persistent_fixture:gsub("MODE\tpersistent","MODE\tpersistent\nMODE\tpersistent",1)) end)
    assert(Model.action(1,"scan",{})=="SBSE_ACTION\t1\tscan\n")
end)
test("persistent native menu uses local actions instead of samples",function()
    local c=client(); c.view=Model.parse(persistent_fixture)
    local menu=Menu.new(c,surface(1)); menu.draw()
    menu.click(300,650,1)
    assert(c.actions[1].command=="refresh")
    menu.draw(); menu.click(500,650,1)
    assert(c.actions[2].command=="scan")
    menu.draw(); menu.click(1020,490,1); assert(menu.confirm and #c.actions==2)
    menu.draw(); menu.click(650,430,1)
    assert(c.actions[3].command=="uninstall")
    menu.key("f4"); menu.draw(); menu.click(300,650,1)
    assert(c.actions[4].command=="verify")
end)
test("persistent native renderer refuses backup without source and confirms export",function()
    local c=client(); c.view=Model.parse(persistent_fixture)
    local menu=Menu.new(c,surface(1)); menu.key("f4"); menu.draw()
    menu.click(520,650,1); assert(not menu.confirm and #c.actions==0)
    menu.click(700,650,1); assert(menu.confirm and #c.actions==0)
    menu.draw(); menu.click(650,430,1); assert(c.actions[1].command=="export")
end)
local sha=string.rep("a",64)
local review_line="IMPORT\tcommunity.core\tCommunity%20Core\t2.0.0\t1.0.0\tupdate\t"..sha.."\n"
local review_fixture=persistent_fixture:gsub("END\n",function() return review_line.."END\n" end)
test("ZIP review parser refuses demo, bad digest and duplicate records",function()
    local v=Model.parse(review_fixture)
    assert(v.import.sha256==sha and v.import.old_version=="1.0.0" and v.import.action=="update")
    fails(function() Model.parse(fixture:gsub("END\n",function() return review_line.."END\n" end)) end)
    fails(function() Model.parse(review_fixture:gsub(sha,"bad")) end)
    fails(function() Model.parse(review_fixture:gsub("END\n",function() return review_line.."END\n" end)) end)
end)
test("ZIP review modal blocks other actions and requires confirmation",function()
    local c=client(); c.view=Model.parse(review_fixture)
    local menu=Menu.new(c,surface(1)); menu.draw()
    menu.click(300,650,1); assert(#c.actions==0)
    menu.key("f4"); assert(menu.tab==1)
    menu.click(700,480,1)
    assert(c.actions[1].command=="apply_zip" and c.actions[1].args[1]==sha)
    menu.key("escape"); assert(c.actions[2].command=="cancel_zip")
    c.pending=1; menu.draw(); menu.click(700,480,1)
    assert(#c.actions==2)
end)
test("file drop delegates only in ready persistent mode",function()
    local c=client(); local menu=Menu.new(c,surface(1))
    local count=0; c.stage_zip=function(file) assert(file=="fake"); count=count+1; return true end
    assert(not menu.drop("fake"))
    c.view=Model.parse(persistent_fixture)
    assert(menu.drop("fake") and count==1)
    c.pending=1; assert(not menu.drop("fake") and count==1)
    c.pending=nil; c.view=Model.parse(review_fixture)
    assert(not menu.drop("fake") and count==1)
end)
local setting_lines=table.concat({
    "SETTING\texample.core\tenabled\ttoggle\tEnabled\tdefault\ttrue\ttrue\t\t\t",
    "SETTING\texample.core\tspeed\tslider\tSpeed\toverride\t4\t2\t0\t10\t2",
    "SETTING\texample.core\tstyle\tchoice\tStyle\tdefault\tA\tA\t\t\t\tA\tB",
    ""
},"\n")
local config_fixture=persistent_fixture:gsub("END\n",function() return setting_lines.."END\n" end)
test("settings parser validates typed records and options",function()
    local v=Model.parse(config_fixture)
    local rows=v.settings["example.core"]
    assert(#rows==3 and rows[1].value=="true" and rows[2].step==2 and rows[3].options[2]=="B")
    fails(function() Model.parse(config_fixture:gsub("override\t4","override\t3")) end)
    fails(function() Model.parse(config_fixture:gsub("default\ttrue\ttrue","default\tfalse\ttrue")) end)
    fails(function() Model.parse(config_fixture:gsub("A\tB\n","A\tA\n")) end)
    fails(function() Model.parse(config_fixture:gsub("MODE\tpersistent\n","")) end)
    fails(function() Model.parse(config_fixture:gsub("END\n",function() return setting_lines.."END\n" end)) end)
end)
local function settings_menu()
    local c=client(); c.view=Model.parse(config_fixture)
    local menu=Menu.new(c,surface(1)); menu.draw()
    menu.click(900,540,1); menu.draw()
    assert(menu.config_id=="example.core")
    return c,menu
end
test("native settings toggle and stepped slider send typed values",function()
    local c,menu=settings_menu()
    menu.click(800,250,1)
    assert(c.actions[1].command=="set_setting" and c.actions[1].args[2]=="enabled" and c.actions[1].args[3]=="false")
    menu.draw(); menu.click(900,350,1)
    assert(c.actions[2].args[2]=="speed" and tonumber(c.actions[2].args[3])==10)
    menu.draw(); menu.click(920,350,1)
    assert(tonumber(c.actions[3].args[3])==6)
end)
test("native choice menu captures input and sends selected choice",function()
    local c,menu=settings_menu()
    menu.click(800,450,1); assert(menu.choice and #c.actions==0)
    menu.draw(); menu.click(300,650,1); assert(#c.actions==0)
    menu.click(600,245,1)
    assert(not menu.choice and c.actions[1].args[2]=="style" and c.actions[1].args[3]=="B")
    menu.draw(); menu.click(800,450,1); menu.key("escape")
    assert(not menu.choice and #c.actions==1)
end)
test("individual and confirmed all-settings reset",function()
    local c,menu=settings_menu()
    menu.click(1000,350,1)
    assert(c.actions[1].command=="reset_setting" and c.actions[1].args[2]=="speed")
    menu.draw(); menu.click(900,650,1)
    assert(menu.confirm and #c.actions==1)
    menu.draw(); menu.click(650,430,1)
    assert(c.actions[2].command=="reset_settings")
end)
test("configuration ignores stale hit regions and exits on escape",function()
    local c,menu=settings_menu()
    c.view.ack=1; menu.click(800,250,1); assert(#c.actions==0)
    menu.draw(); c.pending=2; menu.draw(); menu.click(800,250,1); assert(#c.actions==0)
    menu.key("escape"); assert(not menu.config_id)
end)
local diagnostic_lines=table.concat({
    "SAVE_SOURCE\tC%3A%2Ffixture-saves",
    "COMPAT_REASON\tBaseline%20matched",
    "FINGERPRINT\tSlotbound.exe\t"..string.rep("a",64),
    "FINGERPRINT\tSlotbound.dat\t",
    ""
},"\n")
local diag_fixture=persistent_fixture:gsub("END\n",function() return diagnostic_lines.."END\n" end)
test("native diagnostics records are bounded and persistent-only",function()
    local v=Model.parse(diag_fixture)
    assert(v.save_source=="C:/fixture-saves" and v.compat_reason=="Baseline matched")
    assert(v.fingerprints["Slotbound.exe"]==string.rep("a",64) and v.fingerprints["Slotbound.dat"]=="")
    fails(function() Model.parse(diag_fixture:gsub("Slotbound.exe","other.exe")) end)
    fails(function() Model.parse(diag_fixture:gsub(string.rep("a",64),"123")) end)
    fails(function() Model.parse(diag_fixture:gsub("MODE\tpersistent\n","")) end)
    fails(function() Model.parse(diag_fixture:gsub("END\n",function() return diagnostic_lines.."END\n" end)) end)
end)
test("native backup confirmation requires a configured source",function()
    local c=client(); c.view=Model.parse(diag_fixture)
    local menu=Menu.new(c,surface(1)); menu.key("f4"); menu.draw()
    menu.click(520,650,1); assert(menu.confirm and #c.actions==0)
    menu.draw(); menu.click(650,430,1)
    assert(c.actions[1].command=="backup")
end)
test("native profile list allows creation and confirmed inactive deletion",function()
    local c=client(); c.view=Model.parse(persistent_fixture)
    local menu=Menu.new(c,surface(1)); assert(menu.key("f5")); menu.draw()
    menu.click(990,650,1); assert(not menu.confirm and #c.actions==0)
    menu.click(560,650,1); assert(c.actions[1].command=="new_profile")
    menu.draw(); menu.click(500,275,1); menu.draw()
    menu.click(990,650,1); assert(menu.confirm)
    menu.draw(); menu.click(650,430,1)
    assert(c.actions[2].command=="delete_profile" and c.actions[2].args[1]=="other")
end)
test("native diagnostics page requests read-only scan",function()
    local c=client(); c.view=Model.parse(diag_fixture)
    local menu=Menu.new(c,surface(1)); assert(menu.key("f6")); menu.draw()
    menu.click(300,650,1); assert(c.actions[1].command=="scan")
    local demo=Menu.new(client(),surface(1)); assert(not demo.key("f5") and not demo.key("f6"))
end)
print("PASS: "..count.." native menu Lua tests")
assert(count==23)
return Model
