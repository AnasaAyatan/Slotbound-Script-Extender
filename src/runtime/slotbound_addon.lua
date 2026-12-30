-- Public Lua API v1 descriptor. No game file, launcher or native dependency.
local Session = require("game_session")
local Menu = require("game_menu")
local Embed = require("love_game")
local function switch(label, initial, order)
    return {label=label, min=0, max=1, default=initial, order=order, labels={[0]="Off",[1]="On"}}
end

return function(profile, packages, revision)
    local settings = {
        effects=switch("Allow item effects",0,1),
        hud=switch("Show SBSE inventory",1,2),
    }
    for i,p in ipairs(packages) do
        settings[p.setting] = switch(p.id:sub(1,54).." (next start)",1,i+2)
    end
    local descriptor = {id="sbse", version="0.3.0-preview.1", name="SBSE", api=1, settings=settings}
    function descriptor.setup(mod)
        local api = SlotboundModAPI
        local function isolated()
            return love.filesystem.getIdentity()=="slotbound_mods"
        end
        assert(isolated() and api and api.version==1, "SBSE requires a separate slotbound_mods profile and API v1")
        local menu = Menu.new(love.graphics,profile,"F7")
        local session, stopped
        local function close()
            if session then session.stop() end
            stopped = true
        end
        local function bind(event, fn)
            mod.on(event,function(...)
                if stopped then return end
                if not isolated() then close(); return end
                local ok,err=pcall(fn,...)
                if not ok then close(); error(err,0) end
            end)
        end
        local function start()
            if session then return session end
            session = Session.new(packages, {
                state=mod.state, log=mod.log, isolated=isolated,
                enabled=function(p) return mod.get(p.setting)==1 end,
                effects=function() return mod.get("effects")==1 end,
                menu=function() return false end,
                apply=function(effect)
                    local action=({heal_allies="heal",free_spins="free"})[effect]
                    if not action or type(api.invoke)~="function" then return false,"Effect unavailable" end
                    local ok, message = api.invoke("cheats",action)
                    if effect=="heal_allies" and ok and message=="Healed 0 allies" then
                        return false,"No wounded allies"
                    end
                    return ok,message
                end
            })
            mod.log("SBSE profile "..profile.." / "..revision)
            local function button(key, title, action)
                mod.action(key, title:gsub("%c"," "), function()
                    if stopped or not isolated() then return false,"SBSE session closed" end
                    return action()
                end)
            end
            button("status","Show profile and mod status",function()
                local summary={session.summary(),profile}
                for _,p in ipairs(session.report().plugins) do
                    summary[#summary+1]=p.id.." "..p.status
                end
                return true,table.concat(summary," / ")
            end)
            for index,item in ipairs(session.items()) do
                local owner, key = item.owner,item.key
                local effect = item.effect=="heal_allies" and "heal allies" or "+5 spins"
                button("use_"..index,"Use "..item.label.." ("..effect..")",function()
                    return session.use(owner,key)
                end)
            end
            for i,row in ipairs(session.panels()) do
                for j,text in ipairs(row.buttons) do
                    local owner, n = row.id,j
                    button("panel_"..i.."_"..j,row.title.." / "..text,function()
                        return session.action(owner,n)
                    end)
                end
            end
            return session
        end
        bind("ready",start)
        bind("phaseChanged",function(...) start().phase(...) end)
        bind("waveStarted",function(...) start().wave_start(...) end)
        bind("waveEnded",function(...) start().wave_end(...) end)
        bind("spinStarted",function(...) start().spin_start(...) end)
        bind("spinEnded",function(...) start().spin_end(...) end)
        bind("update",function(dt) start().frame(dt) end)
        bind("draw",function()
            if session then menu.draw(session,nil,mod.get("hud")==1 and mod.state().active) end
        end)
        bind("shutdown",close)
    end

    -- Optional entry for a cooperating source build without a v1 host.
    function descriptor.attach(options) return Embed.new(profile,packages,options) end
    function descriptor.install(options) return Embed.install(profile,packages,options) end
    return descriptor
end
