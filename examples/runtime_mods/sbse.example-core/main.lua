return {
    on_load=function(api)
        api.log("info", "Core loaded")
        api.subscribe("session.started", function()
            api.log("info", "Core received session.started")
        end)
    end,
    on_unload=function(api) api.log("info", "Core unloaded") end,
}
