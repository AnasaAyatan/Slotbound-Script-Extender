-- Run the actual staged cheat package through the native keyboard menu.
return function(source,path,isolated)
    local printed={}
    local function nop() end
    local valid=true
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
    phase="menu";battlefield=nil;slot=nil
    coins=100;freeSpinCredits=0;spinsLeft=0;jungsu=0;coreFreeRerollsRemaining=0
    if isolated then package.loaded["sbse_retail_isolation"]={valid=function()return valid end} end
    assert(assert(loadstring(source))())
    local loop=love.run();loop()
    local function press(k) love.handlers.keypressed(k,k,false);love.handlers.keyreleased(k) end
    local function go(n)
        for i=1,20 do press("up") end
        for i=2,n do press("down") end
        press("return")
    end
    local function frames(n) for i=1,n do loop() end end
    press("f10");press("tab");loop()
    assert(table.concat(printed,"\n"):find("SBSE    /    Cheats",1,true))
    go(1) -- Mode initially off, and blocked forever in normal retail.
    go(4);assert(coins==100,"title cheat must not write")
    press("escape")
    phase="spin";slot={spin={active=false}};loop()
    press("f10")
    go(4);assert(coins==(isolated and 200 or 100))
    go(5);assert(freeSpinCredits==(isolated and 5 or 0) and spinsLeft==(isolated and 5 or 0))
    go(6);assert(jungsu==(isolated and 5 or 0))
    go(7);assert(coreFreeRerollsRemaining==(isolated and 2 or 0))
    go(9);go(10)
    assert(coins==(isolated and 500 or 100))
    assert(freeSpinCredits==(isolated and 5 or 0) and spinsLeft==(isolated and 5 or 0))
    press("escape")
    coins=50;freeSpinCredits=0;spinsLeft=0
    frames(2);assert(coins==50 and freeSpinCredits==0 and spinsLeft==0,"maintenance not rate limited")
    frames(1);assert(coins==(isolated and 500 or 50))
    assert(freeSpinCredits==(isolated and 5 or 0) and spinsLeft==(isolated and 5 or 0))
    slot.spin.active=true;coins=40;freeSpinCredits=0;spinsLeft=0
    frames(4);assert(coins==40 and freeSpinCredits==0 and spinsLeft==0,"active reels were edited")
    slot.spin.active=false;frames(4)
    assert(coins==(isolated and 500 or 40))
    -- Turning Mode off must clear all maintenance toggles, not just pause them.
    press("f10");go(1);press("escape")
    coins=20;freeSpinCredits=0;spinsLeft=0;frames(5)
    assert(coins==20 and freeSpinCredits==0 and spinsLeft==0)
    press("f10");go(4);assert(coins==20)
    go(1);press("escape");frames(5);assert(coins==20,"maintenance silently re-enabled")
    phase="battle";battlefield={mode="battle",wave={id=1,active=true},allies={{hp=1,maxHp=5},{hp=0,maxHp=8}}}
    loop();press("f10");go(8)
    assert(battlefield.allies[1].hp==(isolated and 5 or 1))
    assert(battlefield.allies[2].hp==0)
    press("escape")
    phase="spin";battlefield.mode="spin";battlefield.wave.active=false;loop()
    press("f10");go(9);press("escape")
    assert(coins==(isolated and 500 or 20))
    -- Replaced callback triggers fallback; maintenance may not run there.
    love.update=nop;coins=9;frames(5);assert(coins==9)
    press("f10");go(4);assert(coins==9)
    press("escape");love.quit()
    local f=assert(io.open(path,"rb"));local data=f:read("*a");f:close()
    assert(not data:find("adapter_error",1,true) and not data:find("packages_failed 1",1,true),data)
    assert(data:find("trace_fallback_active_samples",1,true))
    if isolated then
        for _,kind in ipairs({"grant_coins","free_spins","grant_essence","grant_rerolls",
                               "heal_allies","floor_coins","floor_credits"}) do
            assert(data:find("cheat_"..kind.." 1",1,true),kind)
        end
    else
        assert(not data:find("fixture cheat_",1,true),data)
    end
    assert(not data:find("fixture effect_",1,true),"cheat actions counted as items")
    package.loaded["sbse_retail_isolation"]=nil
    return true
end
