return {
    on_load=function(api)
        local config=api.get_config()
        api.log("info", "Hello loaded")
        api.subscribe("wave.started", function(event)
            if config.show_notice then
                api.log("info", "Wave "..event.number..": "..config.notice_count.." notices")
            end
        end)
        api.subscribe("inventory.changed", function(event)
            api.log("info", event.item.." quantity "..event.quantity)
        end)
    end,
    on_unload=function(api) api.log("info", "Hello unloaded") end,
}
