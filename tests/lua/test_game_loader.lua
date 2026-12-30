-- No game globals, files or process. Exercise the shipped loader with fixed
-- bytes supplied by the runner. Actual LÖVE file and hashing APIs run in CI.
return function(loaderSource, profile, sha)
    local identity, isolated, count, read = "Slotbound_full", true, 0, 0
    local function update() count=count+1 end
    local function draw() end
    local function nop() end
    local depth=0
    local body=profile
    love={update=update, draw=draw, getVersion=function() return 11,5,0 end,
        filesystem={
            getIdentity=function() return identity end,
            getInfo=function(name,kind)
                assert(name=="sbse.lua" and kind=="file")
                return {size=#body}
            end,
            read=function(name,n)
                assert(name=="sbse.lua" and n>#body)
                read=read+1
                return body
            end
        },
        data={
            hash=function(algorithm,bytes)
                assert(algorithm=="sha256" and bytes==body)
                return sha
            end,
            encode=function(kind,encoding,value)
                assert(kind=="string" and encoding=="hex")
                return value
            end
        },
        graphics={getDimensions=function()return 1280,720 end,
            newFont=function()return {getWidth=function(_,s)return #s*8 end}end,
            push=function()depth=depth+1 end, pop=function()depth=depth-1 end,
            setShader=nop, setScissor=nop, origin=nop, setFont=nop, setColor=nop,
            translate=nop, scale=nop, rectangle=nop, print=nop}}
    local loader=assert(loadstring(loaderSource))()
    local world={phase="menu",freeSpinCredits=0}
    local opts={appid="4459590",build_id="27477013",world=world,log=nop,
        isolated=function() return isolated end,
        approve=function(hash) return hash==sha end}
    assert(not loader.start(opts) and read==0)
    identity="sbse_dev"
    opts.build_id="unknown"
    assert(not loader.start(opts) and read==0)
    opts.build_id="27477013"
    isolated=false
    assert(not loader.start(opts) and read==0)
    isolated=true
    local approve=opts.approve
    opts.approve=function()return false end
    assert(not loader.start(opts) and read==1 and love.update==update)
    body="-- SBSE test\nreturn {id='wrong'}"
    opts.approve=approve
    assert(not loader.start(opts) and love.update==update)
    body=profile
    local ui=assert(loader.start(opts))
    assert(not loader.start(opts) and ui.profile_sha256==sha)
    local function press(key)
        love.keypressed(key,key,false)
        love.keyreleased(key,key)
    end
    love.update(.01)
    local ally={hp=2,maxhp=7}
    world.battlefield={wave={id=1,active=true},allies={ally}}
    world.phase="battle"
    love.update(.01)
    love.update(.01)
    press("f10")
    love.update(.01)
    love.draw()
    assert(ui.is_open() and depth==0 and count==3 and ui.report().items[1].quantity==1)
    press("return")
    for i=1,3 do press("down") end
    press("return")
    assert(ally.hp==7 and ui.report().items[1].quantity==0)
    press("escape")
    world.phase="spin"
    world.slot={spin={active=false}}
    for i=1,3 do
        world.slot.spin.active=true
        love.update(.01)
        world.slot.spin.active=false
        love.update(.01)
    end
    press("f10")
    press("down")
    press("return")
    press("return")
    assert(world.freeSpinCredits==5)
    local totals=ui.report().runtime.observed
    assert(totals.waves==1 and totals.spins==3 and totals.used==2)
    isolated=false
    love.update(.01)
    assert(ui.report().runtime.phase=="stopped" and not ui.is_open())
    loader.stop()
    assert(love.update==update and love.draw==draw and love.keypressed==nil)
    isolated=true
    assert(loader.start(opts))
    love.quit()
    assert(love.quit==nil and love.update==update)
    assert(loader.start(opts))
    loader.stop()
    return true
end
