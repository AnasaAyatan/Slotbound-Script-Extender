-- Build-specific retail adapter. Observation by default. Isolated item effects
-- and explicitly approved local-save cheat controls have separate gates.
local Observer = {}
local function integer(n)
    return type(n)=="number" and n==n and n>=0 and n<math.huge and n%1==0
end
local function finite(v)
    return type(v)=="number" and v==v and math.abs(v)<math.huge and v or nil
end
local function table_or_empty(v) return type(v)=="table" and v or {} end
-- Explicitly bounded, plain-data roster. Index is a position, never a unit
-- identity or a reference. Unknown/dense-layout changes are unavailable.
local function ally_roster(allies)
    if type(allies)~="table" or getmetatable(allies)~=nil then return nil end
    local n=0
    for k in pairs(allies) do
        n=n+1
        if n>64 or not integer(k) or k<1 or k>64 then return nil end
    end
    local r={total=n,living=0,wounded=0,hp=0,max_hp=0,units={}}
    for i=1,n do
        local u=rawget(allies,i)
        if type(u)~="table" then return nil end
        local hp=rawget(u,"hp")
        local limit=rawget(u,"maxHp") or rawget(u,"maxhp")
        if not finite(hp) or not finite(limit) or hp<0 or hp>1e12 or limit<=0 or limit>1e12 then return nil end
        local living=hp>0 and rawget(u,"alive")~=false and not rawget(u,"dead") and not rawget(u,"dying")
        local wounded=living and hp<limit
        r.units[i]={position=i,hp=hp,max_hp=limit,living=living,wounded=wounded}
        if living then
            r.living=r.living+1;r.hp=r.hp+hp;r.max_hp=r.max_hp+limit
            if wounded then r.wounded=r.wounded+1 end
        end
    end
    return r
end
-- Additive capability contract for the reviewed retail adapter. The host
-- advertises definitions even in observation mode; the launch and runtime
-- gates independently govern whether a player may use an earned item.
Observer.effect_kinds={heal_allies={descriptor=true},free_spins={descriptor=true,maximum=5},
                       grant_coins={descriptor=true,maximum=100}}
-- Candidate field mappings. No arbitrary raw setter is offered: every
-- command has a fixed field, maximum and allowed phase.
Observer.cheat_kinds={
    grant_coins={maximum=100},free_spins={maximum=5,label="Add free spins +"},heal_allies={},
    grant_essence={maximum=10},grant_rerolls={maximum=5,label="Add core redraws +"},
    floor_coins={maximum=5000,toggle=true},floor_credits={maximum=20,toggle=true,label="Maintain free spins >="},
}
function Observer.read(world)
    local b, slot = table_or_empty(world.battlefield), table_or_empty(world.slot)
    local wave, spin = table_or_empty(b.wave), table_or_empty(slot.spin)
    local result = table_or_empty(slot.result)
    local phase = type(world.phase)=="string" and world.phase or "loading"
    local ended = not not (b.gameOver or b.gameClear or table_or_empty(b.victoryPending).active)
    local waveKnown=integer(wave.id)
    local reelPhase=phase=="spin" or b.mode=="spin"
    local battlePhase=phase=="battle" or b.mode=="battle"
    -- Initial reel selection can precede allocation of the first wave.
    -- A real slot table and the spin phase are sufficient for observation.
    local active = phase~="menu" and phase~="loading" and not ended and
        ((reelPhase and (type(world.slot)=="table" or waveKnown)) or (battlePhase and waveKnown))
    local battling = active and battlePhase and waveKnown and wave.active~=false
    local reelSignal=not not spin.active
    local payoutSignal=not not table_or_empty(result.winSeq).active
    local blinkSignal=not not table_or_empty(world.slotBlink).active
    local pendingSignal=not not slot._witchTorchPending
    local rawSpinning = reelSignal or payoutSignal or blinkSignal or pendingSignal
    local spinning = active and rawSpinning
    return {phase=phase, active=active, ended=ended, battling=battling,
        spinning=spinning, wave=waveKnown and wave.id or nil,
        stage=integer(b.currentStage) and b.currentStage or nil,
        coins=finite(world.coins), credits=finite(world.freeSpinCredits), rolls=finite(world.spinsLeft),
        hearts=finite(b.baseHP), rerolls=finite(world.coreFreeRerollsRemaining),
        essence=finite(world.jungsu), cost=finite(world.spinCost),
        allies=active and ally_roster(rawget(b,"allies")) or nil}, world.battlefield,
        {reel_phase=reelPhase,battle_phase=battlePhase,slot_present=type(world.slot)=="table",
         wave_known=waveKnown,raw_spinning=rawSpinning,reel_signal=reelSignal,
         payout_signal=payoutSignal,blink_signal=blinkSignal,pending_signal=pendingSignal}
end

-- The game's ordinary spin allowance and price-waiver credits are independent.
-- A credit-only write can show FREE while spinsLeft==0 prevents actual play.
-- See the independent build-specific observation reference in docs/cheat-menu.md.
-- Both existing counters must validate before either is changed. No game
-- callback, spin index, wave index, or paid-spin accounting is overwritten.
local function change_free_spins(world,guard,amount,maintain)
    local rolls,credits=rawget(world,"spinsLeft"),rawget(world,"freeSpinCredits")
    local cap=999
    if not integer(rolls) or not integer(credits) or rolls>cap or credits>cap then
        return false,"Spin allowance or free credits unavailable",false
    end
    local nextRolls=maintain and math.max(rolls,amount) or rolls+amount
    local nextCredits=maintain and math.max(credits,amount) or credits+amount
    if nextRolls>cap or nextCredits>cap then return false,"Spin limit reached",false end
    if guard()~=true then return false,"Effect permission lost",false end
    if nextRolls==rolls and nextCredits==credits then return true,"Minimum already maintained",false end
    rawset(world,"spinsLeft",nextRolls)
    rawset(world,"freeSpinCredits",nextCredits)
    local accepted=rawget(world,"spinsLeft")==nextRolls and rawget(world,"freeSpinCredits")==nextCredits
    return accepted,accepted and ("Spins left "..rolls.." -> "..nextRolls.."; free "..credits.." -> "..nextCredits)
        or "Spin write rejected",accepted
end

-- Bounded item write; the permission guard is rechecked immediately before
-- the mutation. Unsupported/changed fields return failure without spending.
function Observer.apply(world,effect,guard,amount)
    if type(guard)~="function" or guard()~=true then return false,"Effect permission unavailable" end
    local now=Observer.read(world)
    if not now.active or now.ended then return false,"No active run" end
    if effect=="free_spins" or effect=="grant_coins" then
        local st=rawget(world,"slot")
        local spin=type(st)=="table" and rawget(st,"spin")
        if now.phase~="spin" or now.spinning or now.battling or type(spin)~="table"
            or rawget(spin,"active")~=false then return false,"Wait for the reels to settle" end
        local isSpin=effect=="free_spins"
        if amount==nil and isSpin then amount=5 end -- legacy item
        local maximum=isSpin and 5 or 100
        if not integer(amount) or amount<1 or amount>maximum then return false,"Invalid reward amount" end
        if isSpin then return change_free_spins(world,guard,amount,false) end
        local field,cap="coins",1000000
        local value=rawget(world,field)
        if not integer(value) or value>cap-amount then return false,"Resource field unavailable or at limit" end
        if guard()~=true then return false,"Effect permission lost" end
        rawset(world,field,value+amount)
        return rawget(world,field)==value+amount,"Added "..amount.." coins"
    elseif effect=="heal_allies" then
        if amount~=nil then return false,"Heal does not accept an amount" end
        if not now.battling or now.wave==nil then return false,"Use a field kit during a confirmed battle" end
        local b=rawget(world,"battlefield")
        local allies=type(b)=="table" and rawget(b,"allies")
        local roster=ally_roster(allies)
        if roster==nil then return false,"Ally collection unavailable" end
        local targets={}
        for _,row in ipairs(roster.units) do
            if row.wounded then targets[#targets+1]={unit=rawget(allies,row.position),maximum=row.max_hp} end
        end
        if #targets==0 then return false,"No living wounded allies" end
        if guard()~=true then return false,"Effect permission lost" end
        for _,t in ipairs(targets) do rawset(t.unit,"hp",t.maximum) end
        return true,"Healed "..#targets.." allies"
    end
    return false,"Unsupported effect"
end

-- Direct commands have their own receipt classification and do not consume
-- or create inventory. Free-spin commands use the same paired-counter helper.
function Observer.apply_cheat(world,kind,guard,amount)
    local spec=Observer.cheat_kinds[kind]
    if not spec or (spec.maximum and (not integer(amount) or amount<1 or amount>spec.maximum))
            or (not spec.maximum and amount~=nil) then return false,"Invalid cheat amount" end
    if type(guard)~="function" or guard()~=true then return false,"Effect permission unavailable" end
    if kind=="grant_coins" or kind=="free_spins" or kind=="heal_allies" then
        local ok,msg=Observer.apply(world,kind,guard,amount)
        return ok,msg,ok==true
    end
    local now=Observer.read(world)
    local st=rawget(world,"slot")
    local spin=type(st)=="table" and rawget(st,"spin")
    if not now.active or now.ended or now.phase~="spin" or now.spinning or now.battling
            or type(spin)~="table" or rawget(spin,"active")~=false then
        return false,"Wait for an active, settled reel phase"
    end
    if kind=="floor_credits" then return change_free_spins(world,guard,amount,true) end
    local field,cap
    if kind=="grant_essence" then field,cap="jungsu",100000
    elseif kind=="grant_rerolls" then field,cap="coreFreeRerollsRemaining",99
    elseif kind=="floor_coins" then field,cap="coins",1000000
    else return false,"Unsupported cheat" end
    local old=rawget(world,field)
    if not integer(old) or old>cap then return false,"Resource field unavailable or at limit" end
    local value=spec.toggle and math.max(old,amount) or old+amount
    if value>cap then return false,"Resource limit reached" end
    if guard()~=true then return false,"Effect permission lost" end
    if old==value then return true,"Minimum already maintained",false end
    rawset(world,field,value)
    local accepted=rawget(world,field)==value
    return accepted,accepted and ("Resource: "..old.." -> "..value) or "Write rejected",accepted
end

-- Called before LÖVE enters love.run. Attach after the real love.load.
function Observer.boot(engine, world, packages, Session, Menu, emit, options)
    options=options or {}
    local isolated=options.isolated==true
    local isolatedEffects=isolated and options.allow_effects==true
    local direct=not isolated and options.direct_cheats==true and type(options.direct_save_dir)=="string"
    local allowEffects=isolatedEffects or direct
    local function normalized(p)
        return type(p)=="string" and p:gsub("\\","/"):gsub("/+$",""):lower() or nil
    end
    local function direct_save_ok()
        if not direct then return true end
        local fs=engine.filesystem
        if type(fs)~="table" or type(fs.getSaveDirectory)~="function" then return false end
        local ok,path=pcall(fs.getSaveDirectory)
        return ok and normalized(path)~=nil and normalized(path)==normalized(options.direct_save_dir)
    end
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
        local pendingDirect=false
        local trace={loop_calls=0,update_calls=0,draw_calls=0,samples=0,fallback_samples=0,
            phase_menu=0,phase_spin=0,phase_battle=0,phase_other=0,reel_phase=0,
            reel_without_wave=0,reel_without_slot=0,raw_spin_high=0,raw_spin_rises=0,
            raw_spin_falls=0,active_samples=0,eligible_spin_rises=0,eligible_spin_falls=0,
            update_hook_missing=0,draw_hook_missing=0,menu_paused_updates=0,
            fallback_active_samples=0,raw_reel_signal=0,raw_payout_signal=0,
            raw_blink_signal=0,raw_pending_signal=0,ended_samples=0}
        local function callback_integrity()
            return engine.update==owned.update and engine.draw==owned.draw
                and trace.update_hook_missing==0 and trace.draw_hook_missing==0
                and trace.fallback_active_samples==0
        end
        local afterLoop, beforeLoop
        local function trace_summary()
            local names={}
            for name in pairs(trace) do names[#names+1]=name end
            table.sort(names)
            for _,name in ipairs(names) do pcall(emit,"trace_"..name,trace[name]) end
        end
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
            trace_summary()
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
            menu.tabs=true;menu.tab="Mods"
            snapshot,run=Observer.read(world)
            closed,nw,ns,elapsed,completed=false,0,0,0,0
            session=Session.new(packages,{
                observation_only=not allowEffects,
                effect_kinds=Observer.effect_kinds, cheat_kinds=Observer.cheat_kinds, allied_roster=true,
                available=function() return not closed and identity_ok() end,
                isolated=function() return not closed and identity_ok() and isolatedEffects end,
                write_session=function() return not closed and identity_ok() and allowEffects end,
                state=function() return Observer.read(world) end,
                menu=function() return menu.open end,
                enabled=function(p) return enabled[p.id]~=false end,
                effects=function()
                    return effects and allowEffects and identity_ok() and direct_save_ok()
                        and callback_integrity()
                end,
                item_effects_supported=isolatedEffects,
                item_effects=function()
                    return effects and isolatedEffects and identity_ok() and callback_integrity()
                end,
                apply=function(effect,amount)
                    if not (effects and isolatedEffects and identity_ok()
                        and callback_integrity()) then
                        return false,"Effects blocked: callback integrity required" end
                    local accepted,message=Observer.apply(world,effect,function()
                        return effects and isolatedEffects and identity_ok() and callback_integrity()
                    end,amount)
                    if accepted then pcall(emit,"effect_"..effect,1) end
                    return accepted,message
                end,
                apply_cheat=function(kind,amount)
                    local function gate()
                        return effects and allowEffects and identity_ok() and direct_save_ok() and callback_integrity()
                    end
                    if not gate() then return false,"Cheat effects blocked" end
                    local accepted,message,changed=Observer.apply_cheat(world,kind,gate,amount)
                    if accepted and changed then pcall(emit,"cheat_"..kind,1) end
                    return accepted,message,changed
                end,
                log=function() end,
            })
            local report=session.report()
            assert(report.phase=="running" and #report.plugins==#packages, "package runtime did not initialize")
            if options.starter~=false then
                assert(#report.plugins==1 and report.plugins[1].id=="sbse.provisions"
                    and report.plugins[1].status=="active","starter did not activate")
            end
            local lastHealth={}
            local function publish_health(r)
                local health={active=0,failed=0,blocked=0}
                for _,p in ipairs(r.plugins) do
                    if health[p.status]~=nil then health[p.status]=health[p.status]+1 end
                end
                -- Counters only; arbitrary mod log messages and settings are
                -- deliberately excluded from the persistent session receipt.
                for _,status in ipairs({"active","failed","blocked"}) do
                    if health[status]~=lastHealth[status] then
                        emit("packages_"..status,health[status])
                    end
                end
                lastHealth=health
            end
            publish_health(report)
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
                local mode=allowEffects and (effects and "Effects on" or "Effects off") or "Effects blocked"
                if direct then
                    mode=not direct_save_ok() and "Save folder mismatch"
                        or not callback_integrity() and "Effects blocked"
                        or effects and "Local cheats on"
                        or pendingDirect and "Confirm offline" or "Local cheats off"
                end
                add("Mode",mode,allowEffects and function()
                    if not callback_integrity() then return false,"Effects blocked: callback integrity lost" end
                    if not identity_ok() then return false,"Isolated identity lost" end
                    if not direct_save_ok() then
                        pendingDirect=false;effects=false;session.clear_cheats()
                        return false,"Approved save folder does not match"
                    end
                    if direct and not effects and not pendingDirect then
                        pendingDirect=true
                        return false,"Local saves change. Enter again if offline."
                    end
                    pendingDirect=false
                    effects=not effects
                    if not effects then session.clear_cheats() end
                    if direct then
                        pcall(emit,effects and "direct_cheats_enabled" or "direct_cheats_disabled",1)
                    end
                    return true,effects and "Effects enabled" or "Effects disabled"
                end or nil)
                if menu.tab=="Cheats" then
                    local cheats=session.cheats()
                    local live=Observer.read(world)
                    add("Session",direct and "Normal saves (local)" or isolatedEffects and "Offline disposable" or "Observation only")
                    add("Game phase",live.phase)
                    if #cheats==0 then
                        add("SBSE Cheats","Add / request in manager")
                    else
                        for _,control in ipairs(cheats) do
                            local key=control.key
                            local label=control.label..(control.amount and (" "..control.amount) or "")
                            local value=not (allowEffects and effects and direct_save_ok() and callback_integrity()) and "Blocked"
                                or not live.active and "Start a run"
                                or control.toggle and (control.enabled and "On" or "Off") or "Apply"
                            add(label,value,function() return session.cheat(key) end)
                        end
                    end
                    add("Cheat changes",tostring(report.observed.cheats))
                    for _,entry in ipairs({{"Coins","coins"},{"Spins left","rolls"},{"Free credits","credits"},{"Essence","essence"},{"Core redraws","rerolls"}}) do
                        if live[entry[2]]~=nil then add(entry[1],tostring(live[entry[2]])) end
                    end
                    return r
                end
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
                            emit("package_reload")
                            publish_health(session.report())
                        end
                        return ok,message
                    end)
                end
                for _,item in ipairs(session.items()) do
                    local owner,key=item.owner,item.key
                    local label=item.label
                    if item.amount then
                        label=label.." (+"..item.amount..(item.effect=="grant_coins" and " coins)" or " free spins)")
                    end
                    add("Use "..label,tostring(item.quantity).." / "..item.maximum,function()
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
                for _,entry in ipairs({{"Coins","coins"},{"Spins left","rolls"},{"Free credits","credits"},
                    {"Base HP","hearts"},{"Core redraws","rerolls"},{"Essence","essence"},{"Spin cost","cost"}}) do
                    if live[entry[2]]~=nil then add(entry[1],tostring(live[entry[2]])) end
                end
                if live.allies then
                    add("Allies living",tostring(live.allies.living).." / "..live.allies.total)
                    add("Allies wounded",tostring(live.allies.wounded))
                end
                return r
            end
            local function select_row(n, apply)
                local list=rows()
                if not list[n] then return end
                if n~=1 then pendingDirect=false end
                menu.selected=n
                if apply and list[n][3] then
                    local _,message=list[n][3]()
                    publish_health(session.report())
                    menu.notice=message or "Updated"
                elseif apply then menu.notice="Read-only status"
                end
            end
            local function set_open(value)
                menu.open=value
                pendingDirect=false
                menu.notice=value and not callback_integrity() and "Observation fallback: pause not verified" or ""
                session.menu(value)
                publish_health(session.report())
                emit(value and "menu_open" or "menu_close")
            end
            local firstFrame,firstDraw=true,true
            local rawWas=false
            local function observe(dt,fromUpdate)
                assert(identity_ok(),"Isolated save identity lost")
                local now,identity,signals=Observer.read(world)
                if direct and (not direct_save_ok() or (snapshot.active and
                    (now.ended or now.phase=="menu" or now.phase=="gameover" or now.phase=="victory"))) then
                    if effects then pcall(emit,"direct_cheats_disabled",1) end
                    effects=false;pendingDirect=false;session.clear_cheats()
                end
                trace.samples=trace.samples+1
                local bucket=now.phase=="menu" and "phase_menu" or now.phase=="spin" and "phase_spin"
                    or now.phase=="battle" and "phase_battle" or "phase_other"
                trace[bucket]=trace[bucket]+1
                if signals.reel_phase then
                    trace.reel_phase=trace.reel_phase+1
                    if not signals.wave_known then trace.reel_without_wave=trace.reel_without_wave+1 end
                    if not signals.slot_present then trace.reel_without_slot=trace.reel_without_slot+1 end
                end
                if signals.raw_spinning then trace.raw_spin_high=trace.raw_spin_high+1 end
                if signals.raw_spinning and not rawWas then trace.raw_spin_rises=trace.raw_spin_rises+1 end
                if rawWas and not signals.raw_spinning then trace.raw_spin_falls=trace.raw_spin_falls+1 end
                rawWas=signals.raw_spinning
                if now.active then trace.active_samples=trace.active_samples+1 end
                if now.ended then trace.ended_samples=trace.ended_samples+1 end
                if signals.reel_signal then trace.raw_reel_signal=trace.raw_reel_signal+1 end
                if signals.payout_signal then trace.raw_payout_signal=trace.raw_payout_signal+1 end
                if signals.blink_signal then trace.raw_blink_signal=trace.raw_blink_signal+1 end
                if signals.pending_signal then trace.raw_pending_signal=trace.raw_pending_signal+1 end
                -- Do not reset a fresh run when its battlefield table is first
                -- allocated, or briefly absent during reel selection.
                if (identity~=nil and run~=nil and identity~=run)
                    or (snapshot.active and now.phase=="menu") then
                    session.reset_run()
                    snapshot,run=Observer.read({}),identity
                    elapsed=0
                end
                if snapshot.battling and (not now.battling or now.wave~=snapshot.wave) then
                    if not now.ended then session.wave_end(snapshot.wave,elapsed) end
                end
                if snapshot.spinning and not now.spinning and now.active and snapshot.active then
                    trace.eligible_spin_falls=trace.eligible_spin_falls+1
                    session.spin_end(ns)
                end
                if now.phase~=snapshot.phase then session.phase(now.phase,snapshot.phase) end
                if now.battling and (not snapshot.battling or now.wave~=snapshot.wave) then
                    session.wave_start(now.wave)
                    elapsed=0
                end
                if now.battling then elapsed=elapsed+dt end
                if now.spinning and not snapshot.spinning then
                    trace.eligible_spin_rises=trace.eligible_spin_rises+1
                    ns=ns+1
                    session.spin_start(ns)
                end
                snapshot=now
                if identity~=nil then run=identity elseif now.phase=="menu" then run=nil end
                session.frame(dt,fromUpdate==true)
                local currentReport=session.report()
                publish_health(currentReport)
                local counts=currentReport.observed
                if counts.waves~=nw then nw=counts.waves;emit("wave",nw) end
                if counts.spins~=completed then
                    completed=counts.spins
                    if counts.spins>0 then emit("spin",counts.spins) end
                end
                if firstFrame then firstFrame=false;emit("frame") end
            end
            wrap("update",function(dt)
                trace.update_calls=trace.update_calls+1
                if not menu.open then
                    forward("update",dt)
                    guarded(observe,dt,true)
                else
                    trace.menu_paused_updates=trace.menu_paused_updates+1
                end
            end)
            wrap("draw",function(...)
                trace.draw_calls=trace.draw_calls+1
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
                        elseif key=="tab" and not repeatKey then
                            menu.tab=menu.tab=="Mods" and "Cheats" or "Mods"
                            menu.selected=1;menu.notice="";pendingDirect=false
                        elseif key=="up" or key=="down" or key=="pageup" or key=="pagedown"
                            or key=="home" or key=="end" then
                            local count=#rows()
                            local delta=key=="up" and -1 or key=="down" and 1
                                or key=="pageup" and -menu.page_size() or key=="pagedown" and menu.page_size()
                                or key=="home" and -count or count
                            menu.move(delta,count)
                            pendingDirect=false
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
                    guarded(function()
                        if button==1 then
                            local tab=menu.hit_tab(x,y)
                            if tab then
                                if tab~=menu.tab then
                                    menu.tab=tab
                                    menu.selected=1;menu.notice="";pendingDirect=false
                                end
                            else
                                local row=menu.hit(x,y)
                                if row then select_row(row,false) end
                            end
                        end
                    end)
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
            -- If the game changes or bypasses update during a phase transition,
            -- sample once after the real loop. Never double-count a normal frame.
            local sampledBefore
            beforeLoop=function()
                trace.loop_calls=trace.loop_calls+1
                sampledBefore=trace.samples
            end
            afterLoop=function()
                if closed then return end
                if engine.update~=owned.update then trace.update_hook_missing=trace.update_hook_missing+1 end
                if engine.draw~=owned.draw then trace.draw_hook_missing=trace.draw_hook_missing+1 end
                if not menu.open and sampledBefore==trace.samples then
                    trace.fallback_samples=trace.fallback_samples+1
                    local dt=0
                    if engine.timer and type(engine.timer.getDelta)=="function" then
                        local ok,value=pcall(engine.timer.getDelta)
                        if ok and finite(value) and value>=0 then dt=math.min(value,1) end
                    end
                    guarded(observe,dt,false)
                    if snapshot.active then trace.fallback_active_samples=trace.fallback_active_samples+1 end
                end
                if not callback_integrity() or not direct_save_ok() then
                    effects=false;pendingDirect=false;session.clear_cheats()
                end
            end
            emit("ready")
        end
        local ok,err=pcall(attach)
        if not ok then stop("adapter_error",err) end
        if closed or type(loop)~="function" or not beforeLoop then return loop end
        local function pack(...) return {n=select("#",...),...} end
        return function(...)
            if closed then return loop(...) end
            beforeLoop()
            local result=pack(loop(...))
            -- A truthy result is LÖVE's exit signal; don't sample after quit.
            if not result[1] then afterLoop() end
            return unpack(result,1,result.n)
        end
    end
    return true
end
return Observer
