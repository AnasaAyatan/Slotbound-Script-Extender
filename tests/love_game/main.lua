-- Engine test with original fixture data. Runs in a separate LÖVE workspace.
local function check()
    local field = {wave={id=6,active=true}, allies={{hp=2,maxhp=7}}}
    local world = {phase="battle", battlefield=field, freeSpinCredits=0}
    local updates=0
    love.update=function() updates=updates+1 end
    love.draw=function() love.graphics.clear(.02,.04,.07) end
    local ui=require("sbse").install({world=world,isolated=function() return true end})
    love.update(.01)
    assert(ui.report().items[1].quantity==1)
    love.draw()
    love.keypressed("f10")
    love.keyreleased("f10")
    love.update(.01)
    assert(updates==1 and ui.is_open())
    local font=love.graphics.getFont()
    love.draw()
    assert(font==love.graphics.getFont())
    love.graphics.present()
    love.keypressed("return")
    love.keypressed("down")
    love.keypressed("down")
    love.keypressed("down")
    love.keypressed("return")
    assert(field.allies[1].hp==7 and ui.report().items[1].quantity==0)
    love.keypressed("escape")
    love.update(.01)
    assert(updates==2 and not ui.is_open())
    ui.uninstall()
    assert(ui.report().runtime.phase=="stopped")
end
function love.load()
    local ok,err=xpcall(check,debug.traceback)
    if not ok then print("FAILED: "..tostring(err))
    else print("PASS: native LÖVE draw, F10 pause, item effect, resume and unload") end
    love.event.quit(ok and 0 or 1)
end
