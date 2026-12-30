return {
    on_load = function(api)
        if not api.register_item then
            api.panel("Field provisions", "Export to a game host to earn and use items.")
            return
        end
        api.register_item("kit", "Field kit", 2, "heal_allies")
        api.register_item("voucher", "Reel voucher", 1, "free_spins")
        local interval, spins = api.get_config().interval, 0
        local function draw()
            api.panel("Field provisions", ("Spins %d/%d   Kits %d   Vouchers %d"):format(
                spins, interval, api.item_count("kit"), api.item_count("voucher")))
        end
        api.subscribe("run.started", function() spins = 0; draw() end)
        api.subscribe("run.ended", function() spins = 0; draw() end)
        api.subscribe("wave.started", function()
            api.give_item("kit")
        end)
        api.subscribe("spin.finished", function()
            spins = (spins + 1) % interval
            if spins == 0 then api.give_item("voucher") end
            draw()
        end)
        api.subscribe("inventory.changed", draw)
        draw()
    end,
}
