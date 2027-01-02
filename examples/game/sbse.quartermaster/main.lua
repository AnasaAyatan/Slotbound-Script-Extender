return {
    on_load=function(api)
        local caps=api.get_capabilities and api.get_capabilities()
        if not caps or not caps.effects or not caps.effects.grant_coins then
            api.panel("Quartermaster","Requires the retail item descriptor API.")
            return
        end
        local config=api.get_config()
        api.register_item("pouch","Supply pouch",2,{kind="grant_coins",amount=config.coin_reward})
        api.register_item("token","Spin token",1,{kind="free_spins",amount=config.spin_reward})
        local spins=0
        local function draw()
            local resources=api.get_resources()
            local allies=api.get_allies()
            api.panel("Quartermaster",("Coins %s / Pouches %d / Tokens %d / Allies %s / %s"):format(
                tostring(resources.coins or "?"),api.item_count("pouch"),api.item_count("token"),
                allies and tostring(allies.living) or "?",api.get_capabilities().effects_enabled and "Effects on" or "Observe"))
        end
        api.subscribe("run.started",function() spins=0;draw() end)
        api.subscribe("run.ended",function() spins=0;draw() end)
        api.subscribe("resources.changed",draw)
        api.subscribe("allies.changed",draw)
        api.subscribe("spin.finished",function()
            spins=spins+1
            if spins%3==0 then api.give_item("pouch") end
            if spins%5==0 then api.give_item("token") end
            draw()
        end)
        api.subscribe("inventory.changed",draw)
        api.subscribe("host.menu_changed",draw)
        draw()
    end
}
