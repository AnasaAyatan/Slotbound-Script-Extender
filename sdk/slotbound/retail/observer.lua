-- Retail observation adapter. No writable game world, native calls or game
-- save operations. The launcher authenticates the exact installation first.
local Observer = {}
local function integer(n)
    return type(n)=="number" and n==n and n>=0 and n<math.huge and n%1==0
end
local function table_or_empty(v) return type(v)=="table" and v or {} end
function Observer.read(world)
    local b, slot = table_or_empty(world.battlefield), table_or_empty(world.slot)
    local wave, spin = table_or_empty(b.wave), table_or_empty(slot.spin)
    local result = table_or_empty(slot.result)
    local phase = type(world.phase)=="string" and world.phase or "loading"
    local ended = not not (b.gameOver or b.gameClear or table_or_empty(b.victoryPending).active)
    local active = phase~="menu" and phase~="loading" and
        (b.mode=="battle" or b.mode=="spin" or phase=="battle" or phase=="spin")
        and integer(wave.id) and not ended
    local battling = active and (b.mode=="battle" or phase=="battle") and wave.active~=false
    local spinning = active and not not (spin.active or table_or_empty(result.winSeq).active
        or table_or_empty(world.slotBlink).active or slot._witchTorchPending)
    return {phase=phase, active=active, ended=ended, battling=battling,
        spinning=spinning, wave=integer(wave.id) and wave.id or nil,
        stage=integer(b.currentStage) and b.currentStage or nil}, world.battlefield
end

-- Called before LÖVE enters love.run. Attach after the real love.load.
function Observer.boot(engine, world, packages, Session, Menu, emit)
    assert(type(engine.run)=="function", "missing LÖVE main loop")
    local originalRun=engine.run
    local attached=false
    emit("boot")
    engine.run=function(...)
        engine.run=originalRun
        local loop=originalRun(...)
        if attached then return loop end
        attached=true
        local previous, owned, targets={}, {}, {}
        local session, menu, closed, snapshot, run, nw, ns, elapsed, completed
        local keys, buttons={}, {}
        local function restore()
            for name, wrapper in pairs(owned) do
                local target=targets[name]
                if target[name]==wrapper then target[name]=previous[name] end
            end
        end
        local function stop(reason,detail)
            if closed then return end
            closed=true
            restore()
            if session then pcall(session.stop) end
            pcall(emit,reason,0,detail)
        end
        local function guarded(fn,...)
            local ok, value=pcall(fn,...)
            if not ok then stop("adapter_error",value) end
            return ok and value
        end
        local function attach()
            local major,minor=engine.getVersion()
            assert(major==11 and minor==5,"unsupported engine")
            assert(type(engine.update)=="function" and type(engine.draw)=="function","missing callbacks")
            menu=Menu.new(engine.graphics,"Retail observation","F10")
            snapshot,run=Observer.read(world)
            closed,nw,ns,elapsed,completed=false,0,0,0,0
            session=Session.new(packages,{
                observation_only=true, available=function() return not closed end,
                state=function() return Observer.read(world) end,
                menu=function() return menu.open end, enabled=function() return true end,
                effects=function() return false end,
                apply=function() return false,"Retail observation: effects blocked" end,
                log=function() end,
            })
            local report=session.report()
            assert(report.phase=="running" and #report.plugins==1
                and report.plugins[1].id=="sbse.provisions" and report.plugins[1].status=="active",
                "starter did not activate")
            local function forward(name,...)
                local callback=previous[name]
                if callback then return callback(...) end
            end
            local function wrap(name,fn,target)
                target=target or engine
                previous[name],owned[name],targets[name]=target[name],fn,target
                target[name]=fn
            end
            -- The game may route physical events through love.handlers rather
            -- than forwarding to love.keypressed. Wrap that public dispatcher
            -- once, falling back to ordinary callbacks if it is absent.
            local function input(name,fn)
                local handlers=engine.handlers
                local target=type(handlers)=="table" and type(handlers[name])=="function" and handlers or engine
                wrap(name,fn,target)
            end
            local function rows()
                local counts=session.report().observed
                local r={{"Field provisions","Active"},{"Mode","Effects blocked"},
                    {"Wave starts",tostring(counts.waves)},{"Completed spins",tostring(counts.spins)},
                    {"Game phase",snapshot.phase}}
                for _,item in ipairs(session.items()) do
                    r[#r+1]={item.label,tostring(item.quantity).." / "..item.maximum}
                end
                return r
            end
            local function set_open(value)
                menu.open=value
                session.menu(value)
                emit(value and "menu_open" or "menu_close")
            end
            local firstFrame,firstDraw=true,true
            local function observe(dt)
                local now,identity=Observer.read(world)
                if identity~=run or (snapshot.active and now.phase=="menu") then
                    session.reset_run()
                    snapshot,run=Observer.read({}),identity
                    elapsed=0
                end
                if snapshot.battling and (not now.battling or now.wave~=snapshot.wave) then
                    if not now.ended then session.wave_end(snapshot.wave,elapsed) end
                end
                if snapshot.spinning and not now.spinning and now.active and snapshot.active then
                    session.spin_end(ns)
                end
                if now.phase~=snapshot.phase then session.phase(now.phase,snapshot.phase) end
                if now.battling and (not snapshot.battling or now.wave~=snapshot.wave) then
                    session.wave_start(now.wave)
                    elapsed=0
                end
                if now.battling then elapsed=elapsed+dt end
                if now.spinning and not snapshot.spinning then
                    ns=ns+1
                    session.spin_start(ns)
                end
                snapshot,run=now,identity
                session.frame(dt)
                local counts=session.report().observed
                if counts.waves~=nw then nw=counts.waves;emit("wave",nw) end
                if counts.spins~=completed then
                    completed=counts.spins
                    if counts.spins>0 then emit("spin",counts.spins) end
                end
                if firstFrame then firstFrame=false;emit("frame") end
            end
            wrap("update",function(dt)
                if not menu.open then
                    forward("update",dt)
                    guarded(observe,dt)
                end
            end)
            wrap("draw",function(...)
                forward("draw",...)
                guarded(function()
                    menu.draw(session,rows(),snapshot.active)
                    if menu.open and firstDraw then firstDraw=false;emit("menu_draw") end
                end)
            end)
            input("keypressed",function(key,scan,repeatKey)
                if key=="f10" or menu.open then
                    keys[key]=true
                    guarded(function()
                        if (key=="f10" or key=="escape") and not repeatKey then set_open(not menu.open)
                        elseif key=="up" or key=="down" then
                            menu.selected=math.max(1,math.min(#rows(),menu.selected+(key=="up" and -1 or 1)))
                        end
                    end)
                    return
                end
                return forward("keypressed",key,scan,repeatKey)
            end)
            input("keyreleased",function(key,...)
                if keys[key] then keys[key]=nil;return end
                return forward("keyreleased",key,...)
            end)
            input("mousepressed",function(x,y,button,...)
                if menu.open then
                    buttons[button]=true
                    guarded(function() menu.selected=menu.hit(x,y) or menu.selected end)
                    return
                end
                return forward("mousepressed",x,y,button,...)
            end)
            input("mousereleased",function(x,y,button,...)
                if buttons[button] then buttons[button]=nil;return end
                return forward("mousereleased",x,y,button,...)
            end)
            for _,name in ipairs({"wheelmoved","mousemoved","textinput","textedited",
                "gamepadpressed","gamepadreleased","gamepadaxis","joystickpressed","joystickreleased",
                "touchpressed","touchreleased","touchmoved"}) do
                input(name,function(...) if not menu.open then return forward(name,...) end end)
            end
            input("focus",function(focused,...)
                if not focused and menu.open then guarded(set_open,false) end
                return forward("focus",focused,...)
            end)
            wrap("quit",function(...)
                local veto=forward("quit",...)
                if not veto then stop("shutdown") end
                return veto
            end)
            emit("ready")
        end
        local ok,err=pcall(attach)
        if not ok then stop("adapter_error",err) end
        return loop
    end
    return true
end
return Observer
