-- Model the first reel phase with no wave, and a mid-run update replacement.
-- No real game data or process is used.
return function(source,path)
    local function nop() end
    local updateCalls=0
    local originalUpdate=function() updateCalls=updateCalls+1 end
    local originalDraw=nop
    local replacement=function() updateCalls=updateCalls+1 end
    local originalRun=function()
        love.update,love.draw=originalUpdate,originalDraw
        return function() love.update(.016);love.draw() end
    end
    love={run=originalRun,getVersion=function()return 11,5,0 end,
        graphics={getDimensions=function()return 1280,720 end,
            newFont=function()return {getWidth=function(_,s)return #s*8 end}end,
            push=nop,pop=nop,setShader=nop,setScissor=nop,origin=nop,setFont=nop,
            setColor=nop,translate=nop,scale=nop,rectangle=nop,print=nop}}
    love.handlers={keypressed=nop,keyreleased=nop}
    phase="menu";battlefield=nil;slot=nil
    assert(assert(loadstring(source))())
    local loop=love.run()
    loop()
    love.handlers.keypressed("f10","f10",false)
    loop()
    love.handlers.keypressed("escape","escape",false)
    phase="spin";slot={spin={active=false}}
    loop()
    -- First spin occurs before battlefield initialization.
    slot.spin.active=true;loop()
    battlefield={mode="spin",wave={}}
    slot.spin.active=false;loop()
    -- Second spin occurs with update still wrapped and no wave ID.
    slot.spin.active=true;loop();loop()
    slot.spin.active=false;loop();loop()
    -- Game replaces update; third spin is sampled by the real loop fallback.
    love.update=replacement
    slot.spin.active=true;loop()
    slot.spin.active=false;loop();loop()
    love.handlers.keypressed("f10","f10",false)
    loop()
    love.handlers.keypressed("escape","escape",false)
    -- Starting a battle is a different event even after three spins.
    phase="battle";battlefield.mode="battle";battlefield.wave={id=1,active=true}
    loop()
    love.quit()
    assert(love.update==replacement and love.draw==originalDraw,
        "shutdown replaced a game-owned callback")
    local f=assert(io.open(path,"rb"));local data=f:read("*a");f:close()
    for _,event in ipairs({"spin 1","spin 2","spin 3","wave 1","shutdown 0",
        "trace_raw_spin_rises 3","trace_raw_spin_falls 3",
        "trace_eligible_spin_rises 3","trace_eligible_spin_falls 3"}) do
        assert(data:find("fixture "..event.."\n",1,true),"missing "..event)
    end
    assert(not data:find("fixture spin 4\n",1,true),"duplicate spin")
    assert(not data:find("adapter_error",1,true))
    for _,kind in ipairs({"fallback_samples","update_hook_missing","reel_without_wave"}) do
        local n=data:match("fixture trace_"..kind.." (%d+)")
        assert(n and tonumber(n)>0,"missing "..kind)
    end
    return true
end
