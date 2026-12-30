-- Cooperative source integration. Called from the host's Lua entry point.
-- Use attach for manual routing or install for reversible LÖVE callback wrappers.
local Session = require("game_session")
local Menu = require("game_menu")
local Embed = {}
local installed

-- Optional binding for a Slotbound source build which exposes these Lua fields.
-- A port with local state may supply an equivalent state() and apply() instead.
local function binding(world)
    local function state()
        local b, reels = world.battlefield or {}, world.slot or {}
        local wave, spin = b.wave or {}, reels.spin or {}
        local phase = world.phase or "loading"
        local ended = b.gameOver or b.gameClear or (b.victoryPending and b.victoryPending.active)
        local active = (phase=="battle" or phase=="spin") and b.wave~=nil and not ended
        return {phase=phase, active=active, ended=not not ended,
            battling=active and phase=="battle" and wave.active==true,
            spinning=active and phase=="spin" and spin.active==true,
            wave=wave.id, stage=b.currentStage or world.CurrentStage,
            coins=world.coins, credits=world.freeSpinCredits, hearts=b.baseHP,
            rerolls=world.coreFreeRerollsRemaining, essence=world.jungsu, cost=world.spinCost}
    end
    local function apply(effect)
        if not state().active then return false,"No active run" end
        if effect=="free_spins" then
            local credits = world.freeSpinCredits
            if type(credits)=="number" and credits%1==0 and credits>=0 and credits<=994 then
                world.freeSpinCredits=credits+5
                return true
            end
        elseif effect=="heal_allies" then
            local healed=0
            for _,unit in ipairs(world.battlefield.allies or {}) do
                local hp,limit=unit.hp,unit.maxHp or unit.maxhp
                if unit.alive~=false and not unit.dead and not unit.dying and
                   type(hp)=="number" and type(limit)=="number" and hp>0 and hp<limit and limit<math.huge then
                    unit.hp=limit
                    healed=healed+1
                end
            end
            if healed==0 then return false,"No wounded allies" end
            return true
        end
        return false,"Effect unavailable"
    end
    return state,apply,function() return world.battlefield end
end

function Embed.new(profile, packages, options)
    assert(type(options)=="table" and type(options.isolated)=="function", "provide a session isolation check")
    local engine=options.love or love
    local function isolated()
        return engine.filesystem.getIdentity()=="sbse_dev" and options.isolated()==true
    end
    assert(isolated(),"requires isolated sbse_dev profile")
    local state,apply,runId = options.state,options.apply,options.run_id
    if options.world then state,apply,runId=binding(options.world) end
    assert(type(state)=="function" and type(apply)=="function" and type(runId)=="function",
        "provide world or state, apply and run_id callbacks")
    local menu = Menu.new(engine.graphics,profile,"F10")
    local enabled, hud, effects = {}, true, false
    local session=Session.new(packages,{
        log=options.log or print, state=state, isolated=isolated,
        menu=function() return menu.open end, effects=function() return effects end,
        enabled=function(p) return enabled[p.id]~=false end, apply=apply
    })

    local ui = {}
    local closed, previous, lastRun, elapsed, spins = false,nil,nil,0,0
    function ui.shutdown()
        if not closed then
            closed=true
            menu.open=false
            session.stop()
        end
    end
    local function valid()
        if closed then return false end
        if isolated() then return true end
        ui.shutdown()
        return false
    end
    function ui.is_open() return valid() and menu.open end
    function ui.update(dt)
        if not valid() or menu.open then return end
        local now, run = state(), runId()
        if previous and lastRun~=run then
            session.reset_run()
            previous, spins, elapsed = nil,0,0
        end
        if previous and previous.battling and (not now.battling or now.wave~=previous.wave) then
            session.wave_end(previous.wave,elapsed)
        end
        if previous and previous.spinning and not now.spinning then session.spin_end(spins) end
        if not previous or now.phase~=previous.phase then
            session.phase(now.phase,previous and previous.phase)
        end
        if now.battling then
            if not previous or not previous.battling or previous.wave~=now.wave then
                elapsed=0
                session.wave_start(now.wave)
            end
            elapsed=elapsed+dt
        end
        if now.spinning and not (previous and previous.spinning) then
            spins=spins+1
            session.spin_start(spins)
        end
        if now.phase=="menu" or now.ended then spins=0 end
        previous,lastRun=now,run
        session.frame(dt)
    end

    local function rows()
        local status, result = {}, {}
        for _,p in ipairs(session.report().plugins) do status[p.id]=p.status end
        local function add(title,value,fn) result[#result+1]={title,value,fn} end
        add("Allow item effects",effects and "On" or "Off",function() effects=not effects end)
        add("Show inventory HUD",hud and "On" or "Off",function() hud=not hud end)
        for _,p in ipairs(packages) do
            local id=p.id
            add(id.."   "..p.version,status[id] or (enabled[id]==false and "off" or "dependency off"),function()
                if state().phase~="menu" then return false,"Change mods at the main menu" end
                enabled[id]=enabled[id]==false
                return session.reload()
            end)
        end
        for _,item in ipairs(session.items()) do
            local effect=item.effect=="free_spins" and "+5 spins" or "heal allies"
            add("Use "..item.label.."   /   "..effect,item.quantity.." of "..item.maximum,function()
                return session.use(item.owner,item.key)
            end)
        end
        for _,panel in ipairs(session.panels()) do
            add(panel.title,panel.value)
            for index,label in ipairs(panel.buttons) do
                add("    "..label,"Apply",function() return session.action(panel.id,index) end)
            end
        end
        return result
    end
    local function select_row(list, n)
        if not list[n] then return end
        menu.selected=n
        if list[n][3] then
            local _,message=list[n][3]()
            menu.notice=message or "Updated"
        end
    end
    function ui.draw()
        if valid() then menu.draw(session,menu.open and rows() or nil,hud and state().active) end
    end
    local held, buttons = {}, {}
    local function set_open(value)
        menu.open=value
        menu.notice=""
        session.menu(value)
    end
    function ui.keypressed(key, scancode, repeated)
        if not valid() or (key~="f10" and not menu.open) then return false end
        held[key]=true
        if key=="f10" or key=="escape" then
            if not repeated then set_open(not menu.open) end
        elseif key=="up" or key=="down" then
            menu.selected=(menu.selected-1+(key=="up" and -1 or 1))%#rows()+1
        elseif (key=="return" or key=="kpenter") and not repeated then
            select_row(rows(),menu.selected)
        end
        return true
    end
    function ui.keyreleased(key)
        local consumed=held[key]
        held[key]=nil
        return consumed==true
    end
    function ui.mousepressed(x,y,button)
        if not ui.is_open() then return false end
        buttons[button]=true
        if button==1 then select_row(rows(),menu.hit(x,y)) end
        return true
    end
    function ui.mousereleased(x,y,button)
        local consumed=buttons[button]
        buttons[button]=nil
        return consumed==true
    end
    function ui.wheelmoved(x,y)
        if not ui.is_open() then return false end
        if y~=0 then menu.selected=math.max(1,math.min(#rows(),menu.selected+(y>0 and -1 or 1))) end
        return true
    end
    function ui.focus(focused)
        if not focused then
            held, buttons = {}, {}
            if ui.is_open() then set_open(false) end
        end
    end
    function ui.report()
        return {runtime=session.report(), items=session.items(), panels=session.panels(),
                open=menu.open, notice=menu.notice}
    end
    return ui
end
-- Call once from cooperating source, after defining the normal callbacks.
-- Uninstall restores only callbacks which still belong to this integration.
function Embed.install(profile, packages, options)
    assert(not installed, "SBSE already installed")
    local engine = options.love or love
    local ui = Embed.new(profile, packages, options)
    local previous, wrappers = {}, {}
    local function wrap(name, fn)
        previous[name], wrappers[name] = engine[name], fn
    end
    local function forward(name,...)
        if previous[name] then return previous[name](...) end
    end
    wrap("update",function(dt)
        if not ui.is_open() then
            forward("update",dt)
            ui.update(dt)
        end
    end)
    wrap("draw",function(...)
        forward("draw",...)
        ui.draw()
    end)
    for _,name in ipairs({"keypressed","keyreleased","mousepressed","mousereleased",
                          "wheelmoved","mousemoved","textinput","textedited",
                          "gamepadpressed","gamepadaxis","joystickpressed",
                          "touchpressed","touchmoved"}) do
        wrap(name,function(...)
            if ui[name] then
                if ui[name](...) then return end
            elseif ui.is_open() then return end
            return forward(name,...)
        end)
    end
    wrap("focus",function(focused)
        ui.focus(focused)
        return forward("focus",focused)
    end)
    wrap("quit",function(...)
        local veto=forward("quit",...)
        if not veto then ui.uninstall() end
        return veto
    end)
    function ui.uninstall()
        if installed~=ui then return end
        for name,fn in pairs(wrappers) do
            if engine[name]==fn then engine[name]=previous[name] end
        end
        installed=nil
        ui.shutdown()
    end
    for name,fn in pairs(wrappers) do engine[name]=fn end
    installed=ui
    return ui
end
return Embed
