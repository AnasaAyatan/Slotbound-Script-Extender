-- Exact staged Quartermaster code plus a small assertion mod. Both offline
-- effect-enabled and normal observation sessions use synthetic game state.
return function(source,path,isolated)
    local printed={}
    local function nop() end
    love={run=function()
        love.update=nop;love.draw=nop
        return function() love.update(.1);love.draw() end
    end,getVersion=function()return 11,5,0 end,
    graphics={getDimensions=function()return 1280,720 end,
        newFont=function()return {getWidth=function(_,s)return #s*7 end}end,
        push=nop,pop=nop,setShader=nop,setScissor=nop,origin=nop,setFont=nop,
        setColor=nop,translate=nop,scale=nop,rectangle=nop,
        print=function(s) printed[#printed+1]=s end}}
    love.handlers={keypressed=nop,keyreleased=nop}
    phase="menu";battlefield=nil;slot=nil;freeSpinCredits=0;spinsLeft=0;coins=100;jungsu=nil
    if isolated then package.loaded["sbse_retail_isolation"]={valid=function()return true end} end
    assert(assert(loadstring(source))())
    local loop=love.run();loop()
    local function press(k) love.handlers.keypressed(k,k,false);love.handlers.keyreleased(k) end
    press("f10");loop()
    if isolated then press("return") end
    press("escape")
    phase="spin";slot={spin={active=false}};loop()
    for i=1,3 do
        slot.spin.active=true;coins=coins-10;loop()
        slot.spin.active=false;loop()
    end
    jungsu=2;loop();jungsu=nil;loop()
    press("f10")
    for i=1,7 do press("down") end -- pouch: mode, stats/HUD, two packages
    press("return")
    local expected=isolated and 120 or 70
    assert(coins==expected,"reward permission or value mismatch")
    press("return");assert(coins==expected,"reward consumed twice")
    press("escape")
    for i=1,2 do slot.spin.active=true;loop();slot.spin.active=false;loop() end
    press("f10");press("down");press("return")
    assert(freeSpinCredits==(isolated and 2 or 0) and spinsLeft==(isolated and 2 or 0),"custom spin amount")
    press("return");assert(freeSpinCredits==(isolated and 2 or 0) and spinsLeft==(isolated and 2 or 0))
    press("escape")
    phase="battle";battlefield={mode="battle",wave={id=1,active=true},allies={{hp=1,maxHp=5}}}
    loop();battlefield.allies[1].hp=2;loop()
    phase="menu";loop()
    love.quit()
    local f=assert(io.open(path,"rb"));local data=f:read("*a");f:close()
    assert(data:find("fixture spin 5\n",1,true) and data:find("fixture wave 1\n",1,true))
    assert(not data:find("adapter_error",1,true) and not data:find("packages_failed 1",1,true),data)
    if isolated then
        assert(data:find("effect_grant_coins 1",1,true) and data:find("effect_free_spins 1",1,true))
    else
        assert(not data:find("effect_grant_coins",1,true) and not data:find("effect_free_spins",1,true))
    end
    package.loaded["sbse_retail_isolation"]=nil
    return true
end
