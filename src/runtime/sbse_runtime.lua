-- Shared SBSE package lifecycle. Only the embedded add-on supplies an item inventory.
local Runtime = {}
Runtime.API_VERSION = "0.1.0"

local EVENTS = {
    ["session.started"] = true,
    ["session.stopping"] = true,
    ["run.started"] = true,
    ["run.ended"] = true,
    ["phase.changed"] = true,
    ["spin.started"] = true,
    ["spin.finished"] = true,
    ["wave.started"] = true,
    ["wave.finished"] = true,
    ["inventory.changed"] = true,
    ["resources.changed"] = true,
    ["allies.changed"] = true,
    ["item.used"] = true,
    ["cheat.used"] = true,
    ["host.frame"] = true,
    ["panel.action"] = true,
    ["host.menu_changed"] = true,
}

local function check(condition, message)
    if not condition then error(message, 2) end
end

-- Bounded plain-data copies prevent a plugin from mutating host or peer data.
-- Lua nil represents absence; JSON null is not yet part of this mock contract.
local function copy(value, depth, seen, budget)
    depth, seen, budget = depth or 0, seen or {}, budget or {n = 10000}
    budget.n = budget.n - 1
    check(depth <= 16 and budget.n >= 0, "data exceeds mock limits")
    local kind = type(value)
    if kind == "nil" or kind == "boolean" or kind == "string" then return value end
    if kind == "number" then
        check(value == value and value ~= math.huge and value ~= -math.huge, "nonfinite number")
        return value
    end
    check(kind == "table" and getmetatable(value) == nil, "expected plain data")
    check(not seen[value], "cyclic data")
    seen[value] = true
    local result = {}
    for key, child in pairs(value) do
        check(type(key) == "string" or (type(key) == "number" and
              key >= 1 and key <= 10000 and key == math.floor(key)), "invalid data key")
        result[key] = copy(child, depth + 1, seen, budget)
    end
    seen[value] = nil
    return result
end

local function valid_id(id)
    return type(id) == "string" and #id <= 96 and id:match("^[a-z0-9][a-z0-9_.%-]*$") ~= nil
end

local function dense_array(t)
    check(type(t) == "table" and getmetatable(t) == nil, "expected plain array")
    local count = 0
    for k in pairs(t) do
        check(type(k) == "number" and k >= 1 and k == math.floor(k) and k <= 1000,
              "invalid array index")
        count = count + 1
    end
    for i = 1, count do check(t[i] ~= nil, "sparse array") end
    return count
end

function Runtime.new(options)
    check(type(options) == "table" and (options.mode == "mock" or options.mode == "standalone"
        or (options.mode == "addon" and type(options.inventory) == "table")), "unsupported host")
    local inventory = options.mode == "addon" and options.inventory
    local mode = options.mode
    local state = copy(options.state or {})
    check(type(state) == "table", "state must be a table")
    local order, by_id, logs = {}, {}, {}
    local phase = "new"

    local function log(id, level, message)
        -- Error objects from trusted code may not be strings.
        if type(message) ~= "string" then message = "(non-string message)" end
        if #logs == 1000 then table.remove(logs, 1) end
        logs[#logs + 1] = {mod_id = id, level = level, message = message:sub(1, 2048)}
    end

    local function invoke(plugin, fn, ...)
        local ok, result = pcall(fn, ...)
        if not ok then log(plugin.id, "error", result) end
        return ok
    end

    local function unload(plugin, status)
        plugin.status = "unloading"
        plugin.subscriptions = {}
        if plugin.unload then invoke(plugin, plugin.unload, plugin.api) end
        plugin.status = status
    end

    local function dependencies_active(plugin)
        for _, id in ipairs(plugin.requires) do
            if by_id[id].status ~= "active" then return false end
        end
        return true
    end

    local function disable(plugin)
        -- Disable all transitive dependents first (reverse topological order).
        local affected = {[plugin.id] = true}
        for _, candidate in ipairs(order) do
            if candidate.status == "active" then
                for _, dep in ipairs(candidate.requires) do
                    if affected[dep] then affected[candidate.id] = true end
                end
            end
        end
        for i = #order, 1, -1 do
            local candidate = order[i]
            if affected[candidate.id] and candidate.status == "active" then
                if candidate ~= plugin then log(candidate.id, "warning", "dependency disabled") end
                unload(candidate, candidate == plugin and "failed" or "blocked")
            end
        end
    end

    local function api_for(plugin)
        local function available()
            check(plugin.status == "loading" or plugin.status == "active" or
                  plugin.status == "unloading", "plugin API no longer active")
        end
        local api = {
            version = Runtime.API_VERSION,
            mode = mode,
            get_state = function()
                available()
                return copy(state)
            end,
            get_config = function()
                available()
                return copy(plugin.config)
            end,
            panel = function(title, value, buttons)
                available()
                check(type(title) == "string" and #title <= 48, "invalid panel title")
                check(type(value) == "string" and #value <= 120, "invalid panel text")
                local labels = copy(buttons or {})
                check(dense_array(labels) <= 3, "at most three panel buttons")
                for _, label in ipairs(labels) do
                    check(type(label) == "string" and #label <= 24, "invalid button label")
                end
                plugin.panel = {title=title, value=value, buttons=labels}
            end,
            log = function(level, message)
                available()
                check(level == "info" or level == "warning" or level == "error", "invalid log level")
                check(type(message) == "string", "log message must be a string")
                log(plugin.id, level, message)
            end,
            subscribe = function(event, callback)
                check(plugin.status == "loading", "subscriptions must be registered in on_load")
                check(EVENTS[event] and type(callback) == "function", "invalid event subscription")
                local listeners = plugin.subscriptions[event] or {}
                check(#listeners < 64, "subscription limit")
                listeners[#listeners + 1] = callback
                plugin.subscriptions[event] = listeners
            end,
        }
        if inventory then
            api.get_capabilities = function() available(); return copy(state.capabilities or {}) end
            api.get_resources = function() available(); return copy(state.resources or {}) end
            api.get_allies = function() available(); return copy(state.allies) end
            api.get_run_stats = function() available(); return copy(state.run_stats or {}) end
            api.register_item = function(key, label, maximum, effect)
                check(plugin.status == "loading", "define items in on_load")
                inventory.register(plugin.id, key, label, maximum, effect)
            end
            if plugin.id=="sbse.cheats" and inventory.register_cheat then
                api.register_cheat = function(key,label,kind,amount)
                    check(plugin.status=="loading","define cheat controls in on_load")
                    inventory.register_cheat(plugin.id,key,label,kind,amount)
                end
            end
            api.item_count = function(key)
                available()
                return inventory.count(plugin.id, key)
            end
            api.give_item = function(key)
                check(plugin.status == "active", "award only during active play")
                return inventory.give(plugin.id, key)
            end
        end
        return api
    end

    local function dispatch(event, payload)
        local snapshot = copy(payload or {})
        for _, plugin in ipairs(order) do
            if plugin.status == "active" then
                for _, callback in ipairs(plugin.subscriptions[event] or {}) do
                    if not invoke(plugin, callback, copy(snapshot)) then
                        disable(plugin)
                        break
                    end
                end
            end
        end
    end

    local host = {}
    function host.register(spec)
        check(phase == "new", "registration closed")
        check(type(spec) == "table" and valid_id(spec.id) and not by_id[spec.id], "invalid or duplicate plugin ID")
        check(type(spec.module) == "table" and type(spec.module.on_load) == "function" and
              (spec.module.on_unload == nil or type(spec.module.on_unload) == "function"), "invalid trusted module")
        check(#order < 1000, "plugin limit")
        local requires = spec.requires or {}
        dense_array(requires)
        local deps = {}
        for _, id in ipairs(requires) do
            check(valid_id(id) and by_id[id] and not deps[id], "dependency must be registered first")
            deps[id] = true
        end
        local config = copy(spec.config or {})
        check(type(config) == "table", "config must be a table")
        local plugin = {
            id = spec.id, requires = copy(requires), config = config,
            load = spec.module.on_load, unload = spec.module.on_unload,
            status = "registered", subscriptions = {},
        }
        plugin.api = api_for(plugin)
        order[#order + 1] = plugin
        by_id[plugin.id] = plugin
    end

    function host.start()
        check(phase == "new", "host already started or stopped")
        phase = "starting"
        for _, plugin in ipairs(order) do
            if not dependencies_active(plugin) then
                plugin.status = "blocked"
                log(plugin.id, "warning", "dependency failed to start")
            else
                plugin.status = "loading"
                if invoke(plugin, plugin.load, plugin.api) then
                    plugin.status = "active"
                else
                    unload(plugin, "failed")
                end
            end
        end
        phase = "dispatching"
        dispatch("session.started", {})
        phase = "running"
    end

    function host.emit(event, payload)
        check(phase == "running", "host not ready to emit")
        check(EVENTS[event] and event ~= "panel.action" and event ~= "session.started" and event ~= "session.stopping",
              "unknown or reserved event")
        local data = copy(payload or {})
        phase = "dispatching"
        dispatch(event, data)
        phase = "running"
    end

    function host.active(id)
        return phase == "running" and by_id[id] ~= nil and by_id[id].status == "active"
    end

    function host.panels()
        local rows = {}
        for _, plugin in ipairs(order) do
            if plugin.status == "active" and plugin.panel then
                local row = copy(plugin.panel)
                row.id = plugin.id
                rows[#rows+1] = row
            end
        end
        return rows
    end

    function host.action(id, index)
        check(phase == "running", "host not running")
        local plugin = by_id[id]
        check(plugin and plugin.status == "active" and plugin.panel
              and type(index) == "number" and plugin.panel.buttons[index], "unknown action")
        phase = "dispatching"
        for _, callback in ipairs(plugin.subscriptions["panel.action"] or {}) do
            if not invoke(plugin, callback, {index=index}) then
                disable(plugin)
                break
            end
        end
        phase = "running"
    end

    function host.set_state(value)
        check(phase == "running", "host not ready to update state")
        local snapshot = copy(value)
        check(type(snapshot) == "table", "state must be a table")
        state = snapshot
    end

    function host.stop()
        check(phase == "running", "host not ready to stop")
        phase = "stopping"
        dispatch("session.stopping", {})
        for i = #order, 1, -1 do
            if order[i].status == "active" then unload(order[i], "stopped") end
        end
        phase = "stopped"
    end

    function host.report()
        local result = {mode = mode, api_version = Runtime.API_VERSION,
                        runtime_allowed = false, phase = phase, plugins = {}, logs = copy(logs)}
        for _, plugin in ipairs(order) do
            result.plugins[#result.plugins + 1] = {id = plugin.id, status = plugin.status}
        end
        return result
    end

    return host
end

return Runtime
