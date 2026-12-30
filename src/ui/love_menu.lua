-- Original LÖVE renderer. The menu receives a portable view/action service.
-- Nothing here depends on Slotbound classes, callbacks, files, or art.
local Menu = {}
local W, H = 1160, 760
local C = {
    bg={0.056,0.082,0.116}, sidebar={0.082,0.118,0.161}, panel={0.105,0.153,0.205},
    line={0.18,0.25,0.31}, text={0.92,0.95,0.97}, muted={0.59,0.69,0.76},
    accent={0.28,0.83,0.70}, active={0.13,0.28,0.30}, warning={1.0,0.77,0.49},
}
local tabs = {"Mods", "Load order", "Recovery", "Save backups", "Profiles", "Diagnostics"}
-- Bound arbitrary package text without slicing a UTF-8 continuation byte.
local function short(value, limit)
    local s=tostring(value or ""):gsub("%c", " ")
    if #s<=limit then return s end
    local i=limit+1
    while i>1 and s:byte(i)>=128 and s:byte(i)<=191 do i=i-1 end
    return s:sub(1,i-1).."…"
end

function Menu.new(client, g)
    local self = {tab=1, selected={}, page={}, hits={}, local_message=nil, confirm=nil, config_id=nil, config_page=1, choice=nil}
    local fonts = {small=g.newFont(12), normal=g.newFont(15), medium=g.newFont(19),
                   large=g.newFont(29), title=g.newFont(34)}
    local function color(c) g.setColor(c[1],c[2],c[3],1) end
    local function rect(c,x,y,w,h,r) color(c); g.rectangle("fill",x,y,w,h,r or 0) end
    local function text(s,x,y,w,font,c,align)
        color(c or C.text); g.setFont(fonts[font or "normal"])
        g.printf(tostring(s or ""),x,y,w,align or "left")
    end
    local function divider(x,y,w) rect(C.line,x,y,w,1) end
    local function button(label,x,y,w,h,action,enabled,primary)
        local active = enabled ~= false
        rect(active and (primary and C.active or C.panel) or C.sidebar,x,y,w,h,6)
        if active then
            color(primary and C.accent or C.line); g.rectangle("line",x,y,w,h,6)
        end
        text(label,x+4,y+(h-15)/2-2,w-8,"normal",active and (primary and C.accent or C.text) or C.muted,"center")
        if active then self.hits[#self.hits+1]={x=x,y=y,w=w,h=h,action=action} end
    end
    local function send(command,args)
        self.local_message=nil
        local ok, err = client.send(command,args or {})
        if not ok then self.local_message=tostring(err) end
    end
    local function available()
        return client.view ~= nil and not client.pending and not client.error and not client.disabled
    end
    local function ask(message,command,args)
        self.confirm={message=message,command=command,args=args}
    end
    local function by_id(rows,id,key)
        for _, row in ipairs(rows) do if row[key] == id then return row end end
    end
    local function selected(rows,key,tab)
        local row=by_id(rows,self.selected[tab],key) or rows[1]
        self.selected[tab]=row and row[key] or nil
        return row
    end
    local function title(t,subtitle)
        text(t,244,113,880,"large")
        text(subtitle,246,157,880,"normal",C.muted)
    end
    local function list_rows(rows,key,tab,x,y,w,visible,show)
        local maximum=math.max(1,math.ceil(#rows/visible))
        local page=math.max(1,math.min(self.page[tab] or 1,maximum))
        self.page[tab]=page
        local first=(page-1)*visible+1
        for i=first,math.min(first+visible-1,#rows) do
            local row=rows[i]; local yy=y+(i-first)*54
            local active=self.selected[tab]==row[key]
            rect(active and C.active or C.panel,x,yy,w,46,6)
            if active then rect(C.accent,x,yy,3,46,2) end
            show(row,x+12,yy+8,w-24)
            self.hits[#self.hits+1]={x=x,y=yy,w=w,h=46,action=function()
                self.selected[tab]=row[key]
            end}
        end
        if maximum>1 then
            button("Previous",x,y+visible*54,w/3,32,function() self.page[tab]=page-1 end,page>1)
            text(page.." / "..maximum,x+w/3,y+visible*54+7,w/3,"small",C.muted,"center")
            button("Next",x+w*2/3,y+visible*54,w/3,32,function() self.page[tab]=page+1 end,page<maximum)
        end
    end

    local function mods(view)
        local persistent = view.mode == "persistent"
        title("Installed mods",persistent and "Manage local packages and requested load order." or "Manage sample packages and requested load order.")
        local row=selected(view.mods,"id",1)
        rect(C.sidebar,244,194,500,424,8)
        text("PACKAGE",258,207,245,"small",C.muted)
        text("PROFILE",548,207,182,"small",C.muted)
        list_rows(view.mods,"id",1,253,231,482,6,function(item,x,y,w)
            text(short(item.name,27),x,y,w*0.60,"normal")
            text(short(item.id.."  •  "..(item.version~="" and item.version or "missing"),40),x,y+21,w*0.60,"small",C.muted)
            text((item.order~="" and item.order.."  " or "")..item.status,x+w*0.63,y+8,w*0.37,"small",
                item.status=="Missing" and C.warning or C.accent)
        end)
        if #view.mods==0 then text("No installed or requested packages.",260,248,460,"normal",C.muted) end
        rect(C.panel,756,194,380,424,8)
        if row then
            text(short(row.name,27),776,209,338,"medium")
            text(short(row.id.."  /  "..(row.version~="" and row.version or "not installed"),44),776,238,338,"small",C.muted)
            divider(776,263,338)
            text(short(row.description~="" and row.description or "No installed manifest.",88),776,279,338,"normal",C.muted)
            text("Profile state",776,351,338,"small",C.muted)
            text(row.status,776,371,338,"medium",C.accent)
            text("Configuration",776,412,338,"small",C.muted)
            local settings=(view.settings or {})[row.id] or {}
            text(persistent and (#settings>0 and (#settings.." declared settings") or "No declared settings") or short(row.config,52),
                776,433,338,"normal")
            local enabled=available()
            button(row.requested and "Unrequest" or "Request",776,476,164,37,function()
                send(row.requested and "unrequest" or "request",{row.id})
            end,enabled and (row.installed or row.requested),true)
            if not persistent then
                button("Toggle greeting",948,476,166,37,function() send("toggle_greeting",{row.id}) end,
                    enabled and row.installed and row.id=="example.hello")
                button("Update sample",776,522,164,37,function() send("update_sample",{row.id}) end,
                    enabled and row.installed and row.id=="example.hello" and row.version=="1.0.0")
            end
            button("Retain & remove",948,persistent and 476 or 522,166,37,function()
                ask("Remove this package? Its current version will be retained.", "uninstall",{row.id})
            end,enabled and row.installed)
            if persistent then
                button("Configure",776,522,338,37,function()
                    self.config_id=row.id; self.config_page=1
                end,enabled and row.installed and #settings>0,true)
            end
            text("Package scripts are never executed.",776,578,338,"small",C.muted)
        else
            text("No package selected.",776,215,338,"normal",C.muted)
        end
        if persistent then
            button("Refresh library",244,634,180,40,function() send("refresh") end,available())
            button("Scan Steam build",434,634,185,40,function() send("scan") end,available())
            text("Drop an SBSE ZIP here to review install/update.",636,643,500,"small",C.muted)
            return
        end
        local core=by_id(view.mods,"example.core","id")
        local hello=by_id(view.mods,"example.hello","id")
        button("Install Example Core",244,634,220,40,function() send("install_sample",{"example.core"}) end,
            available() and (not core or not core.installed))
        button("Install Example Hello",474,634,220,40,function() send("install_sample",{"example.hello"}) end,
            available() and (not hello or not hello.installed))
    end

    local function configuration(view)
        local row=by_id(view.mods,self.config_id,"id")
        local settings=(view.settings or {})[self.config_id] or {}
        if not row or not row.installed or #settings==0 then
            self.config_id=nil; self.choice=nil; mods(view); return
        end
        title(short(row.name,46).." settings","Changes are saved for the active profile only.")
        local page_size=4
        local max_page=math.max(1,math.ceil(#settings/page_size))
        self.config_page=math.min(self.config_page,max_page)
        local enabled=available()
        rect(C.sidebar,244,194,892,424,8)
        for index=1,page_size do
            local setting=settings[(self.config_page-1)*page_size+index]
            if not setting then break end
            local y=205+(index-1)*101
            rect(C.panel,256,y,868,92,7)
            text(short(setting.label,46),272,y+12,353,"medium")
            local state=setting.state=="invalid" and "Invalid override — change or reset" or
                (setting.state=="override" and "Profile override" or "Default")
            text(state.."   |   Default: "..short(setting.default,34),272,y+43,353,"small",
                 setting.state=="invalid" and C.warning or C.muted)
            local function change(value) send("set_setting",{row.id,setting.key,tostring(value)}) end
            if setting.kind=="toggle" then
                local on=setting.value=="true"
                button(on and "On" or "Off",640,y+24,306,42,function()
                    change(on and "false" or "true")
                end,enabled,on)
            elseif setting.kind=="choice" then
                button(short(setting.value,37).."  [v]",640,y+24,306,42,function()
                    self.choice={id=row.id,key=setting.key,profile=view.profile,ack=view.ack,setting=setting}
                end,enabled)
            else
                local value=tonumber(setting.value)
                local low,high,step=setting.min,setting.max,setting.step
                local bar_x,bar_w=686,214
                text(tostring(value),640,y+5,306,"normal",C.accent,"center")
                rect(C.sidebar,bar_x,y+42,bar_w,11,4)
                local pos=(value-low)/(high-low)*bar_w
                if pos>0 then rect(C.accent,bar_x,y+42,pos,11,4) end
                rect(C.text,bar_x+pos-4,y+37,8,21,3)
                if enabled then
                    self.hits[#self.hits+1]={x=bar_x,y=y+27,w=bar_w,h=43,action=function(x)
                        local ratio=math.max(0,math.min(1,(x-bar_x)/bar_w))
                        change(low+math.floor(ratio*(high-low)/step+0.5)*step)
                    end}
                end
                button("−",640,y+27,37,42,function() change(value-step) end,enabled and value>low)
                button("+",909,y+27,37,42,function() change(value+step) end,enabled and value<high)
            end
            button("Reset",966,y+24,140,42,function()
                send("reset_setting",{row.id,setting.key})
            end,enabled and setting.state~="default")
        end
        button("Back to mods",244,634,170,40,function() self.config_id=nil end,true)
        button("Previous",430,634,112,40,function() self.config_page=self.config_page-1 end,self.config_page>1)
        text(self.config_page.." / "..max_page,546,647,80,"small",C.muted,"center")
        button("Next",632,634,112,40,function() self.config_page=self.config_page+1 end,self.config_page<max_page)
        button("Reset all declared settings",766,634,370,40,function()
            ask("Reset all declared settings for this package in the active profile?", "reset_settings",{row.id})
        end,enabled)
    end

    local function plan(view)
        title("Load order","Dependency and conflict validation; no game execution is authorized.")
        rect(C.panel,244,194,892,91,8)
        text(view.plan_status=="plan_valid" and "Valid dependency plan" or "Plan blocked",264,211,850,"medium",
            view.plan_status=="plan_valid" and C.accent or C.warning)
        text("Steam: "..view.compatibility.."   |   Build: "..(view.build~="" and view.build or "not checked"),
            264,246,850,"normal",C.muted)
        rect(C.sidebar,244,299,892,375,8)
        local ordered={}
        for _, row in ipairs(view.mods) do if row.order~="" then ordered[#ordered+1]=row end end
        table.sort(ordered,function(a,b) return tonumber(a.order)<tonumber(b.order) end)
        text("PROPOSED ORDER",264,318,430,"small",C.muted)
        for i,row in ipairs(ordered) do
            if i<=9 then text(short(row.order.."   "..row.name.."  "..row.version,45),264,345+(i-1)*28,430,"normal") end
        end
        if #ordered==0 then text("No packages planned.",264,345,430,"normal",C.muted) end
        text("WARNINGS",728,318,388,"small",C.muted)
        local warnings={}
        for _, item in ipairs(view.plan) do warnings[#warnings+1]=item end
        for _, item in ipairs(view.errors) do warnings[#warnings+1]=item end
        text(#warnings>0 and table.concat(warnings,"\n\n") or "No dependency or storage warnings.",
            728,345,388,"normal",#warnings>0 and C.warning or C.muted)
    end

    local function recovery(view)
        title("Package recovery","Restore retained package versions without overwriting history.")
        local row=selected(view.history,"snapshot",3)
        rect(C.sidebar,244,194,892,424,8)
        list_rows(view.history,"snapshot",3,254,207,872,6,function(item,x,y,w)
            text(item.id.."  /  "..item.version,x,y,w,"normal")
            text(item.snapshot,x,y+21,w,"small",C.muted)
        end)
        if #view.history==0 then text("No history yet. Update or remove a package to retain its previous version.",
            264,223,850,"normal",C.muted) end
        button("Restore selected version",244,634,254,40,function()
            ask("Restore the retained package? The existing version, if any, is retained.", "restore",{row.snapshot})
        end,available() and row~=nil,true)
    end

    local function backups(view)
        local persistent = view.mode == "persistent"
        title("Save backups",persistent and "Create verified backups and export copies. No live restore." or "Synthetic demo files only. No live save access or live restore.")
        local row=selected(view.backups,"snapshot",4)
        rect(C.sidebar,244,194,892,424,8)
        list_rows(view.backups,"snapshot",4,254,207,872,6,function(item,x,y,w)
            text(item.files.."  /  "..item.created,x,y,w,"normal")
            text(item.snapshot,x,y+21,w,"small",C.muted)
        end)
        if #view.backups==0 then text("No snapshots.",264,223,850,"normal",C.muted) end
        if persistent then
            button("Verify selected",244,634,178,40,function() send("verify",{row.snapshot}) end,available() and row~=nil,true)
            local source=view.save_source or ""
            text(source~="" and ("Source: "..short(source,108)) or "No save source selected. Launch with --save-dir to create backups.",
                262,568,858,"small",C.muted)
            button("Create backup",434,634,178,40,function()
                ask("Confirm Slotbound is closed and the displayed save source is correct. Create a verified copy?", "backup",{})
            end,available() and source~="")
            button("Export verified copy",624,634,224,40,function()
                ask("Export this snapshot to a new folder under SBSE save-exports? No live save is overwritten.", "export",{row.snapshot})
            end,available() and row~=nil)
            text("Exports: SBSE save-exports",866,643,270,"small",C.muted)
        else
            button("Create synthetic backup",244,634,250,40,function() send("backup") end,available(),true)
            button("Verify selected",506,634,178,40,function() send("verify",{row.snapshot}) end,available() and row~=nil)
            button("Export verified copy",696,634,218,40,function() send("export",{row.snapshot}) end,available() and row~=nil)
        end
    end

    local function profiles(view)
        title("Profiles","Select, create, copy or delete local mod profiles.")
        local rows={}
        for _,name in ipairs(view.profiles) do rows[#rows+1]={name=name} end
        local row=selected(rows,"name",5)
        rect(C.sidebar,244,194,892,424,8)
        list_rows(rows,"name",5,254,207,872,6,function(item,x,y,w)
            text(short(item.name,72),x,y,w*0.70,"normal")
            text(item.name==view.profile and "Active" or "Inactive",x+w*0.74,y+5,w*0.22,"small",
                item.name==view.profile and C.accent or C.muted)
        end)
        local ready=available() and view.profile~=""
        button("Activate selected",244,634,215,40,function() send("profile",{row.name}) end,
            ready and row~=nil and row.name~=view.profile,true)
        button("New empty profile",471,634,206,40,function() send("new_profile") end,ready)
        button("Copy active",689,634,190,40,function() send("copy_profile") end,ready)
        button("Delete selected",891,634,245,40,function()
            ask("Permanently delete inactive profile "..short(row.name,50).."? Packages and save backups remain.",
                "delete_profile",{row.name})
        end,ready and row~=nil and row.name~=view.profile)
    end

    local function diagnostics(view)
        title("Compatibility diagnostics","Read-only Steam build and file fingerprint checks.")
        rect(C.panel,244,194,892,132,8)
        text("Steam: "..short(view.compatibility,50),264,209,850,"medium",
             view.compatibility=="baseline_match" and C.accent or C.warning)
        text("Build ID: "..(view.build~="" and short(view.build,30) or "not checked"),264,243,850,"normal")
        text(short(view.compat_reason or "Run a Steam build scan to populate diagnostics.",210),264,271,850,"small",C.muted)
        rect(C.sidebar,244,340,892,278,8)
        text("OBSERVED SHA-256 FINGERPRINTS",264,356,850,"small",C.muted)
        local names={"Slotbound.exe","Slotbound.dat","love.dll","lua51.dll","steam_api64.dll"}
        for i,name in ipairs(names) do
            local digest=(view.fingerprints or {})[name]
            text(name,264,389+(i-1)*39,200,"normal")
            text(digest==nil and "Not inspected" or (digest=="" and "Missing or invalid" or digest),
                470,389+(i-1)*39,644,"small",digest=="" and C.warning or C.muted)
        end
        button("Scan Steam build",244,634,205,40,function() send("scan") end,available(),true)
        text("Runtime disabled: game-side adapter and offline isolation remain unverified.",466,643,670,"small",C.warning)
    end

    local function draw_body(overlay)
        self.hits={}
        -- A cooperating host may have arbitrary transform, clip, shader,
        -- stencil, blend and color state. Reset only inside the saved stack.
        g.origin()
        g.setScissor()
        g.setShader()
        g.setBlendMode("alpha", "alphamultiply")
        g.setColorMask(true,true,true,true)
        g.setWireframe(false)
        g.setStencilTest()
        g.setDepthMode()
        g.setLineWidth(1)
        local width,height=g.getDimensions()
        local scale=math.min(width/W,height/H)
        self.scale,self.ox,self.oy=scale,(width-W*scale)/2,(height-H*scale)/2
        if overlay then
            -- Composite a full-window modal without clearing the host's target.
            rect(C.bg,0,0,width,height)
        else
            g.clear(C.bg[1],C.bg[2],C.bg[3],1)
        end
        g.translate(self.ox,self.oy); g.scale(scale,scale)
        rect(C.bg,0,0,W,H)
        rect(C.sidebar,0,0,222,H)
        text("SBSE",24,24,176,"title",C.accent)
        text("Slotbound Mod Manager",24,71,190,"small",C.muted)
        divider(24,103,174)
        local view=client.view
        self.draw_ack=view and view.ack or nil
        local persistent = view and view.mode == "persistent"
        for i,label in ipairs(tabs) do
            if i<=4 or persistent then
                local yy=126+(i-1)*54
                button(label,18,yy,186,44,function() self.tab=i; self.confirm=nil; self.config_id=nil; self.choice=nil end,true,self.tab==i)
            end
        end
        text(persistent and "LOCAL PACKAGE STORE" or "ISOLATED NATIVE PREVIEW",24,persistent and 465 or 391,174,"small",C.accent)
        text(persistent and "Game runtime disabled.\nChanges apply to SBSE profiles, not the game." or "Game runtime disabled.\nOriginal LÖVE interface using synthetic data.",24,persistent and 493 or 419,174,"normal",C.muted)
        if overlay then text("F10 / Esc: return to host",24,544,174,"small",C.accent) end
        text("ACTIVE PROFILE",246,24,230,"small",C.muted)
        text(short(view and view.profile or "Connecting",24),246,44,260,"medium")
        if view then
            button("Next profile",510,26,142,39,function()
                local index=1
                for i,name in ipairs(view.profiles) do if name==view.profile then index=i end end
                send("profile",{view.profiles[index % #view.profiles + 1]})
            end,available() and #view.profiles>1)
            button("Copy profile",662,26,142,39,function() send("copy_profile") end,available())
        end
        text("RUNTIME DISABLED",838,36,297,"normal",C.warning,"right")
        divider(244,85,892)
        if view then
            if self.tab==1 then
                if self.config_id then configuration(view) else mods(view) end
            elseif self.tab==2 then plan(view)
            elseif self.tab==3 then recovery(view)
            elseif self.tab==4 then backups(view)
            elseif self.tab==5 then profiles(view)
            else diagnostics(view) end
        else
            title("Connecting to preview service","Open through the SBSE native preview launcher.")
        end
        rect(C.sidebar,222,691,938,69)
        local message=self.local_message or client.error or (client.pending and "Waiting for local service…")
            or (view and view.message) or "Waiting for local service…"
        if client.disabled then message="Preview connection timed out or became invalid. Close and restart the manager." end
        text(message,245,710,890,"normal",(client.error or client.disabled) and C.warning or C.text)
        if self.choice and (not view or self.choice.id~=self.config_id or self.choice.profile~=view.profile
                or self.choice.ack~=view.ack) then self.choice=nil end
        if view and view.import then
            local review=view.import
            self.hits={}
            g.setColor(0,0,0,0.67); g.rectangle("fill",0,0,W,H)
            rect(C.panel,285,235,590,290,10)
            text("Review "..review.action,309,255,542,"medium")
            text(short(review.name,70),309,295,542,"large")
            text(short(review.id,75),309,337,542,"normal",C.muted)
            text((review.old_version~="" and short(review.old_version,30).." → " or "Version ")..short(review.version,30),
                309,367,542,"medium",C.accent)
            text("Packages are stored locally; scripts are not executed.",309,403,542,"normal",C.muted)
            button("Cancel",309,458,255,43,function() send("cancel_zip") end,available())
            button(review.action=="update" and "Update package" or "Install package",577,458,274,43,
                function() send("apply_zip",{review.sha256}) end,available(),true)
        elseif self.choice then
            local choice=self.choice
            self.hits={}
            g.setColor(0,0,0,0.67); g.rectangle("fill",0,0,W,H)
            rect(C.panel,340,116,480,524,10)
            text(short(choice.setting.label,45),362,137,436,"medium")
            for i,option in ipairs(choice.setting.options) do
                button(short(option,48),362,180+(i-1)*47,436,40,function()
                    self.choice=nil; send("set_setting",{choice.id,choice.key,option})
                end,available(),option==choice.setting.value)
            end
            button("Cancel",362,587,436,36,function() self.choice=nil end,true)
        elseif self.confirm then
            self.hits={}
            g.setColor(0,0,0,0.67); g.rectangle("fill",0,0,W,H)
            rect(C.panel,330,259,500,216,10)
            text("Confirm action",352,281,456,"medium")
            text(self.confirm.message,352,324,456,"normal",C.muted)
            button("Cancel",352,412,212,43,function() self.confirm=nil end,true)
            button("Continue",576,412,232,43,function()
                local c=self.confirm; self.confirm=nil; send(c.command,c.args)
            end,available(),true)
        end
    end

    function self.draw(options)
        local overlay = options and options.overlay == true
        -- push("all") is documented by LÖVE 11.5 and restores the host's
        -- graphics state even if rendering fails. Never switch the canvas.
        g.push("all")
        local ok, failure = pcall(draw_body, overlay)
        g.pop()
        if not ok then
            self.hits={}
            error(failure, 0)
        end
    end

    function self.click(x,y,button_number)
        if button_number~=1 or not self.scale or (client.view and self.draw_ack~=client.view.ack) then return end
        x,y=(x-self.ox)/self.scale,(y-self.oy)/self.scale
        for i=#self.hits,1,-1 do
            local hit=self.hits[i]
            if x>=hit.x and x<=hit.x+hit.w and y>=hit.y and y<=hit.y+hit.h then
                hit.action(x,y); return
            end
        end
    end
    function self.drop(file)
        if not available() or client.view.mode~="persistent" or self.confirm or self.choice or self.config_id or client.view.import then
            self.local_message="Finish the current action before importing a ZIP."
            return false
        end
        local ok,err=client.stage_zip(file)
        self.local_message=not ok and tostring(err) or nil
        return ok
    end
    function self.key(key)
        if client.view and client.view.import then
            if key=="escape" and available() then send("cancel_zip") end
            return true
        end
        if self.choice then
            if key=="escape" then self.choice=nil end
            return true
        end
        if key=="escape" and self.confirm then self.confirm=nil; return true end
        if self.confirm then return false end
        if key=="escape" and self.config_id then self.config_id=nil; return true end
        for i=1,#tabs do
            if key=="f"..i and (i<=4 or (client.view and client.view.mode=="persistent")) then
                self.tab=i; self.config_id=nil; return true
            end
        end
        return false
    end
    return self
end
return Menu
