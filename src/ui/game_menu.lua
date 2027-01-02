-- In-frame LÖVE UI. The v1 host owns F7 input and uses just the HUD here.
-- In an embedded source build the host can route F10 and mouse input to us.
local Menu = {}
local width, height, pageSize = 650, 478, 7
local mint, white, muted = {.39,.92,.79}, {.95,.97,1}, {.67,.76,.84}
local function clean(value)
    return tostring(value):gsub("%c"," ")
end
local function fit(font, value, size)
    local s = clean(value)
    if font:getWidth(s)<=size then return s end
    while #s>0 and font:getWidth(s.."...")>size do s=s:gsub(".[\128-\191]*$","") end
    return s.."..."
end
function Menu.new(g, profile, shortcut)
    local self = {open=false, selected=1, notice=""}
    local regular, title
    local function geometry()
        local sw, sh = g.getDimensions()
        local scale = math.min(sw/(width+24), sh/(height+24), math.max(1,sh/900))
        return (sw-width*scale)/2, (sh-height*scale)/2, scale, sw, sh
    end
    local function box(x,y,w,h,c)
        g.setColor(unpack(c))
        g.rectangle("fill",x,y,w,h,7)
    end
    local function label(font, msg, x,y,w,color)
        g.setFont(font)
        g.setColor(unpack(color))
        g.print(fit(font,msg,w),x,y)
    end
    local function paint(session, rows, hud)
        g.origin()
        g.setScissor()
        g.setShader()
        local x,y,scale,sw,sh = geometry()
        regular = regular or g.newFont(15)
        title = title or g.newFont(23)
        if not self.open then
            if not hud then return end
            local panels = session.panels()
            local lines = {}
            for _,p in ipairs(panels) do lines[#lines+1]=p.title.."   "..p.value end
            for _,i in ipairs(session.items()) do
                if i.quantity>0 then lines[#lines+1]=i.label.."   "..i.quantity.." / "..i.maximum end
            end
            local n=math.min(#lines,4)
            if n==0 then return end
            g.translate(sw-420*scale-10, sh-(51+n*23)*scale-10)
            g.scale(scale,scale)
            box(0,0,420,51+n*23,{.045,.075,.115,.94})
            label(regular, "SBSE    /    "..shortcut.."  Mods", 15,11,390,mint)
            for j=1,n do label(regular,lines[j],15,15+23*j,390,white) end
            return
        end
        box(0,0,sw,sh,{.01,.025,.05,.62})
        g.translate(x,y)
        g.scale(scale,scale)
        box(0,0,width,height,{.055,.085,.13,.99})
        label(title,"SBSE    /    "..(self.tab or "Mods"),22,18,325,mint)
        label(regular,"Profile   "..profile,368,25,258,white)
        if self.tabs then
            box(16,52,190,32,{.10,.22,.26})
            label(regular,"Tab: "..(self.tab=="Cheats" and "Mods" or "Cheats"),28,59,165,mint)
            label(regular,"Up/Down Select   Enter Apply   Esc Return",222,58,400,muted)
        else
            label(regular,"Up / Down   Select      Enter   Apply      Esc   Return",22,58,600,muted)
        end
        self.selected = math.max(1,math.min(#rows,self.selected))
        local offset=math.floor((self.selected-1)/pageSize)*pageSize
        for i=1,pageSize do
            local n=offset+i
            local row=rows[n]
            if row then
                local top=92+(i-1)*46
                local selected=n==self.selected
                box(16,top,width-32,41,selected and {.10,.28,.30} or {.095,.14,.20})
                label(regular,row[1],30,top+11,400,white)
                label(regular,row[2],444,top+11,180,selected and mint or muted)
            end
        end
        label(regular,self.notice~="" and self.notice or session.summary(),22,435,510,mint)
        label(regular,self.selected.." / "..#rows,550,435,80,muted)
    end
    function self.draw(session,rows,hud)
        if not self.open and not hud then return end
        g.push("all")
        local ok,err=pcall(paint,session,rows,hud)
        g.pop()
        if not ok then error(err,0) end
    end
    function self.hit_tab(x,y)
        if not self.tabs then return false end
        local left,top,scale=geometry()
        x,y=(x-left)/scale,(y-top)/scale
        return x>=16 and x<=206 and y>=52 and y<=84
    end
    function self.hit(x,y)
        local left,top,scale=geometry()
        x,y=(x-left)/scale,(y-top)/scale-92
        if x<16 or x>width-16 or y<0 or y>=pageSize*46 or y%46>=41 then return end
        return math.floor((self.selected-1)/pageSize)*pageSize+math.floor(y/46)+1
    end
    return self
end
return Menu
