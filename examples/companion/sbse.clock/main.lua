return { on_load = function(api)
    local seconds, paused = 0, false
    local function draw()
        local s = math.floor(seconds)
        api.panel("Session clock", string.format("%02d:%02d:%02d", math.floor(s/3600),
                  math.floor(s/60)%60, s%60), {paused and "Resume" or "Pause", "Restart"})
    end
    api.subscribe("host.frame", function(frame)
        if not paused and frame.playing then seconds = seconds + frame.dt end
        draw()
    end)
    api.subscribe("panel.action", function(action)
        if action.index == 1 then paused = not paused else seconds = 0 end
        draw()
    end)
    draw()
end }
