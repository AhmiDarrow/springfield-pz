"""Copy the project's Lua, script and asset sources into the built Springfield mod.

The old install script that copied these files after a KnoxMap install is
deleted; test installs use tools/install_metro.ps1, which runs this into its
stage. This script is the one way to push source edits
(tools/*.lua, translations, scripts, spawn files, the Legends bundle) into it.
It copies only the files in MANIFEST below, never deletes anything, and never
touches map data, mod.info, texture packs or .tiles files.

Usage:
  python tools/sync_mod.py                 copy every file that differs or is missing
  python tools/sync_mod.py --check         list drift only; exit 1 if any, 0 if in sync
  python tools/sync_mod.py --mod-root PATH mod folder (default: %SPRINGFIELD_MOD%; on the
                                           metro map required to copy, and the game folders
                                           and the main checkout are refused; --check alone
                                           may still read the Workshop copy)
  python tools/sync_mod.py --force         copy even while ProjectZomboid64.exe runs

Exit codes: 0 done / in sync, 1 drift (--check) or a copy failed,
2 bad mod root, 3 game running.
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import subprocess
import sys
import tempfile
from pathlib import Path

MAP = "common/media/maps/Springfield, Missouri/"

# (source relative to the project root, destination relative to the mod root).
# A destination ending in "/" is a folder and keeps the source file name.
# A source with "*" is a glob; a source ending in "/**" is a whole tree copied
# with its relative paths under the destination folder.
MANIFEST = [
    ("tools/KnoxMapSpawnSelectFix.lua", "common/media/lua/client/KnoxMap/"),
    ("tools/KnoxMapSpawnSelectFix.lua", "42/media/lua/client/KnoxMap/"),
    ("tools/SpringfieldLootMaps.lua", "common/media/lua/client/KnoxMap/"),
    ("tools/SpringfieldLootMaps.lua", "42/media/lua/client/KnoxMap/"),
    ("tools/SpringfieldWorldNames.lua", "common/media/lua/client/KnoxMap/"),
    # shift_world.py: RV Interior compatibility
    ("tools/SpringfieldRVCompat.lua", "common/media/lua/client/KnoxMap/"),
    ("tools/SpringfieldPaperInspect.lua", "common/media/lua/client/KnoxMap/"),
    ("tools/SpringfieldSquare.lua", "common/media/lua/server/KnoxMap/"),
    ("tools/SpringfieldSide.lua", "common/media/lua/server/KnoxMap/"),
    ("tools/SpringfieldContainers.lua", "common/media/lua/server/KnoxMap/"),
    ("tools/SpringfieldTapes.lua", "common/media/lua/server/KnoxMap/"),
    ("tools/SpringfieldPapers.lua", "common/media/lua/server/KnoxMap/"),
    ("tools/SpringfieldLegends.lua", "common/media/lua/server/KnoxMap/"),
    # The dead below: zombies in the caves, one fill per room per save.
    ("tools/SpringfieldCaves.lua", "common/media/lua/server/KnoxMap/"),
    ("tools/SpringfieldRoomSeen.lua", "common/media/lua/shared/KnoxMap/"),  # MP relay for the two above
    ("tools/SpringfieldSaveBuffer.lua", "common/media/lua/server/KnoxMap/"),
    ("tools/SpringfieldPrintMedia.lua", "common/media/lua/shared/KnoxMap/"),
    # make_paper_art.py: photos, fliers, nameplate, lab form for the print media
    ("assets/papers/ship/*.png", "common/media/textures/printMedia/Springfield/"),
    ("tools/scripts/SpringfieldMaps.txt", "42/media/scripts/"),
    ("tools/sandbox-options.txt", "42/media/sandbox-options.txt"),
    ("tools/savebuffer/SpringfieldSave.jar", "42/media/java/SpringfieldSave.jar"),
    ("tools/spawns/map/*.lua", MAP),
    ("tools/spawns/server/Springfield, Missouri_spawnregions.lua", "server/"),
    ("assets/legends/map_bundle/**", ""),  # files named *.bak* are skipped
    # add_underground.py LUA_DST / write_side_files
    ("tools/SpringfieldCheese.lua", "common/media/lua/server/KnoxMap/"),
    # make_springfield_signs.py deploy()
    ("tools/SpringfieldLandmarks.lua", "common/media/lua/server/KnoxMap/"),
    ("tools/SpringfieldDisplays.lua", "common/media/lua/server/KnoxMap/"),
    # add_life.py deploy_cars
    ("tools/SpringfieldCars.lua", "common/media/lua/shared/KnoxMap/"),
    # Springfield's stops for Map to Map Bus; idle without that mod
    ("tools/SpringfieldBusStops.lua", "common/media/lua/shared/KnoxMap/"),
    # The land the game grows on the squares pack_ground.py leaves out: the map's biomes and no random
    # trails (the game runs it from the map's folder), and the game's blending off in this world.
    ("tools/WorldGenOverride.lua", MAP),
    ("tools/SpringfieldNoBlend.lua", "common/media/lua/shared/KnoxMap/"),
]

# Every language the game ships. tools/translate/<LANG>/*.json goes to common; Sandbox also to 42
# (present in the built mod). Keys missing from a language fall back to EN in game.
LANGS = ("AR", "CA", "CH", "CN", "CS", "DA", "DE", "EN", "ES", "ES_CL", "ES_MX", "FI", "FR", "HU",
         "ID", "IT", "JP", "KO", "NL", "NO", "PL", "PT", "PTBR", "RO", "RU", "STREW", "TH", "TR", "UA")
for _lang in LANGS:
    MANIFEST.append((f"tools/translate/{_lang}/*.json", f"common/media/lua/shared/Translate/{_lang}/"))
    MANIFEST.append((f"tools/translate/{_lang}/Sandbox.json", f"42/media/lua/shared/Translate/{_lang}/"))

# Generated or patched in place by other tools: never written here.
PROTECTED = ("*.lotheader", "*.lotpack", "chunkdata_*.bin", "worldmap*.xml*",
             "objects.lua", "spawnpoints.lua", "worldmap-annotations.lua",
             "map.info", "mod.info", "*.pack", "*.tiles")


def default_mod_root() -> Path:
    env = os.environ.get("SPRINGFIELD_MOD")
    if env:
        return Path(env)
    return Path.home() / "Zomboid" / "Workshop" / "SpringfieldMO" / "Contents" / "mods" / "SpringfieldMO"


def target(mod_root: Path | None, check: bool) -> Path:
    """The mod folder. --check only reads: --mod-root, else SPRINGFIELD_MOD, else the
    Workshop copy. A copy goes through tools/lots_target.py: --mod-root is guarded,
    else SPRINGFIELD_MOD (required on the metro map; game folders and the main
    checkout refused)."""
    if check:
        return mod_root or default_mod_root()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import lots_target
    return lots_target.guard(mod_root, "mod folder") if mod_root else lots_target.mod_dir()


def pz_running() -> bool:
    # A process that has exited but whose handle is still held stays in
    # tasklist with a few KB of memory. Only one holding real memory is the game.
    import csv
    import re as _re
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq ProjectZomboid64.exe", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, check=False,
    )
    for row in csv.reader((result.stdout or "").splitlines()):
        if len(row) >= 5 and row[0].lower().startswith("projectzomboid64"):
            kb = _re.sub(r"[^0-9]", "", row[4])
            if not kb or int(kb) > 1024:
                return True
    return False


def expand(root: Path) -> tuple[list[tuple[Path, str]], list[str]]:
    """Return ([(source path, destination relative to mod root)], warnings)."""
    pairs, warnings = [], []
    for src, dst in MANIFEST:
        if src.endswith("/**"):
            base = root / src[:-3]
            files = sorted(p for p in base.rglob("*") if p.is_file()) if base.is_dir() else []
            found = [(p, dst + p.relative_to(base).as_posix()) for p in files if ".bak" not in p.name]
        elif "*" in src:
            found = [(p, dst + p.name) for p in sorted(root.glob(src)) if p.is_file()]
        else:
            path = root / src
            found = [(path, dst + path.name if dst.endswith("/") else dst)] if path.is_file() else []
        if not found:
            warnings.append(f"WARN source missing, skipped: {src}")
        for path, rel in found:
            if any(fnmatch.fnmatch(Path(rel).name.lower(), pat) for pat in PROTECTED):
                warnings.append(f"WARN protected destination, skipped: {rel}")
            else:
                pairs.append((path, rel))
    return pairs, warnings


def copy_bytes(data: bytes, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dst.parent, prefix="." + dst.name + ".", suffix=".synctmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, dst)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy project sources into the built SpringfieldMO mod.")
    parser.add_argument("--check", action="store_true", help="list drift only; exit 1 if any")
    parser.add_argument("--mod-root", type=Path, default=None, help="mod folder (default: SPRINGFIELD_MOD or the Workshop copy)")
    parser.add_argument("--force", action="store_true", help="copy even while ProjectZomboid64.exe runs")
    args = parser.parse_args(argv)
    root = Path(root) if root else Path(__file__).resolve().parents[1]  # root= is for tests
    mod = target(args.mod_root, args.check)

    # Build 42 keeps mod.info in 42/ (common/ beside it); older builds at the root
    if not mod.is_dir() or not any((mod / sub / "mod.info").is_file() for sub in ("", "42")):
        print(f"REFUSED: {mod} is not the mod folder (missing folder or mod.info)")
        return 2
    if not args.check and not args.force and os.name == "nt" and pz_running():
        print("REFUSED: ProjectZomboid64.exe is running. Quit the game or pass --force.")
        return 3

    pairs, warnings = expand(root)
    for line in warnings:
        print(line)
    drift = copied = 0
    failed = []
    for src, rel in pairs:
        dst = mod / rel
        data = src.read_bytes()
        if dst.is_file() and dst.read_bytes() == data:
            continue
        drift += 1
        if args.check:
            print(f"{'differs' if dst.exists() else 'missing'}  {rel}")
            continue
        try:
            copy_bytes(data, dst)
        except OSError as exc:
            failed.append(rel)
            print(f"FAILED  {rel}: {exc}")
            continue
        copied += 1
        print(f"copied  {rel}")

    if args.check:
        print(f"{drift} of {len(pairs)} files out of sync in {mod}" if drift else f"in sync: {len(pairs)} files in {mod}")
        return 1 if drift else 0
    print(f"copied {copied}, failed {len(failed)}, unchanged {len(pairs) - drift} of {len(pairs)} files into {mod}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
