-- Reviewed profile with actual starter and metrics examples plus a dependent.
return function(source,path)
    local printed={}
    local function nop() end
    local originalRun=function()
        love.update=nop;love.draw=nop
        return function() love.update(.1);love.draw() end
    end
    love={run=originalRun,getVersion=function()return 11,5,0 end,
        graphics={getDimensions=function()return 1280,720 end,
            newFont=function()return {getWidth=function(_,s)return #s*7 end}end,
            push=nop,pop=nop,setShader=nop,setScissor=nop,origin=nop,setFont=nop,
            setColor=nop,translate=nop,scale=nop,rectangle=nop,
            print=function(s) printed[#printed+1]=s end}}
    love.handlers={keypressed=nop,keyreleased=nop}
    phase="menu";battlefield=nil;slot=nil;freeSpinCredits=0;spinsLeft=0
    assert(assert(loadstring(source))())
    local loop=love.run();loop()
    local function press(key) love.handlers.keypressed(key,key,false);love.handlers.keyreleased(key) end
    press("f10");loop()
    -- Provisions is first dependency in the reviewed order. Disable and
    -- re-enable it while at title: the dependent must follow automatically.
    for i=1,5 do press("down") end
    press("return");loop()
    press("return");loop()
    press("escape")
    phase="spin";slot={spin={active=false}};loop()
    for i=1,3 do slot.spin.active=true;loop();slot.spin.active=false;loop() end
    phase="battle";battlefield={mode="battle",wave={id=1,active=true},allies={}}
    loop()
    printed={};love.draw()
    local display=table.concat(printed,"\n")
    assert(display:find("Run metrics",1,true),"actual metrics mod missing")
    assert(display:find("Spins 3 / Waves 1",1,true),"metrics did not receive both events: "..display)
    assert(freeSpinCredits==0 and spinsLeft==0)
    love.quit()
    local f=assert(io.open(path,"rb"));local data=f:read("*a");f:close()
    local active={}
    for n in data:gmatch("fixture packages_active (%d+)") do active[#active+1]=tonumber(n) end
    assert(#active==3 and active[1]==3 and active[2]==1 and active[3]==3,"wrong dependency reload counts")
    assert(data:find("fixture spin 3\n",1,true) and data:find("fixture wave 1\n",1,true))
    assert(not data:find("adapter_error",1,true))
    return true
end
