local Runtime = dofile("src/runtime/sbse_runtime.lua")
return function(plan)
    assert(plan.status == "plan_valid" and plan.runtime_allowed == false)
    local modules = {
        ["example.core"] = "sdk/mock_examples/core.lua",
        ["example.hello"] = "sdk/mock_examples/hello.lua",
    }
    local host = Runtime.new({mode = "mock", state = {wave = 0}})
    for _, spec in ipairs(plan.plugins) do
        assert(modules[spec.id], "unrecognized trusted example")
        host.register({id = spec.id, module = dofile(modules[spec.id]),
                       requires = spec.requires, config = spec.config})
    end
    host.start()
    host.set_state({wave = 1})
    host.emit("wave.started", {number = 1})
    host.emit("inventory.changed", {item = "mock_token", quantity = 2})
    host.stop()
    local report = host.report()
    for _, entry in ipairs(report.logs) do
        print(entry.level .. " [" .. entry.mod_id .. "] " .. entry.message)
        assert(entry.level ~= "error")
    end
    assert(#report.plugins == 2)
    assert(report.plugins[1].status == "stopped" and report.plugins[2].status == "stopped")
    assert(report.runtime_allowed == false)
    print("Mock session complete; game runtime remains disabled.")
end
