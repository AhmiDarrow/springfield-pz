"""Set up the "springfield" dedicated server from Zomboid/mods/default.txt, Springfield with Kentucky.
The server's mods folder holds links to the mods where they are installed, so server and game
read the same files. Run again after the mod list changes.

    py -3 tools/test_server/modmap.py modmap.json
    py -3 tools/test_server/setup_springfield.py modmap.json
    SERVER=springfield XMX=12g bash "$PZ_SERVER_ROOT/start-dedicated.sh"

PZ_SERVER_ROOT is the dedicated-server data folder (default C:/PZServerTest). The dedicated
server itself is Steam app 380870. Join at 127.0.0.1, port 16261. A map file a tool rewrites
is a new file: run this again before the next start, and delete the springfield save under
that data folder so squares already visited are read from the map again.
"""
import json
import os
import random
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(os.environ.get("PZ_SERVER_ROOT", "C:/PZServerTest"))
MODS = ROOT / "mods"
NAME = "springfield"

rows = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))

# 1. the mods folder: the copies of an earlier test move aside once, then one link per mod
old = ROOT / "mods.old-20261117"
if MODS.is_dir() and not old.exists() and (MODS / "SpringfieldMO" / "common").is_dir() and not os.path.islink(MODS / "SpringfieldMO") \
        and not (MODS / "SpringfieldMO").is_junction():
    MODS.rename(old)
#    Hard links file by file, not folder links: the game resolves a folder link to where it points and then
#    cannot find the file under the mods folder (AdvancedAnimator.buildChecksum: "couldn't find ...").
#    A file the game or a tool replaces afterwards is no longer the same file here: run this again.
MODS.mkdir(exist_ok=True)
for d in MODS.iterdir():
    if d.is_junction():
        os.rmdir(d)                                   # removes the link, never what it points at
    elif d.is_dir():
        shutil.rmtree(d)                              # hard links only: the mods themselves stay where they are
files = 0
for r in rows:
    src = Path(r["dir"])
    dst = MODS / src.name
    for folder, _, names in os.walk(src):
        out = dst / os.path.relpath(folder, src)
        out.mkdir(parents=True, exist_ok=True)
        for n in names:
            os.link(os.path.join(folder, n), out / n)
            files += 1
print(files, "files linked")

# 2. the settings: the earlier test server's, with the whole mod list and ids of its own
ini = (ROOT / "Server" / "mtmbmove.ini").read_text(encoding="utf-8")


def load_order(ids: list[str]) -> list[str]:
    """The owner's order, but CarEnterExitFix after damnlib. Both wrap ISEnterVehicle.start; with damnlib
    outermost it seats the player at once in a KI5 vehicle, and CarEnterExitFix's multiplayer isValid
    ("not in a vehicle yet") then cancels the action: nobody can get into a KI5 vehicle on a server."""
    if "CarEnterExitFix" in ids and "damnlib" in ids and ids.index("CarEnterExitFix") < ids.index("damnlib"):
        ids = [i for i in ids if i != "CarEnterExitFix"]
        ids.insert(ids.index("damnlib") + 1, "CarEnterExitFix")
    return ids


def setting(text: str, key: str, value: str) -> str:
    out, n = re.subn(rf"(?m)^{key}=.*$", lambda m: f"{key}={value}", text)
    assert n == 1, key
    return out


ini = setting(ini, "Mods", ";".join(load_order([r["id"] for r in rows])))
ini = setting(ini, "WorkshopItems", "")               # the mods come from the links, nothing to download
ini = setting(ini, "Map", "Springfield, Missouri;Muldraugh, KY")
ini = setting(ini, "SpawnPoint", "0,0,0")
ini = setting(ini, "PauseEmpty", "true")
ini = setting(ini, "Public", "false")
ini = setting(ini, "ResetID", str(random.randrange(10**6, 10**9)))
ini = setting(ini, "ServerPlayerID", str(random.randrange(10**6, 2**31 - 1)))
(ROOT / "Server" / f"{NAME}.ini").write_text(ini, encoding="utf-8")
(ROOT / "Server" / f"{NAME}_SandboxVars.lua").write_bytes((ROOT / "Server" / "mtmbmove_SandboxVars.lua").read_bytes())
(ROOT / "Server" / f"{NAME}_spawnregions.lua").write_text(
    "function SpawnRegions()\n\treturn {\n"
    '\t\t{ name = "Springfield, Missouri", file = "media/maps/Springfield, Missouri/spawnpoints.lua" },\n'
    '\t\t{ name = "Muldraugh, KY", file = "media/maps/Muldraugh, KY/spawnpoints.lua" },\n'
    '\t\t{ name = "West Point, KY", file = "media/maps/West Point, KY/spawnpoints.lua" },\n'
    '\t\t{ name = "Rosewood, KY", file = "media/maps/Rosewood, KY/spawnpoints.lua" },\n'
    '\t\t{ name = "Riverside, KY", file = "media/maps/Riverside, KY/spawnpoints.lua" },\n'
    "\t}\nend\n", encoding="utf-8")
print(len(rows), "mods linked;", f"Server/{NAME}.ini written; old copies in", old.name if old.exists() else "(none)")
