-- One in-process SBSE session. Inputs are observations from the game host.
-- Packages receive copies and can only award their own registered items.
local Host = require("package_host")
local Session = {}

local RESOURCE_FIELDS={"coins","credits","rolls","hearts","rerolls","essence","cost"}
local function finite(n)
    return type(n)=="number" and n==n and math.abs(n)<math.huge
end
local function integer(n)
    return finite(n) and n%1==0
end
local function resources(state)
    local r={}
    for _,name in ipairs(RESOURCE_FIELDS) do
        if finite(state[name]) then r[name]=state[name] end
    end
    return r
end

-- The descriptor is data, not a callback or a raw game-world setter.
-- Old hosts support exactly the original two string effects.
local function inventory(effectKinds, cheatKinds)
    local bag = {items={}, cheats={}, running=false, pending={}}
    local owned = {}
    local function find(owner, key)
        return assert(owned[owner] and owned[owner][key], "undefined item")
    end
    function bag.register(owner, key, label, maximum, effect)
        assert(type(key)=="string" and #key<=32 and key:match("^[a-z][a-z0-9_]*$"), "invalid item key")
        assert(type(label)=="string" and #label>0 and #label<=36 and not label:find("%c"), "invalid label")
        assert(type(maximum)=="number" and maximum>=1 and maximum<=99 and maximum%1==0, "invalid limit")
        local kind,amount
        if type(effect)=="string" then
            assert(effect=="heal_allies" or effect=="free_spins","unknown legacy item effect")
            kind=effect
        else
            assert(type(effect)=="table" and getmetatable(effect)==nil,"invalid effect descriptor")
            for k in pairs(effect) do assert(k=="kind" or k=="amount","unknown effect field") end
            kind,amount=effect.kind,effect.amount
            local cap=effectKinds[kind]
            assert(type(cap)=="table" and cap.descriptor==true,"effect descriptor not supported by this host")
            if cap.maximum then
                assert(integer(amount) and amount>=1 and amount<=cap.maximum,"effect amount outside host bounds")
            else
                assert(amount==nil,"effect does not take an amount")
            end
        end
        assert(effectKinds[kind]~=nil,"effect unavailable on this host")
        owned[owner] = owned[owner] or {}
        assert(not owned[owner][key] and #bag.items < 64, "duplicate item or full registry")
        local item = {owner=owner, key=key, label=label, maximum=maximum, effect=kind, amount=amount, quantity=0}
        owned[owner][key] = item
        bag.items[#bag.items+1] = item
    end
    -- Only the explicit built-in cheat package can register these separate
    -- menu controls; no package callback can invoke one directly.
    function bag.register_cheat(owner,key,label,kind,amount)
        assert(owner=="sbse.cheats","Cheat controls belong to the built-in cheat package")
        assert(type(key)=="string" and #key<=32 and key:match("^[a-z][a-z0-9_]*$"),"invalid cheat key")
        assert(type(label)=="string" and #label>0 and #label<=36 and not label:find("%c"),"invalid cheat label")
        local cap=cheatKinds[kind]
        assert(type(cap)=="table","unsupported cheat control")
        if cap.maximum then
            assert(integer(amount) and amount>=1 and amount<=cap.maximum,"cheat amount outside bounds")
        else
            assert(amount==nil,"cheat does not take an amount")
        end
        for _,row in ipairs(bag.cheats) do assert(row.key~=key,"duplicate cheat control") end
        assert(#bag.cheats<16,"cheat control limit")
        -- A reviewed host may clarify a legacy package's control label
        -- without changing its ID, configuration, or installed files.
        bag.cheats[#bag.cheats+1]={owner=owner,key=key,label=cap.label or label,kind=kind,
            amount=amount,toggle=cap.toggle==true,enabled=false}
    end
    function bag.clear_cheats()
        for _,row in ipairs(bag.cheats) do row.enabled=false end
    end
    function bag.count(owner, key) return find(owner,key).quantity end
    function bag.change(item, delta)
        item.quantity = item.quantity + delta
        bag.pending[#bag.pending+1] = {owner=item.owner, item=item.key,
            quantity=item.quantity, delta=delta}
    end
    function bag.give(owner, key)
        local item = find(owner,key)
        if not bag.running or bag.delivering or item.quantity>=item.maximum then return false end
        bag.change(item, 1)
        return true
    end
    function bag.flush(runtime)
        bag.delivering = true
        for _, event in ipairs(bag.pending) do
            if runtime.active(event.owner) then runtime.emit("inventory.changed", event) end
        end
        bag.pending, bag.delivering = {}, false
    end
    return bag
end

function Session.new(packages, host)
    local self = {}
    local runtime, bag, snapshot, wave, spin
    local stopped, busy = false, false
    local observation = host.observation_only == true
    local available = host.write_session or host.isolated
    if observation then available=host.available end
    assert(type(available)=="function", "missing session availability check")
    local counters = {waves=0, spins=0, used=0, cheats=0}
    local runStats={waves=0,spins=0,used=0,seconds=0,cheats=0}
    local cheatElapsed=0
    local lastResources,lastAllies
    local effectKinds=host.effect_kinds or {heal_allies={descriptor=false},free_spins={descriptor=false}}
    local cheatKinds=host.cheat_kinds or {}
    local function publish_state()
        snapshot.connected, snapshot.menu = true, host.menu()
        snapshot.playing = snapshot.active==true and not snapshot.menu
        snapshot.resources=resources(snapshot)
        if host.allied_roster~=true then snapshot.allies=nil end
        snapshot.run_stats={active=bag~=nil and bag.running==true,waves=runStats.waves,
            spins=runStats.spins,used=runStats.used,seconds=runStats.seconds,cheats=runStats.cheats}
        snapshot.capabilities={contract=2,resources=true,resource_changes=true,
            allied_roster=host.allied_roster==true,run_stats=true,items=true,
            effects=effectKinds,cheats=cheatKinds,effect_session=not observation,
            effects_enabled=not observation and (host.item_effects or host.effects)()==true,
            cheats_enabled=not observation and host.effects()==true}
        if runtime then runtime.set_state(snapshot) end
    end
    local phases = {menu=true, gameover=true, victory=true}
    local function refresh()
        assert(not stopped and available(), "modded session unavailable")
        snapshot = host.state()
        assert(type(snapshot)=="table" and type(snapshot.phase)=="string", "missing game state")
        publish_state()
        return snapshot
    end
    local function send(event, data)
        runtime.emit(event, data)
        bag.flush(runtime)
    end
    local function roster_signature(roster)
        if type(roster)~="table" or type(roster.units)~="table" then return nil end
        local parts={}
        for _,u in ipairs(roster.units) do
            parts[#parts+1]=tostring(u.hp)..":"..tostring(u.max_hp)..":"..tostring(u.living)
        end
        return table.concat(parts,";")
    end
    local function observe_changes()
        if not bag.running then return end
        local current=resources(snapshot)
        if lastResources~=nil then
            local changes={}
            for _,name in ipairs(RESOURCE_FIELDS) do
                local before,now=lastResources[name],current[name]
                if before~=now then
                    local delta=before~=nil and now~=nil and now-before or nil
                    changes[#changes+1]={name=name,previous=before,value=now,
                        available=now~=nil,delta=finite(delta) and delta or nil}
                end
            end
            if #changes>0 then send("resources.changed",{changes=changes}) end
        end
        lastResources=current
        local signature=roster_signature(snapshot.allies)
        if lastAllies~=nil and signature~=lastAllies then
            send("allies.changed",{available=signature~=nil,roster=snapshot.allies})
        elseif lastAllies==nil and signature~=nil then
            send("allies.changed",{available=true,roster=snapshot.allies})
        end
        lastAllies=signature
    end
    local function finish()
        if not bag.running then return end
        bag.running, wave, spin = false, nil, nil
        bag.clear_cheats();cheatElapsed=0
        lastResources,lastAllies=nil,nil
        publish_state()
        for _, item in ipairs(bag.items) do
            if item.quantity>0 then bag.change(item, -item.quantity) end
        end
        bag.flush(runtime)
        send("run.ended", {stats=snapshot.run_stats})
    end
    local function sync()
        local s = refresh()
        if phases[s.phase] or s.ended then
            finish()
        elseif s.active and not bag.running then
            bag.running = true
            runStats={waves=0,spins=0,used=0,seconds=0,cheats=0}
            lastResources=resources(s)
            lastAllies=roster_signature(s.allies)
            publish_state()
            send("run.started", {stage=s.stage})
        end
        return s
    end
    local function load()
        local selected, enabled = {}, {}
        for _, package in ipairs(packages) do
            local include = host.enabled(package)
            for _, dep in ipairs(package.requires) do
                if not enabled[dep] then include = false end
            end
            if include then
                selected[#selected+1] = package
                enabled[package.id] = true
            end
        end
        bag = inventory(effectKinds,cheatKinds)
        runtime = Host.addon(selected, refresh(), bag)
        runtime.start()
        for _, plugin in ipairs(runtime.report().plugins) do
            host.log(plugin.id.." "..plugin.status)
        end
        sync()
    end
    function self.reload()
        if refresh().phase~="menu" then return false, "Apply changes at the main menu" end
        finish()
        runtime.stop()
        runtime = nil
        load()
        return true, "Mod selection applied"
    end
    function self.phase(value, old)
        sync()
        send("phase.changed", {phase=value, previous=old})
    end
    function self.wave_start(id)
        local s = sync()
        if bag.running and s.active and id~=nil and wave~=id then
            wave=id
            counters.waves=counters.waves+1
            runStats.waves=runStats.waves+1
            publish_state()
            send("wave.started", {number=id, stage=s.stage})
        end
    end
    function self.wave_end(id, seconds)
        -- The host also emits this on interruption. Never infer a win here.
        refresh()
        if wave~=nil and wave==id then
            wave=nil
            send("wave.finished", {number=id, seconds=seconds})
        end
        sync()
    end
    function self.spin_start(id)
        if sync().active and bag.running and id~=nil and spin~=id then
            spin=id
            send("spin.started", {number=id})
        end
    end
    function self.spin_end(id)
        local s=sync()
        if spin~=nil and spin==id then
            spin=nil
            if s.active then
                counters.spins=counters.spins+1
                runStats.spins=runStats.spins+1
                publish_state()
                send("spin.finished", {number=id})
            end
        end
    end
    local function apply_cheat(control,automatic)
        if busy or observation or not host.effects() or not runtime.active(control.owner)
                or type(host.apply_cheat)~="function" then
            return false,"Cheat effects blocked"
        end
        busy=true
        local ok,accepted,message,changed=pcall(host.apply_cheat,control.kind,control.amount)
        busy=false
        if not ok or accepted~=true then return false,(ok and message) or "Cheat unavailable" end
        if changed==true then
            counters.cheats=counters.cheats+1
            runStats.cheats=runStats.cheats+1
            refresh()
            send("cheat.used",{kind=control.kind,amount=control.amount,automatic=automatic==true})
        end
        return true,message
    end
    function self.clear_cheats()
        if bag then bag.clear_cheats() end
        cheatElapsed=0
    end
    function self.cheats()
        local rows={}
        for _,row in ipairs(bag.cheats) do
            if runtime.active(row.owner) then rows[#rows+1]={key=row.key,label=row.label,
                kind=row.kind,amount=row.amount,toggle=row.toggle,enabled=row.enabled} end
        end
        return rows
    end
    function self.cheat(key)
        -- This entry point is host-only, reached by a deliberate menu action.
        if observation or not host.effects() then return false,"Offline cheat effects blocked" end
        local s=sync()
        if not (s.menu and s.active and bag.running) then return false,"Requires a live run and open menu" end
        for _,row in ipairs(bag.cheats) do
            if row.key==key and runtime.active(row.owner) then
                if row.toggle and row.enabled then
                    row.enabled=false
                    return true,"Disabled "..row.label
                end
                local ok,message=apply_cheat(row)
                if ok and row.toggle then row.enabled=true;cheatElapsed=0 end
                return ok,message
            end
        end
        return false,"Unknown cheat control"
    end
    function self.frame(dt,allowAutomatic)
        local s = sync()
        if bag.running and s.playing and finite(dt) and dt>=0 then
            runStats.seconds=runStats.seconds+math.min(dt,1)
            publish_state()
        end
        -- Maintenance controls run at most four times per second and only
        -- from the verified native update wrapper, never fallback sampling.
        if observation or not host.effects() then
            self.clear_cheats()
        elseif allowAutomatic==true and bag.running and s.playing and finite(dt) and dt>=0 then
            cheatElapsed=cheatElapsed+math.min(dt,1)
            if cheatElapsed>=0.25 then
                cheatElapsed=0
                for _,row in ipairs(bag.cheats) do
                    if row.enabled and runtime.active(row.owner) then
                        apply_cheat(row,true)
                    elseif row.enabled then row.enabled=false end
                end
            end
        end
        observe_changes()
        send("host.frame", {dt=dt, connected=true, menu=s.menu, playing=s.playing})
    end
    function self.menu(open)
        refresh()
        send("host.menu_changed", {open=open})
    end
    function self.use(owner, key)
        if observation then return false, "Retail observation: effects blocked" end
        if host.item_effects_supported==false then
            return false,"Item effects require isolated mode"
        end
        if busy then return false, "Effect in progress" end
        local s=sync()
        if not host.effects() then return false, "Enable item effects first" end
        if not (s.active and bag.running and runtime.active(owner)) then
            return false, "Requires a live run and active mod"
        end
        for _, item in ipairs(bag.items) do
            if item.owner==owner and item.key==key then
                if item.quantity==0 then return false, "No "..item.label.." left" end
                busy = true
                local ok, accepted, message = pcall(host.apply, item.effect, item.amount)
                busy = false
                if not ok or accepted~=true then
                    return false, (ok and message) or "Effect unavailable"
                end
                counters.used=counters.used+1
                runStats.used=runStats.used+1
                bag.change(item, -1)
                refresh()
                bag.flush(runtime)
                send("item.used",{owner=item.owner,key=item.key,effect=item.effect,amount=item.amount,quantity=item.quantity})
                observe_changes()
                host.log("Used "..item.label)
                return true, item.label.." used, "..item.quantity.." left"
            end
        end
        return false, "Unknown item"
    end
    function self.action(owner, index)
        sync()
        local ok=pcall(runtime.action,owner,index)
        bag.flush(runtime)
        if ok and runtime.active(owner) then return true,"Updated" end
        return false,"Panel action unavailable"
    end
    function self.items()
        local rows = {}
        for _, item in ipairs(bag.items) do
            if runtime.active(item.owner) then
                rows[#rows+1] = {owner=item.owner, key=item.key, label=item.label,
                    quantity=item.quantity, maximum=item.maximum, effect=item.effect, amount=item.amount}
            end
        end
        return rows
    end
    function self.panels() return runtime.panels() end
    function self.summary()
        return ("Waves %d   Spins %d   Items used %d"):format(counters.waves,counters.spins,counters.used)
    end
    function self.report()
        local result=runtime.report()
        result.observed={waves=counters.waves, spins=counters.spins, used=counters.used, cheats=counters.cheats}
        return result
    end
    function self.reset_run()
        if not stopped then finish() end
    end
    function self.stop()
        if not stopped then
            finish()
            runtime.stop()
            stopped=true
            host.log("SBSE session ended / "..self.summary())
        end
    end
    load()
    return self
end
return Session
