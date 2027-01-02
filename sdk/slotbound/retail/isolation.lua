-- Loaded early in love.init, before conf.lua or main.lua. Restricts the
-- public LÖVE filesystem identity to a fresh, explicitly selected location.
-- It does not disable Steam APIs, direct OS file access, cloud or achievements.
local Guard={}
local function normalized(p)
    if type(p)~="string" then return nil end
    return p:gsub("\\","/"):gsub("/+$",""):lower()
end
function Guard.install(engine,identity,expected)
    assert(type(identity)=="string" and identity:match("^sbse_retail_[a-f0-9]+$") and #identity==44,
        "invalid disposable identity")
    assert(type(expected)=="string" and normalized(expected):match("/"..identity.."$"),
        "invalid disposable directory")
    local fs=assert(engine.filesystem,"missing filesystem")
    local original=assert(fs.setIdentity,"missing identity setter")
    local getIdentity=assert(fs.getIdentity,"missing identity getter")
    local getSaveDirectory=assert(fs.getSaveDirectory,"missing save directory getter")
    original(identity,false)
    assert(getIdentity()==identity and normalized(getSaveDirectory())==normalized(expected),
        "Could not select disposable save directory")
    local redirected
    redirected=function(_,append)
        local result=original(identity,append==true)
        assert(getIdentity()==identity and normalized(getSaveDirectory())==normalized(expected),
            "Disposable identity changed")
        return result
    end
    fs.setIdentity=redirected
    return {valid=function()
        return fs.setIdentity==redirected and getIdentity()==identity
            and normalized(getSaveDirectory())==normalized(expected)
    end}
end
return Guard
