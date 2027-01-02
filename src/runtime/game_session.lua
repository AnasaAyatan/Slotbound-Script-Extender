-- One in-process SBSE session. Inputs are observations from the game host.
-- Packages receive copies and can only award their own registered items.
local Host = require("package_host")
local Session = {}

local function inventory()
    local bag = {items={}, running=false, pending={}}
    local owned = {}
    local function find(owner, key)
        return assert(owned[owner] and owned[owner][key], "undefined item")
    end
    function bag.register(owner, key, label, maximum, effect)
        assert(type(key)=="string" and #key<=32 and key:match("^[a-z][a-z0-9_]*$"), "invalid item key")
        assert(type(label)=="string" and #label>0 and #label<=36 and not label:find("%c"), "invalid label")
        assert(type(maximum)=="number" and maximum>=1 and maximum<=99 and maximum%1==0, "invalid limit")
        assert(effect=="heal_allies" or effect=="free_spins", "unknown item effect")
        owned[owner] = owned[owner] or {}
        assert(not owned[owner][key] and #bag.items < 64, "duplicate item or full registry")
        local item = {owner=owner, key=key, label=label, maximum=maximum, effect=effect, quantity=0}
        owned[owner][key] = item
        bag.items[#bag.items+1] = item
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
    local available = host.isolated
    if observation then available=host.available end
    assert(type(available)=="function", "missing session availability check")
    local counters = {waves=0, spins=0, used=0}
    local phases = {menu=true, gameover=true, victory=true}
    local function refresh()
        assert(not stopped and available(), "modded session unavailable")
        snapshot = host.state()
        assert(type(snapshot)=="table" and type(snapshot.phase)=="string", "missing game state")
        snapshot.connected, snapshot.menu = true, host.menu()
        snapshot.playing = snapshot.active==true and not snapshot.menu
        if runtime then runtime.set_state(snapshot) end
        return snapshot
    end
    local function send(event, data)
        runtime.emit(event, data)
        bag.flush(runtime)
    end
    local function finish()
        if not bag.running then return end
        bag.running, wave, spin = false, nil, nil
        for _, item in ipairs(bag.items) do
            if item.quantity>0 then bag.change(item, -item.quantity) end
        end
        bag.flush(runtime)
        send("run.ended", {})
    end
    local function sync()
        local s = refresh()
        if phases[s.phase] or s.ended then
            finish()
        elseif s.active and not bag.running then
            bag.running = true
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
        bag = inventory()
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
                send("spin.finished", {number=id})
            end
        end
    end
    function self.frame(dt)
        local s = sync()
        send("host.frame", {dt=dt, connected=true, menu=s.menu, playing=s.playing})
    end
    function self.menu(open)
        refresh()
        send("host.menu_changed", {open=open})
    end
    function self.use(owner, key)
        if observation then return false, "Retail observation: effects blocked" end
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
                local ok, accepted, message = pcall(host.apply, item.effect)
                busy = false
                if not ok or accepted~=true then
                    return false, (ok and message) or "Effect unavailable"
                end
                counters.used=counters.used+1
                bag.change(item, -1)
                refresh()
                bag.flush(runtime)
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
                    quantity=item.quantity, maximum=item.maximum, effect=item.effect}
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
        result.observed={waves=counters.waves, spins=counters.spins, used=counters.used}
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
