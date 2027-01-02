-- Run before loading any SBSE packages or installing callbacks.
local function checked_boot(expected, engine)
    local function norm(p)
        return type(p)=="string" and p:gsub("\\","/"):lower() or ""
    end
    assert(engine and engine.filesystem and engine.filesystem.getExecutablePath,
           "Executable path check unavailable")
    assert(norm(engine.filesystem.getExecutablePath())==norm(expected.exe),
           "Wrong executable location")
    assert(engine.data and type(engine.data.hash)=="function","SHA-256 unavailable")
    local function read(path, max)
        local file=assert(io.open(path,"rb"),"Missing reviewed file")
        local data=file:read(max+1)
        file:close()
        assert(type(data)=="string" and #data<=max,"Reviewed file size changed")
        return data
    end
    local manifest=read(expected.manifest,2*1024*1024)
    assert(manifest:match('"appid"%s*"4459590"') and
           manifest:match('"buildid"%s*"'..expected.build..'"'),"Steam build changed")
    for _,file in ipairs(expected.files) do
        local bytes=read(file.path,file.size)
        assert(#bytes==file.size,"Reviewed file size changed")
        local hash=engine.data.hash("sha256",bytes)
        assert(type(hash)=="string" and #hash==32,"SHA-256 unavailable")
        hash=hash:gsub(".",function(b) return string.format("%02x",string.byte(b)) end)
        assert(hash==file.sha256,"Reviewed fingerprint changed: "..file.name)
    end
end
return checked_boot
