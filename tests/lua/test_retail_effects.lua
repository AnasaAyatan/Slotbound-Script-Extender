-- Synthetic game state only: proves bounds and denial, not retail semantics.
return function(observer, isolation)
    local O=assert(loadstring(observer))()
    local G=assert(loadstring(isolation))()
    local identity="stock"
    local fs={setIdentity=function(s) identity=s end,
        getIdentity=function() return identity end,
        getSaveDirectory=function() return "C:/saves/"..identity end}
    local selected="sbse_retail_"..string.rep("a",32)
    local g=G.install({filesystem=fs},selected,"C:/saves/"..selected)
    assert(g.valid())
    fs.setIdentity("stock")
    assert(g.valid() and fs.getIdentity()==selected)
    local world={phase="spin",freeSpinCredits=1,spinsLeft=0,battlefield={mode="spin",wave={id=1,active=false}},
        slot={spin={active=false}}}
    assert(not O.apply(world,"free_spins",function()return false end) and world.freeSpinCredits==1)
    assert(O.apply(world,"free_spins",g.valid) and world.freeSpinCredits==6 and world.spinsLeft==5)
    world.slot.spin.active=true
    assert(not O.apply(world,"free_spins",g.valid) and world.freeSpinCredits==6 and world.spinsLeft==5)
    world.slot.spin.active=false;world.freeSpinCredits=995
    assert(not O.apply(world,"free_spins",g.valid) and world.freeSpinCredits==995 and world.spinsLeft==5)
    world.freeSpinCredits=1;world.coins=100;world.battlefield=nil
    assert(O.apply(world,"free_spins",g.valid,2) and world.freeSpinCredits==3 and world.spinsLeft==7)
    assert(not O.apply(world,"free_spins",g.valid,6) and world.freeSpinCredits==3 and world.spinsLeft==7)
    -- Fail closed on missing, fractional, or over-cap allowance: no partial
    -- credit writes or inventory consumption. Both guards are rechecked.
    world.spinsLeft=nil
    assert(not O.apply(world,"free_spins",g.valid,2) and world.freeSpinCredits==3)
    world.spinsLeft=1.5
    assert(not O.apply(world,"free_spins",g.valid,2) and world.freeSpinCredits==3 and world.spinsLeft==1.5)
    world.spinsLeft=998
    assert(not O.apply(world,"free_spins",g.valid,2) and world.freeSpinCredits==3 and world.spinsLeft==998)
    world.spinsLeft=0;world.freeSpinCredits=9
    local checks2=0
    assert(not O.apply_cheat(world,"floor_credits",function()checks2=checks2+1;return checks2==1 end,5))
    assert(world.spinsLeft==0 and world.freeSpinCredits==9)
    local floorOk,_,floorChanged=O.apply_cheat(world,"floor_credits",g.valid,5)
    assert(floorOk and floorChanged and world.spinsLeft==5 and world.freeSpinCredits==9)
    floorOk,_,floorChanged=O.apply_cheat(world,"floor_credits",g.valid,5)
    assert(floorOk and not floorChanged and world.spinsLeft==5 and world.freeSpinCredits==9)
    world.spinsLeft=12;world.freeSpinCredits=0
    assert(O.apply_cheat(world,"floor_credits",g.valid,5) and world.spinsLeft==12 and world.freeSpinCredits==5)
    world.spinsLeft=0;world.freeSpinCredits=9
    assert(O.apply_cheat(world,"free_spins",g.valid,5) and world.spinsLeft==5 and world.freeSpinCredits==14)
    assert(not O.apply(world,"grant_coins",g.valid,101) and world.coins==100)
    assert(O.apply(world,"grant_coins",g.valid,50) and world.coins==150)
    world.coins=999990
    assert(not O.apply(world,"grant_coins",g.valid,50) and world.coins==999990)
    world.coins=10;world.jungsu=1;world.coreFreeRerollsRemaining=98
    assert(not O.apply_cheat(world,"grant_rerolls",g.valid,2) and world.coreFreeRerollsRemaining==98)
    assert(O.apply_cheat(world,"grant_essence",g.valid,10) and world.jungsu==11)
    assert(not O.apply_cheat(world,"grant_essence",g.valid,11) and world.jungsu==11)
    assert(not O.apply_cheat(world,"floor_coins",g.valid,5001) and world.coins==10)
    assert(O.apply_cheat(world,"floor_coins",g.valid,500) and world.coins==500)
    local ok,msg,changed=O.apply_cheat(world,"floor_coins",g.valid,100)
    assert(ok and not changed and world.coins==500,"floor lowered a resource")
    local checks=0
    assert(not O.apply_cheat(world,"floor_coins",function() checks=checks+1;return checks==1 end,900))
    assert(world.coins==500,"guard loss permitted write")
    world.jungsu=nil
    assert(not O.apply_cheat(world,"grant_essence",g.valid,1))
    world.battlefield={wave={id=1,active=false},mode="spin"}
    world.phase="battle";world.battlefield.mode="battle";world.battlefield.wave.active=true
    world.battlefield.allies={{hp=1,maxHp=5},{hp=2,maxhp=6},{hp=0,maxHp=10},{hp=1,maxHp=9,dead=true}}
    local read=O.read(world)
    assert(read.allies.total==4 and read.allies.living==2 and read.allies.wounded==2)
    read.allies.units[1].hp=99
    assert(world.battlefield.allies[1].hp==1,"snapshot leaked a raw unit")
    assert(O.apply(world,"heal_allies",g.valid))
    local a=world.battlefield.allies
    assert(a[1].hp==5 and a[2].hp==6 and a[3].hp==0 and a[4].hp==1)
    assert(not O.apply(world,"heal_allies",g.valid))
    identity="stock"
    assert(not g.valid() and not O.apply(world,"heal_allies",g.valid))
    return true
end
