-- Exercise the actual exported Lua file against both in-process boundaries.
return function(descriptor, kind)
    local id = "slotbound_mods"
    local depth, lines = 0, {}
    local function nop() end
    local g = {getDimensions=function() return 1000,700 end,
        newFont=function() return {getWidth=function(_,s) return #s*8 end} end,
        push=function() depth=depth+1 end, pop=function() depth=depth-1 end,
        setShader=nop, setScissor=nop, origin=nop, setFont=nop, setColor=nop,
        translate=nop, scale=nop, rectangle=nop, print=function(s) lines[#lines+1]=s end}
    love = {graphics=g, filesystem={getIdentity=function() return id end}}
    if kind=="install" then
        id="sbse_dev"
        local world={phase="menu"}
        local frames,keys,quit=0,{},false
        local update=function() frames=frames+1 end
        love.update=update
        love.keypressed=function(k) keys[#keys+1]=k end
        love.quit=function() return not quit end
        local options={world=world,isolated=function() return true end,log=nop}
        local ui=descriptor.install(options)
        assert(not pcall(descriptor.install,options))
        love.update(.01)
        love.keypressed("a")
        love.keypressed("f10")
        love.keypressed("down")
        love.textinput("hidden")
        love.update(.01)
        love.draw()
        assert(ui.is_open() and #lines>0 and frames==1 and #keys==1)
        assert(love.quit() and ui.is_open())
        love.focus(false)
        love.update(.01)
        love.keypressed("a")
        assert(not ui.is_open() and frames==2 and #keys==2)
        quit=true
        assert(not love.quit() and love.update==update and love.draw==nil)
        assert(ui.report().runtime.phase=="stopped")
        return true
    end
    if kind=="source" then
        local w={phase="menu",freeSpinCredits=0}
        local options={world=w, isolated=function() return true end, log=nop}
        assert(not pcall(descriptor.attach,options))
        id="sbse_dev"
        local ui=descriptor.attach(options)
        local function press(k)
            assert(ui.keypressed(k,k,false))
            assert(ui.keyreleased(k))
        end
        ui.update(0.02)
        assert(not ui.keypressed("x"))
        press("f10")
        assert(ui.keypressed("f10","f10",true) and ui.is_open())
        ui.draw()
        assert(depth==0 and table.concat(lines," "):find("Field kit"))
        assert(ui.mousepressed(200,210,1))
        assert(ui.mousereleased(200,210,1))
        assert(ui.mousepressed(200,305,1))
        assert(#ui.report().items==0)
        ui.mousepressed(200,305,1)
        assert(#ui.report().items==2)
        press("escape")
        local living, dead = {hp=3,maxhp=8}, {hp=0,maxhp=5,dead=true}
        w.battlefield={wave={id=2,active=true},allies={living,dead}}
        w.phase="battle"
        for n=1,100 do ui.update(0.02) end
        assert(ui.report().items[1].quantity==1)
        press("f10")
        ui.mousepressed(200,350,1)
        assert(living.hp==8 and dead.hp==0 and ui.report().items[1].quantity==0)
        ui.mousepressed(200,305,1)
        assert(ui.report().notice:find("main menu") and #ui.report().items==2)
        ui.focus(false)
        assert(not ui.is_open())
        w.slot={spin={active=false}}
        w.phase="spin"
        for n=1,3 do
            w.slot.spin.active=true
            ui.update(.01)
            w.slot.spin.active=false
            ui.update(.01)
        end
        assert(ui.report().items[2].quantity==1)
        press("f10")
        ui.mousepressed(200,390,1)
        assert(w.freeSpinCredits==5 and ui.report().items[2].quantity==0)
        local observed=ui.report().runtime.observed
        assert(observed.waves==1 and observed.spins==3 and observed.used==2)
        press("f10")
        w.phase="battle"
        ui.update(.01)
        assert(ui.report().items[1].quantity==1)
        w.battlefield={wave={id=1,active=false}}
        w.phase="spin"
        ui.update(.01)
        assert(ui.report().items[1].quantity==0)
        id="Slotbound_full"
        ui.update(.1)
        assert(ui.report().runtime.phase=="stopped" and not ui.is_open())
        ui.shutdown()
        return true
    end
    local settings, actions, events, calls = {}, {}, {}, {}
    for k,v in pairs(descriptor.settings) do settings[k]=v.default end
    local state={phase="menu",active=false}
    local reject=false
    SlotboundModAPI = {version=1,invoke=function(owner,key)
        assert(owner=="cheats")
        calls[#calls+1]=key
        if reject then return false,"Unavailable" end
        return true
    end}
    local context = {
        get=function(key) return settings[key] end,
        on=function(event,fn) events[event]=fn end,
        state=function()
            local s={}
            for k,v in pairs(state) do s[k]=v end
            return s
        end,
        log=nop,
        action=function(key, title, fn)
            assert(not actions[key] and key:match("^[a-z][a-z0-9_]*$"))
            actions[key]=fn
        end
    }
    id="Slotbound_full"
    assert(not pcall(descriptor.setup,context))
    id="slotbound_mods"
    descriptor.setup(context)
    events.ready()
    if kind=="broken" then
        assert(select(2,actions.status()):find("failed"))
        assert(not actions.use_1)
        events.shutdown()
        return true
    end
    assert(select(2,actions.status()):find("sbse.provisions active",1,true))
    state.phase,state.active,state.stage="battle",true,1
    events.phaseChanged("battle","menu")
    events.waveStarted(4)
    events.waveStarted(4)
    events.update(0.05)
    events.draw()
    assert(depth==0 and table.concat(lines," "):find("Kits 1"))
    assert(not actions.use_1() and #calls==0)
    settings.effects=1
    reject=true
    assert(not actions.use_1() and calls[1]=="heal")
    reject=false
    assert(actions.use_1() and not actions.use_1() and #calls==2)
    events.waveEnded(4,1.2)
    state.phase="spin"
    events.phaseChanged("spin","battle")
    for i=1,2 do
        events.spinStarted(i)
        events.spinEnded(i)
        events.spinEnded(i)
    end
    assert(not actions.use_2())
    events.spinStarted(3)
    events.spinEnded(3)
    assert(actions.use_2() and calls[#calls]=="free")
    assert(not actions.use_2())
    assert(select(2,actions.status()):find("Waves 1   Spins 3   Items used 2",1,true))
    events.waveStarted(5)
    state.phase,state.active="menu",false
    events.phaseChanged("menu","battle")
    state.phase,state.active="spin",true
    events.phaseChanged("spin","menu")
    assert(not actions.use_1())
    events.shutdown()
    assert(not actions.use_1())
    return true
end
