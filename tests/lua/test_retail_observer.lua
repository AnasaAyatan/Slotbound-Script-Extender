-- Fixture: no Steam, Lovely DLL, native game, or game data.
return function(source, path)
    local calls, renders, depth=0,0,0
    local function nop() end
    local originalUpdate=function() calls=calls+1 end
    local originalDraw=function() renders=renders+1 end
    local originalRun=function()
        love.update,love.draw=originalUpdate,originalDraw
        return function() return "native loop" end
    end
    love={run=originalRun, getVersion=function() return 11,5,0 end,
        graphics={getDimensions=function()return 1280,720 end,
            newFont=function()return {getWidth=function(_,s)return #s*8 end}end,
            push=function()depth=depth+1 end, pop=function()depth=depth-1 end,
            setShader=nop,setScissor=nop,origin=nop,setFont=nop,setColor=nop,
            translate=nop,scale=nop,rectangle=nop,print=nop}}
    local keyDispatch,releaseDispatch=function() end,function() end
    love.handlers={keypressed=keyDispatch,keyreleased=releaseDispatch}
    phase="menu";battlefield=nil;slot=nil
    assert(assert(loadstring(source))())
    local loop=love.run()
    assert(loop()=="native loop")
    love.update(.01)
    love.draw()
    assert(calls==1 and renders==1)
    love.handlers.keypressed("f10","f10",false)
    love.draw()
    love.update(.01)
    assert(calls==1 and depth==0)
    love.handlers.keyreleased("f10")
    love.handlers.keypressed("escape","escape",false)
    love.handlers.keyreleased("escape")
    -- Menu, real callbacks, then fixture transitions. No state is mutated.
    phase="battle"
    battlefield={mode="battle",wave={id=1,active=true},allies={{hp=1,maxhp=5}}}
    love.update(.1)
    battlefield.mode="spin";battlefield.wave.active=false;phase="spin"
    slot={spin={active=false}}
    love.update(.1)
    for i=1,3 do
        slot.spin.active=true;love.update(.1)
        slot.spin.active=false;love.update(.1)
    end
    love.handlers.keypressed("f10","f10",false)
    love.draw()
    assert(battlefield.allies[1].hp==1 and depth==0)
    love.handlers.keypressed("escape","escape",false)
    love.quit()
    assert(love.update==originalUpdate and love.draw==originalDraw and love.keypressed==nil
        and love.quit==nil and love.run==originalRun
        and love.handlers.keypressed==keyDispatch and love.handlers.keyreleased==releaseDispatch)
    local f=assert(io.open(path,"rb"))
    local data=f:read("*a");f:close()
    for _,event in ipairs({"boot 0","ready 0","frame 0","menu_open 0","menu_draw 0",
        "menu_close 0","wave 1","spin 1","spin 2","spin 3","shutdown 0"}) do
        assert(data:find("fixture "..event.."\n",1,true), "missing event "..event)
    end
    assert(not data:find("adapter_error",1,true))
    return true
end
