-- Direct-start profile uses the real save identity without isolated setup.
return function(source,path,approved)
    local printed={}
    local function nop() end
    local current=approved
    love={run=function()
        love.update=nop;love.draw=nop
        return function() love.update(.1);love.draw() end
    end,getVersion=function()return 11,5,0 end,
    filesystem={getSaveDirectory=function() return current end},
    graphics={getDimensions=function()return 1280,720 end,
        newFont=function()return {getWidth=function(_,s)return #s*7 end}end,
        push=nop,pop=nop,setShader=nop,setScissor=nop,origin=nop,setFont=nop,
        setColor=nop,translate=nop,scale=nop,rectangle=nop,
        print=function(s) printed[#printed+1]=s end}}
    love.handlers={keypressed=nop,keyreleased=nop}
    package.loaded["sbse_retail_isolation"]=nil
    phase="menu";battlefield=nil;slot=nil
    coins=100;freeSpinCredits=0;jungsu=0;coreFreeRerollsRemaining=0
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
    assert(table.concat(printed,"\n"):find("Local cheats off",1,true))
    -- No writes on title even after arming, and no accidental activation.
    go(4);assert(coins==100)
    go(1);press("escape")
    phase="spin";slot={spin={active=false}};loop();press("f10")
    go(4);assert(coins==100,"closing menu must cancel partial confirmation")
    current=approved.."/wrong"
    go(1);press("return");go(4);assert(coins==100,"wrong save must not permit writes")
    current=approved
    go(1);go(4);assert(coins==100,"one confirmation was enough")
    go(1);press("return")
    go(4);assert(coins==200)
    go(5);assert(freeSpinCredits==5)
    go(6);assert(jungsu==5)
    go(7);assert(coreFreeRerollsRemaining==2)
    go(9);go(10);assert(coins==500 and freeSpinCredits==5)
    press("escape")
    coins=50;freeSpinCredits=0
    frames(2);assert(coins==50 and freeSpinCredits==0)
    frames(1);assert(coins==500 and freeSpinCredits==5)
    slot.spin.active=true;coins=40;freeSpinCredits=0;frames(4)
    assert(coins==40 and freeSpinCredits==0,"active reels changed")
    slot.spin.active=false;frames(4);assert(coins==500 and freeSpinCredits==5)
    -- Loss of the approved save directory disarms and clears maintenance.
    current=approved.."/wrong";coins=20;frames(4);assert(coins==20)
    current=approved;frames(5);assert(coins==20,"permission silently resumed")
    press("f10");go(4);assert(coins==20);go(1);press("return");press("escape")
    phase="battle";battlefield={mode="battle",wave={id=1,active=true},
        allies={{hp=1,maxHp=5},{hp=0,maxHp=8}}};loop();press("f10");go(8)
    assert(battlefield.allies[1].hp==5 and battlefield.allies[2].hp==0)
    press("escape")
    phase="spin";battlefield.mode="spin";battlefield.wave.active=false;loop()
    -- Three completed spins award the starter voucher; direct mode does not
    -- authorize inventory item mutations even though cheat controls work.
    for i=1,3 do slot.spin.active=true;loop();slot.spin.active=false;loop() end
    freeSpinCredits=0
    press("f10");press("tab");go(9);assert(freeSpinCredits==0,"item modified normal save")
    printed={};loop()
    assert(table.concat(printed,"\n"):find("Item effects require isolated mode",1,true),"item permission not checked")
    press("tab");go(9);press("escape");assert(coins==500)
    phase="menu";loop();phase="spin";slot={spin={active=false}};coins=20;loop()
    frames(4);assert(coins==20,"maintenance remained active after run")
    press("f10");go(4);assert(coins==20,"mode remained active after run")
    go(1);press("return");go(9);press("escape");coins=9
    love.update=nop;frames(4);assert(coins==9)
    press("f10");go(4);assert(coins==9)
    press("escape");love.quit()
    local f=assert(io.open(path,"rb"));local data=f:read("*a");f:close()
    assert(not data:find("adapter_error",1,true) and not data:find("packages_failed 1",1,true),data)
    for _,kind in ipairs({"grant_coins","free_spins","grant_essence","grant_rerolls","heal_allies","floor_coins","floor_credits"}) do
        assert(data:find("cheat_"..kind.." 1",1,true),kind)
    end
    assert(data:find("direct_cheats_enabled 1",1,true))
    assert(not data:find("fixture effect_",1,true),"direct mode allowed item effect")
    return true
end
