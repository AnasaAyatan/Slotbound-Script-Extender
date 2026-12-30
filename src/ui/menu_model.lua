-- Portable SBSE native menu state and local manager transport. No game hooks.
local M = {}
local MAX_STATE, MAX_ACTION = 1024 * 1024, 4096
local commands = {request=1, unrequest=1, profile=1, copy_profile=0,
    install_sample=1, update_sample=1, uninstall=1, restore=1,
    toggle_greeting=1, backup=0, verify=1, export=1, refresh=0, scan=0, inspect_zip=0, apply_zip=1, cancel_zip=0, set_setting=3, reset_setting=2, reset_settings=1, new_profile=0, delete_profile=1}
local persistent = {request=true, unrequest=true, profile=true, copy_profile=true,
    uninstall=true, restore=true, verify=true, refresh=true, scan=true, inspect_zip=true, apply_zip=true, cancel_zip=true, set_setting=true, reset_setting=true, reset_settings=true, new_profile=true, delete_profile=true, backup=true, export=true}

local function decode(value)
    local result, i = {}, 1
    while i <= #value do
        local c = value:sub(i, i)
        if c == "%" then
            local code = value:sub(i+1, i+2)
            assert(#code == 2 and code:match("^%x%x$"), "invalid percent encoding")
            local n = tonumber(code, 16)
            assert(n ~= 0, "NUL field")
            result[#result+1] = string.char(n)
            i = i + 3
        else
            assert(c:match("^[A-Za-z0-9_.~%-]$"), "invalid field encoding")
            result[#result+1] = c
            i = i + 1
        end
    end
    return table.concat(result)
end

local function fields(line)
    local out = {}
    for field in (line .. "\t"):gmatch("(.-)\t") do out[#out+1] = decode(field) end
    return out
end

local function encode(s)
    return (tostring(s):gsub("[^A-Za-z0-9_.~%-]", function(c)
        return string.format("%%%02X", string.byte(c))
    end))
end

local function integer(s,limit)
    assert(s:match("^%-?%d+$") and #s<=7, "invalid setting integer")
    local n=tonumber(s)
    limit=limit or 100000
    assert(n and n>=-limit and n<=limit, "setting integer outside bound")
    return n
end

local function parse_setting(f)
    assert(#f>=11 and f[3]:match("^[A-Za-z0-9][A-Za-z0-9_.%-]*$") and #f[3]<=64
           and f[5]~="" and #f[5]<=256, "invalid setting row")
    local kind,state,current,default=f[4],f[6],f[7],f[8]
    assert(state=="default" or state=="override" or state=="invalid", "invalid setting state")
    assert(state=="override" or current==default, "invalid default state")
    local row={key=f[3],kind=kind,label=f[5],state=state,value=current,default=default}
    if kind=="slider" then
        assert(#f==11, "invalid slider fields")
        local lo,hi,step=integer(f[9]),integer(f[10]),integer(f[11],200000)
        assert(lo<hi and step>0 and step<=hi-lo and (hi-lo)%step==0 and (hi-lo)/step<=1000, "invalid slider")
        for _,value in ipairs({current,default}) do
            local v=integer(value)
            assert(v>=lo and v<=hi and (v-lo)%step==0, "invalid slider value")
        end
        row.min,row.max,row.step=lo,hi,step
    else
        assert(f[9]=="" and f[10]=="" and f[11]=="", "unexpected setting bounds")
        if kind=="toggle" then
            assert(#f==11 and (current=="true" or current=="false") and (default=="true" or default=="false"), "invalid toggle")
        elseif kind=="choice" then
            assert(#f>=13 and #f<=19, "invalid choice count")
            local seen={}
            row.options={}
            for i=12,#f do
                local option=f[i]
                assert(#option<=48 and option:match("^[A-Za-z0-9][A-Za-z0-9 ._%-]*$") and option:sub(-1)~=" "
                       and not seen[option], "invalid choice option")
                seen[option]=true
                row.options[#row.options+1]=option
            end
            assert(seen[current] and seen[default], "invalid choice value")
        else error("unknown setting type") end
    end
    return row
end

function M.parse(text)
    assert(type(text) == "string" and #text <= MAX_STATE and text:sub(-1) == "\n", "invalid snapshot")
    local view = {mode="demo", profiles={}, mods={}, plan={}, history={}, backups={}, errors={}, settings={}, fingerprints={}}
    local header, done, mode_seen = false, false, false
    local ids, profiles = {}, {}
    for line in text:gmatch("([^\n]*)\n") do
        assert(not done, "data after END")
        local f = fields(line)
        if not header then
            assert(#f == 9 and f[1] == "SBSE_MENU" and f[2] == "1" and f[8] == "false",
                "invalid snapshot header or runtime authorization")
            assert(f[3]:match("^%d+$") and #f[3] <= 9, "invalid acknowledgment")
            view.ack, view.profile, view.plan_status, view.compatibility, view.build, view.message =
                tonumber(f[3]), f[4], f[5], f[6], f[7], f[9]
            view.runtime_allowed = false
            header = true
        elseif f[1] == "MODE" then
            assert(#f == 2 and f[2] == "persistent" and not mode_seen, "invalid menu mode")
            view.mode, mode_seen = f[2], true
        elseif f[1] == "SAVE_SOURCE" then
            assert(view.mode=="persistent" and #f==2 and view.save_source==nil and #f[2]<=32768,
                "invalid save source record")
            view.save_source=f[2]
        elseif f[1] == "COMPAT_REASON" then
            assert(view.mode=="persistent" and #f==2 and view.compat_reason==nil and #f[2]<=2000,
                "invalid compatibility reason")
            view.compat_reason=f[2]
        elseif f[1] == "FINGERPRINT" then
            local names={["Slotbound.exe"]=true,["Slotbound.dat"]=true,["love.dll"]=true,
                ["lua51.dll"]=true,["steam_api64.dll"]=true}
            assert(view.mode=="persistent" and #f==3 and names[f[2]] and view.fingerprints[f[2]]==nil
                and (f[3]=="" or (#f[3]==64 and f[3]:match("^[0-9a-f]+$"))), "invalid fingerprint record")
            view.fingerprints[f[2]]=f[3]
        elseif f[1] == "IMPORT" then
            assert(#f == 7 and not view.import and f[2] ~= "" and f[4] ~= ""
                and ((f[6]=="install" and f[5]=="") or (f[6]=="update" and f[5]~=""))
                and #f[7]==64 and f[7]:match("^[0-9a-f]+$"), "invalid ZIP review")
            view.import={id=f[2], name=f[3], version=f[4], old_version=f[5], action=f[6], sha256=f[7]}
        elseif f[1] == "PROFILE" then
            assert(#f == 2 and f[2] ~= "" and not profiles[f[2]], "invalid profile row")
            profiles[f[2]] = true
            view.profiles[#view.profiles+1] = f[2]
        elseif f[1] == "MOD" then
            assert(#f == 10 and f[2] ~= "" and not ids[f[2]], "invalid mod row")
            assert(f[7] == "true" or f[7] == "false", "invalid installed flag")
            assert(f[10] == "true" or f[10] == "false", "invalid requested flag")
            ids[f[2]] = f[7]=="true" and "installed" or "missing"
            view.mods[#view.mods+1] = {id=f[2], name=f[3], version=f[4], status=f[5],
                order=f[6], installed=f[7]=="true", description=f[8], config=f[9], requested=f[10]=="true"}
        elseif f[1] == "SETTING" then
            assert(view.mode=="persistent" and ids[f[2]]=="installed", "settings require a persistent installed package")
            local row=parse_setting(f)
            local rows=view.settings[f[2]] or {}
            assert(#rows<24, "too many settings")
            for _,old in ipairs(rows) do assert(old.key~=row.key, "duplicate setting") end
            rows[#rows+1]=row
            view.settings[f[2]]=rows
        elseif f[1] == "PLAN" then
            assert(#f == 2, "invalid plan row")
            view.plan[#view.plan+1] = f[2]
        elseif f[1] == "HISTORY" then
            assert(#f == 4, "invalid history row")
            view.history[#view.history+1] = {snapshot=f[2], id=f[3], version=f[4]}
        elseif f[1] == "BACKUP" then
            assert(#f == 4, "invalid backup row")
            view.backups[#view.backups+1] = {snapshot=f[2], created=f[3], files=f[4]}
        elseif f[1] == "ERROR" then
            assert(#f == 3, "invalid error row")
            view.errors[#view.errors+1] = f[2] .. ": " .. f[3]
        elseif f[1] == "END" then
            assert(#f == 1, "invalid end row")
            done = true
        else
            error("unknown snapshot record")
        end
    end
    assert(header and done, "incomplete snapshot")
    assert(not view.import or view.mode=="persistent", "review in demo mode")
    return view
end

function M.action(sequence, command, args)
    args = args or {}
    assert(type(sequence) == "number" and sequence >= 1 and sequence <= 999999999 and sequence == math.floor(sequence),
        "invalid sequence")
    assert(commands[command] == #args, "unsupported action")
    local values = {"SBSE_ACTION", string.format("%.0f", sequence), command}
    for _, arg in ipairs(args) do
        assert(type(arg) == "string" and #arg <= 256 and not arg:find("\0", 1, true), "invalid action argument")
        values[#values+1] = encode(arg)
    end
    local payload = table.concat(values, "\t") .. "\n"
    assert(#payload <= MAX_ACTION, "action too large")
    return payload
end

function M.new(mailbox, expected_mode)
    assert(type(mailbox) == "string" and #mailbox > 0, "explicit preview mailbox required")
    expected_mode = expected_mode or "demo"
    assert(expected_mode == "demo" or expected_mode == "persistent", "invalid expected mode")
    local self = {view=nil, pending=nil, error=nil, disabled=false}
    local state = mailbox .. "/state.txt"
    local request = mailbox .. "/request.txt"
    local temporary = mailbox .. "/request.tmp"
    function self.refresh()
        local f, err = io.open(state, "rb")
        if not f then self.error = "Waiting for local manager service: " .. tostring(err); return false end
        local content = f:read(MAX_STATE+1)
        f:close()
        local ok, view = pcall(M.parse, content)
        if not ok then self.error = "Invalid manager snapshot: " .. tostring(view); return false end
        if view.mode ~= expected_mode then
            self.error = "Unexpected manager mode"; self.disabled = true; return false
        end
        if self.view and view.ack < self.view.ack then
            self.error = "Out-of-order preview snapshot"; self.disabled = true; return false
        end
        self.view = view
        if self.pending and view.ack >= self.pending then self.pending = nil end
        self.error = nil
        return true
    end
    function self.send(command, args)
        if self.disabled or self.pending or not self.view or self.error then return false, "Service not ready" end
        if expected_mode == "persistent" and not persistent[command] then
            return false, "Action unavailable in persistent mode"
        end
        if expected_mode == "demo" and (command == "refresh" or command == "scan" or command=="inspect_zip" or command=="apply_zip" or command=="cancel_zip" or command=="set_setting" or command=="reset_setting" or command=="reset_settings" or command=="new_profile" or command=="delete_profile") then
            return false, "Action unavailable in demo mode"
        end
        if self.view.import and command~="apply_zip" and command~="cancel_zip" then
            return false, "Finish or cancel ZIP review"
        end
        local existing = io.open(request, "rb")
        if existing then existing:close(); return false, "Previous request is still pending" end
        existing = io.open(temporary, "rb")
        if existing then existing:close(); return false, "Unfinished request file; restart the local manager" end
        local ok, payload = pcall(M.action, self.view.ack+1, command, args)
        if not ok then return false, payload end
        local f, err = io.open(temporary, "wb")
        if not f then return false, err end
        local written, failure = f:write(payload)
        local closed, closeError = f:close()
        if not written or not closed then
            os.remove(temporary); return false, failure or closeError
        end
        local renamed, renameError = os.rename(temporary, request)
        if not renamed then os.remove(temporary); return false, renameError end
        self.pending = self.view.ack + 1
        return true
    end
    function self.stage_zip(file)
        if expected_mode~="persistent" or self.disabled or self.pending or not self.view
            or self.error or self.view.import then return false, "Manager not ready for a ZIP" end
        local temp, upload = mailbox.."/upload.tmp", mailbox.."/upload.zip"
        for _, path in ipairs({temp,upload,mailbox.."/review.zip"}) do
            local existing=io.open(path,"rb")
            if existing then existing:close(); return false,"Unfinished ZIP import; restart manager" end
        end
        local opened, output, created = false, nil, false
        local ok, err=pcall(function()
            assert(file:getFilename():lower():sub(-4)==".zip","Drop an SBSE .zip package")
            assert(file:open("r"),"Cannot open dropped ZIP")
            opened=true
            local size=file:getSize()
            assert(type(size)=="number" and size>0 and size<=64*1024*1024,"ZIP must be at most 64 MiB")
            output=assert(io.open(temp,"wb")); created=true
            local remaining=size
            while remaining>0 do
                local n=math.min(remaining,1024*1024)
                local data,count=file:read(n)
                assert(type(data)=="string" and #data==n and count==n,"ZIP changed or could not be read")
                assert(output:write(data))
                remaining=remaining-n
            end
            local extra=file:read(1)
            assert(not extra or #extra==0,"ZIP grew during import")
            assert(output:close()); output=nil
            file:close(); opened=false
            assert(os.rename(temp,upload)); created=false
        end)
        if output then pcall(function() output:close() end) end
        if opened then pcall(function() file:close() end) end
        if created then os.remove(temp) end
        if not ok then return false,tostring(err) end
        local sent,failure=self.send("inspect_zip",{})
        if not sent then os.remove(upload); return false,failure end
        return true
    end
    return self
end
return M
