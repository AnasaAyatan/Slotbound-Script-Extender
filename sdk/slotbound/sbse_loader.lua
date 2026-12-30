-- Include this module with the host's own source. An ordinary Steam launch
-- cannot run this file without a call from the game's Lua startup code.
-- Only use trusted profiles. Host approval covers the exact bytes executed.
local Loader = {}
local active, starting
local path, limit = "sbse.lua", 8 * 1024 * 1024

local function check_session(opts)
    assert(type(opts) == "table" and opts.appid == "4459590" and opts.build_id == "27477013",
        "unsupported host build")
    assert(love.filesystem.getIdentity() == "sbse_dev" and
        type(opts.isolated) == "function" and opts.isolated() == true, "not an isolated mod session")
end

local function activate(opts)
    check_session(opts)
    local fs = love.filesystem
    local version, minor = love.getVersion()
    assert(version == 11 and minor == 5, "requires LOVE 11.5")
    assert(type(opts.approve) == "function", "missing profile approval")
    assert(type(love.update) == "function" and type(love.draw) == "function",
        "call after the game defines update and draw")
    local info = fs.getInfo(path, "file")
    assert(info and info.size > 0 and info.size <= limit, "missing or oversized sbse.lua")
    local source = fs.read(path, limit + 1)
    assert(type(source) == "string" and #source == info.size and
        source:sub(1,8) == "-- SBSE " and not source:find("\000",1,true), "invalid profile text")
    local digest = love.data.encode("string","hex",love.data.hash("sha256",source))
    assert(opts.approve(digest) == true, "unapproved profile")
    check_session(opts)
    local chunk = assert(loadstring(source,"@sbse.lua"))
    local addon = chunk()
    assert(type(addon)=="table" and addon.id=="sbse" and addon.api==1
        and type(addon.install)=="function", "unsupported SBSE module")
    check_session(opts)
    local ui = addon.install({
        world=opts.world, state=opts.state, apply=opts.apply, run_id=opts.run_id,
        isolated=function()
            local ok = pcall(check_session, opts)
            return ok
        end,
        log=opts.log,
    })
    local function accept()
        local report = ui.report().runtime
        assert(report.mode=="addon" and report.phase=="running" and #report.plugins>0,
            "empty or inactive profile")
        for _,p in ipairs(report.plugins) do
            assert(p.status=="active", "startup failed for "..p.id)
        end
    end
    local ok, err = pcall(accept)
    if not ok then ui.uninstall(); error(err,0) end
    -- Release ownership even when the game's normal quit callback is used.
    local previous = ui.uninstall
    function ui.uninstall()
        if active==ui then active=nil end
        previous()
    end
    ui.profile_sha256=digest
    active=ui
    return ui
end

function Loader.start(opts)
    if active or starting then return nil,"SBSE already started" end
    starting=true
    local ok,result = pcall(activate,opts)
    starting=false
    if ok then return result end
    return nil, tostring(result)
end

function Loader.stop()
    if active then active.uninstall() end
end
return Loader
