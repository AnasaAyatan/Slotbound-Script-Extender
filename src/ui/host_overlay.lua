-- Original cooperative LÖVE host contract. The host must explicitly call it;
-- this module never discovers or replaces any global callbacks or game code.
-- Only the preview manager service is accepted; a game adapter is not supplied.
local Menu = require("love_menu")
local Overlay = {}
Overlay.CONTRACT_VERSION = "0.1.0"

function Overlay.new(client, graphics, options)
    assert(type(options)=="table" and options.mode=="cooperative_preview",
        "only the cooperative preview host is implemented")
    assert(type(client)=="table" and type(client.refresh)=="function" and type(client.send)=="function",
        "explicit preview service required")
    assert(type(graphics)=="table" and type(graphics.getCanvas)=="function",
        "explicit LÖVE graphics interface required")
    local menu = Menu.new(client,graphics)
    local self = {fault=nil}
    local visible, elapsed, pending_age = false, 0, 0
    local held_keys, held_buttons = {}, {}
    local toggle_key = options.toggle_key or "f10"

    local function hide()
        visible=false
        menu.confirm=nil
        menu.hits={}
    end
    local function fail(err)
        self.fault=tostring(err):sub(1,512)
        hide()
    end
    local function safe(fn,...)
        local ok,result=pcall(fn,...)
        if not ok then fail(result) end
        return ok,result
    end
    local function ready_view()
        -- A preview snapshot must explicitly deny game execution. A missing
        -- snapshot is permitted while connecting but cannot send actions.
        if client.view and client.view.runtime_allowed ~= false then
            fail("Unsupported or runtime-authorizing preview state")
            return false
        end
        return true
    end

    function self.is_open() return visible end
    function self.set_open(value)
        assert(type(value)=="boolean", "visibility must be boolean")
        if not value then hide(); return true end
        if self.fault or not ready_view() then return false end
        visible=true
        menu.confirm=nil
        menu.hits={}
        safe(client.refresh)
        if not ready_view() then return false end
        return visible
    end

    function self.update(dt)
        if self.fault then return end
        if not visible and not client.pending then return end
        if type(dt)~="number" or dt<0 or dt~=dt or dt==math.huge then
            fail("Invalid host frame duration"); return
        end
        if not ready_view() then return end
        elapsed=elapsed+dt
        if client.pending then
            pending_age=pending_age+dt
            if pending_age>10 then client.disabled=true end
        else pending_age=0 end
        if elapsed>=0.15 then
            elapsed=0
            safe(client.refresh)
            ready_view()
        end
    end

    function self.draw()
        if not visible or self.fault or not ready_view() then return false end
        local ok,canvas=safe(graphics.getCanvas)
        if not ok then return false end
        if canvas~=nil then
            -- Host calls this after presenting its own offscreen canvases.
            -- Do not switch or clear a host-owned target.
            fail("Overlay must be drawn to the screen after the host canvas")
            return false
        end
        local drawn=safe(menu.draw,{overlay=true})
        return drawn
    end

    function self.keypressed(key,isrepeat)
        if key==toggle_key then
            held_keys[key]=true
            if not isrepeat then self.set_open(not visible) end
            return true
        end
        if not visible then
            return held_keys[key]==true
        end
        held_keys[key]=true
        if key=="escape" then
            if menu.confirm then safe(menu.key,key) else hide() end
        else
            safe(menu.key,key)
        end
        return true
    end

    function self.keyreleased(key)
        local consumed=visible or key==toggle_key or held_keys[key]==true
        held_keys[key]=nil
        return consumed
    end

    function self.mousepressed(x,y,button)
        if not visible then return held_buttons[button]==true end
        held_buttons[button]=true
        safe(menu.click,x,y,button)
        return true
    end
    function self.mousereleased(button)
        local consumed=visible or held_buttons[button]==true
        held_buttons[button]=nil
        return consumed
    end
    function self.wheelmoved() return visible end
    function self.textinput() return visible end
    function self.mousemoved() return visible end
    -- Host calls on focus loss to clear held input and dismiss confirmations.
    -- No polling or global keyboard/mouse changes are performed by SBSE.
    function self.focus_lost()
        held_keys,held_buttons={},{}
        hide()
    end
    return self
end
return Overlay
