"""Lua 5.1 (lupa) syntax check and mock test of the shipped A-Life patch.

    py -3 -I assets/legends/alife_sites/test_patch.py
"""
from pathlib import Path

from lupa import lua51

REPO = Path(__file__).resolve().parents[3]
PATCH = REPO / "assets" / "legends" / "map_bundle" / "42" / "media" / "lua" / "server" / "SpringfieldCompat" / "ALifeSpringfield.lua"

L = lua51.LuaRuntime(unpack_returned_tuples=True)
src = PATCH.read_text(encoding="utf-8")
ok, err = L.execute("local f,e=loadstring(...) return tostring(f~=nil), tostring(e)", src)
assert ok == "true", err
L.execute(r'''
log={} ; print=function(s) log[#log+1]=tostring(s) end
local handlers={}
Events={OnGameStart={Add=function(f) handlers.gs=f end},OnServerStarted={Add=function() end},OnInitGlobalModData={Add=function() end},OnTick={Add=function() end,Remove=function() end}}
getTimestampMs=function() return 0 end
getLotDirectories=function() return {size=function() return 1 end, get=function(self,i) return "Springfield, Missouri" end} end
getCell=function() return {getGridSquare=function() return {} end} end
getGameTime=function() return {getWorldAgeHours=function() return 2 end} end
require=function() end
ProjectALife={}
local slowFind=0
ProjectALife.VehicleArrivalSites={find=function() slowFind=slowFind+1 return nil,"orig" end, advance=function() return true,nil,"orig" end, road=function() return false end, hidden=function() return true end}
ProjectALife.VehicleArrivals={prepare=function(p,args) local s,w=ProjectALife.VehicleArrivalSites.find({players={{x=51740,y=47450}},bodies={},reserved={}},{x=51740,y=47450}) return s,w end, enabled=function() return true end, findSite=function() end, siteAdvance=function() end, presolveBegin=function() end}
ProjectALife.HeliNatural={metaLaunch=function() return true,"launched" end}
ProjectALife.HeliCombatServer={firstPassLaunch=function() return true end}
H=handlers
''')
L.execute(src.replace('\r\n', '\n'))
L.execute('H.gs()')
r = L.execute('''
local out={}
local site,why=ProjectALife.VehicleArrivals.prepare(nil,{})
out.downtown = site and (site.x..","..site.y.." route="..#site.route.." last="..tostring(site.route[#site.route].kind)) or tostring(why)
local s2,w2=ProjectALife.VehicleArrivalSites.find({players={{x=40602,y=42076}}},{x=40602,y=42076})
out.oldWillard = tostring(s2).." "..tostring(w2)
local d,s3=ProjectALife.VehicleArrivalSites.advance({scene={players={{x=51740,y=47543}}},target={x=51740,y=47543}})
out.advance = tostring(d).." "..(s3 and (s3.x..","..s3.y) or "nil")
out.corridorOn = tostring(ProjectALife.VehicleArrivalSites.road({},51714.5,47320))
out.corridorOff = tostring(ProjectALife.VehicleArrivalSites.road({},51760,47320))
out.meta = tostring((ProjectALife.HeliNatural.metaLaunch({},false)))
out.firstPass = tostring((ProjectALife.HeliCombatServer.firstPassLaunch({},"x",0)))
out.sites = tostring(#SpringfieldCompat.ALife.SITES)
return out
''')
res = {k: r[k] for k in r}
for k, v in res.items():
    print(f"{k:12} {v}")
assert "route=" in res["downtown"] and "dismount" in res["downtown"], res["downtown"]
assert res["oldWillard"].startswith("nil "), "a site within reach of the old Willard frame"
assert res["advance"].startswith("true ") and res["advance"] != "true nil"
assert res["corridorOn"] == "true" and res["corridorOff"] == "false"
print("patch ok")
