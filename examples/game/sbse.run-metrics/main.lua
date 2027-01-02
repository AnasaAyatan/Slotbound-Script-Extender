return {
    on_load=function(api)
        if not api.register_item then
            api.panel("Run metrics","Launch a game profile to observe gameplay.")
            return
        end
        local spins,waves,seconds=0,0,0
        local running=false
        local lastSecond=-1
        local config=api.get_config()
        local function draw()
            local state=api.get_state()
            local suffix=config.show_phase and " / "..tostring(state.phase or "unknown"):sub(1,18) or ""
            api.panel("Run metrics",("Spins %d / Waves %d / %02d:%02d%s"):format(
                spins,waves,math.floor(seconds/60),math.floor(seconds)%60,suffix),{"Reset"})
        end
        local function reset()
            spins,waves,seconds,lastSecond=0,0,0,-1
            draw()
        end
        api.subscribe("run.started",function() running=true;reset() end)
        api.subscribe("run.ended",function() running=false;draw() end)
        api.subscribe("spin.finished",function() spins=spins+1;draw() end)
        api.subscribe("wave.started",function() waves=waves+1;draw() end)
        api.subscribe("phase.changed",draw)
        api.subscribe("host.frame",function(event)
            if running and event.playing then
                seconds=seconds+math.max(0,math.min(event.dt,1))
                local second=math.floor(seconds)
                if second~=lastSecond then lastSecond=second;draw() end
            end
        end)
        api.subscribe("panel.action",function(event) if event.index==1 then reset() end end)
        draw()
    end
}
