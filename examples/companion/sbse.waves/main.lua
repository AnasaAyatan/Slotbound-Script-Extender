return { on_load = function(api)
    local wave, interval = 1, api.get_config().interval
    local function draw()
        local next_goal = math.ceil(wave / interval) * interval
        local tip = wave == next_goal and "Check upgrades" or ("Next check at " .. next_goal)
        api.panel("Manual wave tracker", "Wave " .. wave .. "  /  " .. tip,
                  {"Next wave", "Back", "Reset"})
    end
    api.subscribe("panel.action", function(action)
        if action.index == 1 then wave = wave + 1
        elseif action.index == 2 then wave = math.max(1, wave - 1)
        else wave = 1 end
        draw()
    end)
    draw()
end }
