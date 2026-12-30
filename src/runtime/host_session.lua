-- Original combined manager and package execution interface for a cooperating
-- independent host. This is not a Slotbound loader or a game-mode authorization.
local PackageHost = require("package_host")
local Overlay = require("host_overlay")
local Session = {CONTRACT_VERSION=1}

local function valid_view(client)
    return type(client.view)=="table" and client.view.mode=="persistent"
        and client.view.runtime_allowed==false and not client.disabled
end

local function order_matches(view, ids, profile)
    if view.profile~=profile or view.plan_status~="plan_valid" then return false end
    local n=0
    local seen={}
    for _, row in ipairs(view.mods or {}) do
        if row.order~="" then
            local i=tonumber(row.order)
            if not i or i~=math.floor(i) or ids[i]~=row.id or not row.installed
                or seen[i] then return false end
            seen[i]=true
            n=n+1
        end
    end
    return n==#ids
end

function Session.new(client, graphics, options)
    assert(type(options)=="table" and options.contract_version==1
        and options.host_kind=="independent" and options.runtime_allowed==false,
        "unsupported combined host contract")
    assert(type(client)=="table" and type(client.refresh)=="function"
        and type(client.send)=="function" and valid_view(client),
        "persistent manager view required")
    local approval, profile=options.approval_sha256,options.profile
    assert(type(approval)=="string" and #approval==64 and approval:match("^[0-9a-f]+$")
        and type(profile)=="string" and profile~="" and type(options.current_approval)=="function",
        "explicit reviewed snapshot and current-plan callback required")
    local check_approval=options.current_approval
    local packages=options.packages
    assert(type(packages)=="table" and #packages>0,"approved packages required")
    local ids={}
    for i, p in ipairs(packages) do ids[i]=p.id end
    assert(order_matches(client.view,ids,profile),"manager and approved order do not match")
    local runtime=PackageHost.new({contract_version=1,mode="standalone",
        runtime_allowed=false,packages=packages,state=options.state or {}})
    local self={}
    local phase,reason="new",nil
    local visible=false
    local overlay

    local function stop_runtime()
        if runtime.report().phase=="running" then runtime.stop() end
        return runtime.report().phase=="stopped" or runtime.report().phase=="new"
    end
    local function fault(message)
        phase="faulted"; reason=message
        if overlay then overlay.focus_lost() end
        pcall(stop_runtime)
        return false
    end
    local function revoke(message)
        if phase~="active" then return phase=="review_required" end
        local ok, stopped=pcall(stop_runtime)
        if not ok or not stopped then return fault("package shutdown failed") end
        phase="review_required"; reason=message
        return true
    end
    local function check_current()
        if not valid_view(client) then return fault("manager session invalid") end
        if phase~="active" then return phase=="review_required" end
        if client.pending or client.error or not order_matches(client.view,ids,profile) then
            return revoke("manager plan or connection changed")
        end
        local ok, value=pcall(check_approval)
        if not ok or value~=approval then return revoke("approved package snapshot changed") end
        return true
    end
    -- Forward the existing data-only manager transport. Stop approved scripts
    -- BEFORE any action which could alter the package/profile state is sent.
    -- The manager remains functional after revocation; a new review and a new
    -- session are required to run scripts again, never automatic hot-reloading.
    local proxy=setmetatable({}, {__index=client,__newindex=client})
    rawset(proxy,"send",function(command,args)
        if phase=="active" and command~="refresh" and not revoke("manager action requires new review") then
            return false, "Package shutdown failed"
        end
        if phase~="active" and phase~="review_required" then return false,"Session closed" end
        return client.send(command,args)
    end)
    overlay=Overlay.new(proxy,graphics,{mode="cooperative_preview"})

    function self.start()
        if phase~="new" then return false end
        if not valid_view(client) or client.pending or client.error
            or not order_matches(client.view,ids,profile) then return fault("manager plan changed before startup") end
        local ok, current=pcall(check_approval)
        if not ok or current~=approval then return fault("approval changed before startup") end
        ok=pcall(runtime.start)
        if not ok then return fault("package startup failed") end
        phase="active"
        return check_current() and phase=="active"
    end
    local function work(fn,...)
        if phase~="active" and phase~="review_required" then return false end
        if not check_current() then return false end
        local ok,result=pcall(fn,...)
        if not ok or overlay.fault then return fault("host callback failed") end
        if not check_current() then return false end
        local now=overlay.is_open()
        if phase=="active" and now~=visible then
            if not pcall(runtime.emit,"host.menu_changed",{open=now}) then
                return fault("menu event failed")
            end
        end
        visible=now
        return result
    end
    function self.update(dt)
        return work(function()
            assert(type(dt)=="number" and dt>=0 and dt<math.huge and dt==dt,"invalid frame duration")
            overlay.update(dt)
            if not overlay.fault and check_current() and phase=="active" then
                runtime.emit("host.frame",{dt=dt})
            end
            return true
        end)
    end
    function self.draw() return work(overlay.draw) end
    function self.is_open() return overlay.is_open() end
    function self.keypressed(key,isrepeat) return work(overlay.keypressed,key,isrepeat) end
    function self.keyreleased(key) return work(overlay.keyreleased,key) end
    function self.mousepressed(x,y,button) return work(overlay.mousepressed,x,y,button) end
    function self.mousereleased(button) return work(overlay.mousereleased,button) end
    function self.mousemoved() return work(overlay.mousemoved) end
    function self.wheelmoved() return work(overlay.wheelmoved) end
    function self.textinput() return work(overlay.textinput) end
    function self.focus_lost() return work(function() overlay.focus_lost(); return true end) end
    -- Only explicit host-provided events and state; never infer game callbacks.
    function self.emit(event,payload)
        return work(function()
            if phase~="active" then return false end
            assert(event~="host.frame" and event~="host.menu_changed","reserved host event")
            runtime.emit(event,payload)
            return true
        end)
    end
    function self.set_state(state)
        return work(function()
            if phase~="active" then return false end
            runtime.set_state(state)
            return true
        end)
    end
    function self.shutdown()
        if phase=="stopped" then return true end
        if phase=="faulted" or phase=="new" then return false end
        overlay.focus_lost()
        local ok, stopped=pcall(stop_runtime)
        if not ok or not stopped then return fault("package shutdown failed") end
        phase="stopped"
        return true
    end
    function self.report()
        return {contract_version=1,phase=phase,reason=reason,approval_sha256=approval,
            runtime_allowed=false,game_loaded=false,package_runtime=runtime.report()}
    end
    return self
end

return Session
