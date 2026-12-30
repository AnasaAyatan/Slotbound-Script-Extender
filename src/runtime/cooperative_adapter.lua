-- Explicit host callback adapter. Original independent test host only.
-- Never discovers a game process, hooks callbacks, executes package code, or
-- authorizes game runtime. The host owns all callback registration.
local Runtime = require("sbse_runtime")
local Overlay = require("host_overlay")
local Adapter = {CONTRACT_VERSION = 1}
local LIMIT = 1000000000

function Adapter.new(client, graphics, options)
    assert(type(options) == "table" and options.contract_version == 1
        and options.host_kind == "independent_test"
        and options.engine == "love-11.5"
        and options.runtime_allowed == false, "unsupported cooperative host contract")
    local function permitted()
        return type(client) == "table" and type(client.view) == "table"
            and client.view.mode == "demo" and client.view.runtime_allowed == false
            and not client.disabled
    end
    assert(permitted(), "a valid inert demo service is required")
    local overlay = Overlay.new(client, graphics, {mode = "cooperative_preview"})
    local runtime = Runtime.new({mode = "mock"})
    local counts = {started=0, stopped=0, frames=0, opens=0, closes=0, draws=0}
    local function increment(key)
        counts[key] = math.min(LIMIT, counts[key]+1)
    end
    -- One built-in trusted diagnostic plugin. No package entrypoint is loaded.
    runtime.register({id="sbse.host-diagnostic", module={
        on_load=function(api)
            api.subscribe("session.started", function() increment("started") end)
            api.subscribe("host.frame", function() increment("frames") end)
            api.subscribe("host.menu_changed", function(payload)
                increment(payload.open and "opens" or "closes")
            end)
            api.subscribe("session.stopping", function() increment("stopped") end)
        end,
    }})

    local self = {}
    local phase, visible = "new", false

    local function stop_runtime()
        if runtime.report().phase == "running" then runtime.stop() end
    end

    local function fail()
        phase = "faulted"
        overlay.focus_lost()
        -- Never leave an active plugin behind on a fault. Errors are fail-closed.
        pcall(stop_runtime)
    end

    local function work(fn, ...)
        if phase ~= "running" then return false end
        if not permitted() then fail(); return false end
        local ok, result = pcall(fn, ...)
        if not ok or overlay.fault or not permitted() then fail(); return false end
        local now = overlay.is_open()
        if now ~= visible then
            local emitted = pcall(runtime.emit, "host.menu_changed", {open=now})
            if not emitted then fail(); return false end
            visible = now
        end
        return result
    end

    function self.start()
        if phase ~= "new" then return false end
        if not permitted() then fail(); return false end
        local ok = pcall(runtime.start)
        if not ok or runtime.report().plugins[1].status ~= "active" then fail(); return false end
        phase = "running"
        return true
    end

    function self.is_open() return phase == "running" and overlay.is_open() end
    function self.update(dt)
        return work(function()
            assert(type(dt) == "number" and dt >= 0 and dt < math.huge and dt == dt,
                "invalid frame duration")
            overlay.update(dt)
            if not overlay.fault and permitted() then runtime.emit("host.frame", {dt=dt}) end
            return true
        end)
    end
    function self.draw()
        return work(function()
            local drawn = overlay.draw()
            if drawn then increment("draws") end
            return drawn
        end)
    end
    function self.keypressed(key, isrepeat) return work(overlay.keypressed, key, isrepeat) end
    function self.keyreleased(key) return work(overlay.keyreleased, key) end
    function self.mousepressed(x,y,button) return work(overlay.mousepressed,x,y,button) end
    function self.mousereleased(button) return work(overlay.mousereleased,button) end
    function self.wheelmoved() return work(overlay.wheelmoved) end
    function self.mousemoved() return work(overlay.mousemoved) end
    function self.textinput() return work(overlay.textinput) end
    function self.focus_lost() return work(function() overlay.focus_lost(); return true end) end

    function self.shutdown()
        if phase == "stopped" then return true end
        if phase ~= "running" then return false end
        if not self.focus_lost() then return false end
        local ok = pcall(stop_runtime)
        if not ok or runtime.report().plugins[1].status ~= "stopped" then fail(); return false end
        phase = "stopped"
        return true
    end

    function self.report()
        return {contract_version=1, phase=phase, runtime_allowed=false,
            plugin_status=runtime.report().plugins[1].status,
            started=counts.started, stopped=counts.stopped, frames=counts.frames,
            opens=counts.opens, closes=counts.closes, draws=counts.draws}
    end
    return self
end
return Adapter
