-- Build-specific retail adapter. Observation by default; limited writes
-- require an independently checked offline, isolated save identity.
local Observer = {}
local function integer(n)
    return type(n)=="number" and n==n and n>=0 and n<math.huge and n%1==0
end
local function finite(v)
    return type(v)=="number" and v==v and math.abs(v)<math.huge and v or nil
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
        stage=integer(b.currentStage) and b.currentStage or nil,
        coins=finite(world.coins), credits=finite(world.freeSpinCredits),
        hearts=finite(b.baseHP), rerolls=finite(world.coreFreeRerollsRemaining),
        essence=finite(world.jungsu), cost=finite(world.spinCost)}, world.battlefield
end

-- This is the only retail game mutation boundary. The user must choose an
-- earned item; the isolated-session guard is checked again immediately before
-- a bounded write. Unsupported/changed fields return failure without spending.
function Observer.apply(world,effect,guard)
    if type(guard)~="function" or guard()~=true then return false,"Effects require an isolated session" end
    local now=Observer.read(world)
    if not now.active or now.ended then return false,"No active run" end
    if effect=="free_spins" then
        if now.phase~="spin" or now.spinning or now.battling then return false,"Wait for the reels to settle" end
        local credits=rawget(world,"freeSpinCredits")
        if not integer(credits) or credits>994 then return false,"Spin credit field unavailable" end
        if guard()~=true then return false,"Isolation check failed" end
        world.freeSpinCredits=credits+5
        return world.freeSpinCredits==credits+5,"Added five spin credits"
    elseif effect=="heal_allies" then
        if not now.battling then return false,"Use a field kit during battle" end
        local b=world.battlefield
        local allies=type(b)=="table" and b.allies
        if type(allies)~="table" or #allies>256 then return false,"Ally collection unavailable" end
        local targets={}
        for _,unit in ipairs(allies) do
            if type(unit)=="table" and unit.alive~=false and not unit.dead and not unit.dying then
                local hp=rawget(unit,"hp")
                local maximum=rawget(unit,"maxHp") or rawget(unit,"maxhp")
                if finite(hp) and finite(maximum) and hp>0 and maximum>hp and maximum<=1e12 then
                    targets[#targets+1]={unit=unit,maximum=maximum}
                end
            end
        end
        if #targets==0 then return false,"No living wounded allies" end
        if guard()~=true then return false,"Isolation check failed" end
        for _,t in ipairs(targets) do t.unit.hp=t.maximum end
        return true,"Healed "..#targets.." allies"
    end
    return false,"Unsupported effect"
end

-- Called before LÖVE enters love.run. Attach after the real love.load.
function Observer.boot(engine, world, packages, Session, Menu, emit, options)
    options=options or {}
    local isolated=options.isolated==true
    local allowEffects=isolated and options.allow_effects==true
    local function identity_ok()
        return not isolated or (type(options.guard)=="table" and type(options.guard.valid)=="function"
            and options.guard.valid()==true)
    end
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
        local enabled, hud, effects={}, true, false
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
            if isolated and reason=="shutdown" then
                local ok,valid=pcall(identity_ok)
                pcall(emit,ok and valid and "isolation_shutdown" or "isolation_lost")
            end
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
            assert(identity_ok(),"Isolated save identity was not established before game initialization")
            if isolated then emit("isolation_ready") end
            menu=Menu.new(engine.graphics,options.profile or "Retail observation","F10")
            snapshot,run=Observer.read(world)
            closed,nw,ns,elapsed,completed=false,0,0,0,0
            session=Session.new(packages,{
                observation_only=not allowEffects,
                available=function() return not closed and identity_ok() end,
                isolated=function() return not closed and identity_ok() and allowEffects end,
                state=function() return Observer.read(world) end,
                menu=function() return menu.open end,
                enabled=function(p) return enabled[p.id]~=false end,
                effects=function() return effects and allowEffects and identity_ok() end,
                apply=function(effect)
                    if not (effects and allowEffects and identity_ok()) then return false,"Effects blocked" end
                    local accepted,message=Observer.apply(world,effect,identity_ok)
                    if accepted then pcall(emit,effect=="free_spins" and "effect_free_spins" or "effect_heal_allies",1) end
                    return accepted,message
                end,
                log=function() end,
            })
            local report=session.report()
            assert(report.phase=="running" and #report.plugins==#packages, "package runtime did not initialize")
            if options.starter~=false then
                assert(#report.plugins==1 and report.plugins[1].id=="sbse.provisions"
                    and report.plugins[1].status=="active","starter did not activate")
            end
            local active=0
            for _,p in ipairs(report.plugins) do if p.status=="active" then active=active+1 end end
            emit("packages_active",active)
            emit("packages_loaded",#report.plugins)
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
                local report=session.report()
                local status,r={},{}
                for _,p in ipairs(report.plugins) do status[p.id]=p.status end
                local function add(title,value,action) r[#r+1]={title,value,action} end
                add("Mode",allowEffects and (effects and "Effects on" or "Effects off") or "Effects blocked",
                    allowEffects and function()
                        if not identity_ok() then return false,"Isolated identity lost" end
                        effects=not effects;return true,effects and "Item effects enabled" or "Item effects disabled"
                    end or nil)
                add("Wave starts",tostring(report.observed.waves))
                add("Completed spins",tostring(report.observed.spins))
                add("Game phase",snapshot.phase)
                add("Inventory HUD",hud and "On" or "Off",function() hud=not hud;return true,"HUD updated" end)
                for _,p in ipairs(packages) do
                    local pkg=p
                    local value=status[pkg.id] or (enabled[pkg.id]==false and "Disabled" or "Dependency off")
                    add((pkg.name or pkg.id)..(pkg.version and "  "..pkg.version or ""),value,function()
                        if Observer.read(world).phase~="menu" then return false,"Change mods at the title screen" end
                        enabled[pkg.id]=enabled[pkg.id]==false
                        local ok,message=session.reload()
                        if ok then
                            local count=0
                            for _,p in ipairs(session.report().plugins) do
                                if p.status=="active" then count=count+1 end
                            end
                            emit("package_reload")
                            emit("packages_active",count)
                        end
                        return ok,message
                    end)
                end
                for _,item in ipairs(session.items()) do
                    local owner,key=item.owner,item.key
                    add("Use "..item.label,tostring(item.quantity).." / "..item.maximum,function()
                        return session.use(owner,key)
                    end)
                end
                for _,panel in ipairs(session.panels()) do
                    add(panel.title,panel.value)
                    for index,label in ipairs(panel.buttons) do
                        local owner,n=panel.id,index
                        add("    "..label,"Apply",function() return session.action(owner,n) end)
                    end
                end
                local live=Observer.read(world)
                for _,entry in ipairs({{"Coins","coins"},{"Spin credits","credits"},
                    {"Base HP","hearts"},{"Free rerolls","rerolls"},{"Essence","essence"},{"Spin cost","cost"}}) do
                    if live[entry[2]]~=nil then add(entry[1],tostring(live[entry[2]])) end
                end
                return r
            end
            local function select_row(n, apply)
                local list=rows()
                if not list[n] then return end
                menu.selected=n
                if apply and list[n][3] then
                    local _,message=list[n][3]()
                    menu.notice=message or "Updated"
                elseif apply then menu.notice="Read-only status"
                end
            end
            local function set_open(value)
                menu.open=value
                menu.notice=""
                session.menu(value)
                emit(value and "menu_open" or "menu_close")
            end
            local firstFrame,firstDraw=true,true
            local function observe(dt)
                assert(identity_ok(),"Isolated save identity lost")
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
                    assert(identity_ok(),"Isolated save identity lost")
                    menu.draw(session,rows(),hud and snapshot.active)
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
                        elseif (key=="return" or key=="kpenter") and not repeatKey then
                            select_row(menu.selected,true)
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
                    guarded(function() if button==1 then select_row(menu.hit(x,y) or menu.selected,false) end end)
                    return
                end
                return forward("mousepressed",x,y,button,...)
            end)
            input("mousereleased",function(x,y,button,...)
                if buttons[button] then buttons[button]=nil;return end
                return forward("mousereleased",x,y,button,...)
            end)
            input("wheelmoved",function(x,y)
                if menu.open then
                    guarded(function() if y~=0 then select_row(math.max(1,math.min(#rows(),menu.selected+(y>0 and -1 or 1))),false) end end)
                    return
                end
                return forward("wheelmoved",x,y)
            end)
            for _,name in ipairs({"mousemoved","textinput","textedited",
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
