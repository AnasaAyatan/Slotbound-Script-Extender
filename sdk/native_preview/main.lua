-- Independent developer preview. This host is deliberately original and bears
-- no resemblance to Slotbound's gameplay or assets.
local Model = require("menu_model")
local Menu = require("love_menu")
local Adapter = require("cooperative_adapter")
local client, menu, overlay
local elapsed, pending_age = 0, 0
local host_time, host_actions = 0, 0
local host_fonts, receipt_path

function love.load(args)
    local major, minor = love.getVersion()
    assert(major == 11 and minor == 5, "This independent preview requires LÖVE 11.5")
    assert(args and args[1], "Launch through the SBSE native preview service")
    local mode=args[3] or "demo"
    client=Model.new(args[1],mode)
    client.refresh()
    if args[2]=="embedded" then
        assert(mode=="demo", "Embedded preview is demo-only")
        overlay=Adapter.new(client,love.graphics,{contract_version=1,
            host_kind="independent_test",engine="love-11.5",runtime_allowed=false})
        assert(overlay.start(), "Cooperative adapter could not initialize")
        receipt_path=args[1].."/adapter-receipt.txt"
        host_fonts={heading=love.graphics.newFont(32), normal=love.graphics.newFont(18),
                    counter=love.graphics.newFont(42)}
        love.window.setTitle("SBSE | Cooperative Adapter Test")
    else
        menu=Menu.new(client,love.graphics)
        if mode=="persistent" then love.window.setTitle("SBSE | Local Mods Manager") end
    end
end

function love.update(dt)
    if overlay then
        overlay.update(dt)
        -- Example host owns the pause decision; the overlay never changes host logic.
        if not overlay.is_open() then host_time=host_time+dt end
        return
    end
    elapsed = elapsed + dt
    if client.pending then
        pending_age = pending_age + dt
        if pending_age > 60 then client.disabled = true end
    else pending_age = 0 end
    if elapsed >= 0.15 then elapsed = 0; client.refresh() end
end

local function draw_host()
    local g=love.graphics
    local width,height=g.getDimensions()
    g.clear(0.045,0.071,0.10,1)
    g.setColor(0.12,0.19,0.26,1)
    g.rectangle("fill",width*0.11,height*0.16,width*0.78,height*0.68,12)
    g.setColor(0.28,0.83,0.70,1)
    g.setFont(host_fonts.heading)
    g.printf("SBSE cooperative adapter",width*0.15,height*0.22,width*0.7,"center")
    g.setColor(0.88,0.92,0.95,1)
    g.setFont(host_fonts.normal)
    g.printf("F10 — Open Mods menu  |  Space — Host input  |  Esc — Close preview",
             width*0.15,height*0.33,width*0.7,"center")
    g.setFont(host_fonts.counter)
    g.printf(string.format("%.1fs",host_time),width*0.19,height*0.46,width*0.30,"center")
    g.printf(tostring(host_actions),width*0.51,height*0.46,width*0.30,"center")
    g.setFont(host_fonts.normal)
    g.setColor(0.60,0.72,0.79,1)
    g.printf("Host active time",width*0.19,height*0.55,width*0.30,"center")
    g.printf("Host input counter",width*0.51,height*0.55,width*0.30,"center")
    g.printf("Original synthetic host. No Slotbound process or game data is loaded.",
             width*0.15,height*0.69,width*0.7,"center")
    local r=overlay.report()
    g.setColor(0.28,0.83,0.70,1)
    g.printf(string.format("Adapter: %s | Diagnostic plugin: %s | Frames: %d",
        r.phase,r.plugin_status,r.frames),width*0.15,height*0.75,width*0.7,"center")
end

function love.draw()
    if overlay then
        draw_host()
        overlay.draw()
    else menu.draw() end
end

function love.mousepressed(x,y,b)
    if overlay then
        if not overlay.mousepressed(x,y,b) and b==1 then host_actions=host_actions+1 end
    else menu.click(x,y,b) end
end

function love.mousereleased(x,y,b)
    if overlay then overlay.mousereleased(b) end
end

function love.keypressed(key,scancode,isrepeat)
    if overlay then
        if overlay.keypressed(key,isrepeat) then return end
        if key=="space" and not isrepeat then host_actions=host_actions+1 end
        if key=="escape" then love.event.quit() end
    elseif not menu.key(key) and key=="escape" then love.event.quit() end
end

function love.keyreleased(key)
    if overlay then overlay.keyreleased(key) end
end
function love.wheelmoved(x,y)
    if overlay then overlay.wheelmoved() end
end
function love.textinput(text)
    if overlay then overlay.textinput() end
end
function love.focus(focused)
    if overlay and not focused then overlay.focus_lost() end
end

function love.filedropped(file)
    if menu then menu.drop(file) end
end

function love.mousemoved(x,y,dx,dy,istouch)
    if overlay then overlay.mousemoved() end
end

function love.quit()
    if overlay then
        overlay.shutdown()
        local r=overlay.report()
        -- Fixed data-only receipt in this independent launcher's unique mailbox.
        -- The adapter module itself has no file I/O.
        local f=assert(io.open(receipt_path,"wb"))
        assert(f:write(string.format("SBSE_ADAPTER\t1\t%s\t%s\t%d\t%d\t%d\t%d\t%d\t%d\tfalse\n",
            r.phase,r.plugin_status,r.started,r.stopped,r.frames,r.opens,r.closes,r.draws)))
        assert(f:close())
    end
end
