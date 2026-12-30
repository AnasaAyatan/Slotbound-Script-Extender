-- Original host-neutral package activation component. Independent test mode only.
-- The caller supplies reviewed text in resolved dependency order. This module
-- never reads files, attaches to a process or discovers game callbacks.
local Runtime = require("sbse_runtime")
local Host = {CONTRACT_VERSION = 1}
local MAX_SOURCE = 256 * 1024
local function check(ok, message) if not ok then error(message, 2) end end

local function library(source, names)
    local result = {}
    for _, name in ipairs(names) do result[name] = source[name] end
    return result
end

local function environment()
    -- Narrow ordinary Lua environment. This is defense in depth for trusted
    -- scripts, not an in-process security sandbox or an untrusted-code promise.
    return {
        assert=assert, error=error, ipairs=ipairs, next=next, pairs=pairs,
        select=select, tonumber=tonumber, tostring=tostring, type=type,
        unpack=unpack,
        math=library(math, {"abs","ceil","floor","max","min","sqrt","huge","pi",
                            "sin","cos","tan","fmod","pow","log","exp"}),
        string=library(string, {"byte","char","find","format","gmatch","gsub",
                                "len","lower","match","rep","reverse","sub","upper"}),
        table=library(table, {"concat","insert","remove","sort"}),
    }
end

local function compile(source, id)
    check(type(source)=="string" and #source>0 and #source<=MAX_SOURCE
        and not source:find("\000",1,true) and source:byte(1)~=27,
        "entrypoint must be bounded Lua text")
    local chunk, err = loadstring(source, "@"..id)
    check(chunk, err or "entrypoint could not compile")
    setfenv(chunk, environment())
    -- Execute top-level code only when the existing runtime starts this plugin,
    -- after its dependencies have successfully loaded.
    local active
    return {
        on_load=function(api)
            local module = chunk()
            check(type(module)=="table" and getmetatable(module)==nil
                and type(module.on_load)=="function"
                and (module.on_unload==nil or type(module.on_unload)=="function"),
                "entrypoint must return on_load and optional on_unload")
            active=module
            module.on_load(api)
        end,
        on_unload=function(api)
            if active and active.on_unload then active.on_unload(api) end
            active=nil
        end,
    }
end

function Host.new(options)
    check(type(options)=="table" and options.contract_version==1
        and options.mode=="standalone" and options.runtime_allowed==false,
        "unsupported package host contract")
    check(type(options.packages)=="table" and #options.packages<=128,
        "invalid package list")
    local runtime=Runtime.new({mode="standalone", state=options.state or {}})
    local count=0
    for key in pairs(options.packages) do
        check(type(key)=="number" and key>=1 and key<=#options.packages
            and key==math.floor(key), "package list must be dense")
        count=count+1
    end
    check(count==#options.packages, "package list must be dense")
    for _, p in ipairs(options.packages) do
        check(type(p)=="table" and type(p.id)=="string", "invalid package")
        local ok, module=pcall(compile,p.source,p.id)
        -- Syntax failures are represented as regular failed plugins so that
        -- dependent entrypoints are never executed and unrelated mods can run.
        if not ok then
            local failure=module
            module={on_load=function() error(failure,0) end}
        end
        runtime.register({id=p.id, requires=p.requires, config=p.config, module=module})
    end
    return runtime
end

return Host
