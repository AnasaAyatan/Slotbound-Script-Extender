-- Optional cheat controls. This package declares commands, never writes game
-- state itself or requests an automatic activation. The native menu owns use.
return {
    on_load=function(api)
        local caps=api.get_capabilities and api.get_capabilities()
        if not (caps and caps.cheats and caps.cheats.grant_coins and api.register_cheat) then
            api.panel("SBSE Cheats","Requires retail cheat-control host")
            return
        end
        local config=api.get_config()
        api.register_cheat("coins","Add coins +","grant_coins",config.coins)
        api.register_cheat("spins","Add spin credits +","free_spins",config.spins)
        api.register_cheat("essence","Add essence +","grant_essence",config.essence)
        api.register_cheat("rerolls","Add free rerolls +","grant_rerolls",config.rerolls)
        api.register_cheat("heal","Heal living allies","heal_allies")
        api.register_cheat("coin_floor","Maintain coins >=","floor_coins",config.coin_floor)
        api.register_cheat("credit_floor","Maintain credits >=","floor_credits",config.credit_floor)
        api.panel("SBSE Cheats",caps.effect_session and "F10 / Tab: offline controls" or "F10 / Tab: effects blocked")
    end
}
