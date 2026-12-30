-- Demonstrates a configuration value, state snapshot, and invented mock event.
return {
    on_load = function(api)
        local config = api.get_config()
        local greeting = config.greeting or "Hello"
        api.subscribe("inventory.changed", function(event)
            if config.show_notice == false then return end
            local state = api.get_state()
            local style = config.notice_style or "Classic"
            local message = greeting .. ": " .. event.item .. " x" .. tostring(event.quantity)
                    .. " in mock wave " .. tostring(state.wave)
            if style == "Compact" then message = greeting .. ": " .. event.item end
            if style == "Detailed" then message = "[Example notice] " .. message end
            for _=1,(config.notice_count or 1) do api.log("info",message) end
        end)
    end,
    on_unload = function(api)
        api.log("info", "Hello unloaded")
    end,
}
