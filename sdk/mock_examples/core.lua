-- Trusted SDK example, independent of Slotbound and its installed packages.
return {
    on_load = function(api)
        api.log("info", "Core loaded (mock)")
        api.subscribe("wave.started", function(event)
            api.log("info", "Mock wave " .. tostring(event.number))
        end)
    end,
    on_unload = function(api)
        api.log("info", "Core unloaded")
    end,
}
