"""Every post tool resolves its target folders through tools/lots_target.py, and on
the metro map (tools/metro_region.json present) refuses with SPRINGFIELD_LOTS /
SPRINGFIELD_MOD unset, a game folder, or the main checkout.

Each tool case runs in a fresh interpreter with every SPRINGFIELD_* variable
removed and calls only that tool's target resolution (an attribute, a target()
function, or a main() whose first step is resolving the target), so nothing is
read from or written to any map. It must exit with a REFUSED SystemExit.

    py -3 -I -m pytest -q -p no:cacheprovider tests/test_lots_target.py
    py -3 -I tests/test_lots_target.py

The tool cases use the KnoxMap venv's Python when it exists (numpy, PIL and the
KnoxMap packages some tools import), else this interpreter.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
ALIFE = REPO / "assets" / "legends" / "alife_sites"
KNOX = TOOLS / "knoxmap" / "KnoxMap"
VENV_PY = KNOX / ".venv" / "Scripts" / "python.exe"
OLD_PROJECT = KNOX / "output" / "SpringfieldMO"
sys.path.insert(0, str(TOOLS))
import lots_target  # noqa: E402

# (module, expression evaluated with the module as m): the tool's target resolution.
CASES = [
    ("lots_target", "m.lots_dir()"),
    ("lots_target", "m.mod_dir()"),
    # p.LIVE: every lot tool built on polish_house_lots (restamp_city, restamp_lots,
    # build_mall, build_square, clear_orphans, drop_ghost_rooms, trim_room_overlaps,
    # town_stations, move_starts, add_rooms, curbs_sidewalks, cave tools ...)
    ("polish_house_lots", "m.LIVE"),
    ("restamp_city", "m.p.LIVE"),
    ("restamp_lots", "m.p.LIVE"),
    ("move_starts", "m.p.LIVE"),
    ("town_stations", "m.p.LIVE"),
    ("trim_room_overlaps", "m.p.LIVE"),
    ("drop_ghost_rooms", "m.p.LIVE"),
    ("clear_orphans", "m.p.LIVE"),
    ("pentagram", "m.p.LIVE"),
    ("pentagram", "m.houses()"),
    ("cave_squares", "m.main([])"),
    ("reopen_stairs", "m.p.LIVE"),
    ("restore_underground", "m.p.LIVE"),
    # add_underground.LOTS and its users
    ("add_underground", "m.LOTS"),
    ("add_underground", "m.annotation_targets()"),
    ("add_deep_leg", "m.ug.LOTS"),
    ("add_cave_links", "m.ug.LOTS"),
    ("census_headers", "None"),          # resolves on import (a read-only script)
    ("audit_cell", "None"),              # resolves on import (a read-only script)
    # --lots tools: main() resolves the default before any work
    ("fix_room_only_squares", "m.DEFAULT_LOTS"),
    ("fix_room_only_squares", "m.main(['--check'])"),
    ("add_missing_beds", "m.main(['--check'])"),
    ("drop_empty_rooms", "m.main(['--check'])"),
    ("fix_room_floors", "m.main(['--check'])"),
    ("fix_building_gaps", "m.main(['--check'])"),
    ("audit_ghost_rooms", "m.main([])"),
    ("audit_map", "m.main([])"),
    ("remap_sgf_shelves", "m.main(['--check'])"),
    # spawn, life and map-picture tools
    ("spawn_map_icons", "m.target()"),
    ("add_life", "m.targets()"),
    ("add_lake_resort", "m.main(['--write'])"),
    ("add_lake_resort", "m.main(['--check'])"),
    ("rural_life", "m.main(['--write'])"),
    ("rural_life", "m.main(['--check'])"),
    ("zombie_density", "m.main(['--write'])"),
    ("zombie_density", "m.main(['--check'])"),
    ("zombie_density", "m.main(['--restore'])"),
    ("fix_downtown_spawns", "m.target()"),
    ("write_town_spawns", "m.targets()"),
    # mod tools
    ("make_mall_signs", "m.MOD"),
    ("make_mall_signs", "m.main([])"),
    ("make_square_props", "m.main([])"),
    ("make_springfield_props", "m.main()"),
    ("make_springfield_signs", "m.main([])"),
    ("springfield_viewpoint_models", "m.install(None, None)"),
    ("sync_mod", "m.target(None, False)"),
    # A-Life sites
    ("gen_sites", "m.target()"),
    ("gen_sites", "m.main([])"),
    ("streets", "m.streets_path()"),
    ("verify_sites", "m.target()"),
    ("verify_sites", "m.main([])"),
    # the old stitched map's tools refuse outright on the metro map
    ("shift_world", "m.main()"),
    ("rebase_origin", "m.main()"),
    ("make_satellites", "m.main()"),
]

RUNNER = r"""
import importlib, sys
sys.path[:0] = [{tools!r}, {alife!r}]
m = importlib.import_module({mod!r})
result = {expr}
print("NOT REFUSED:", result)
sys.exit(0)
"""


def clean_env(**extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("SPRINGFIELD_")}
    env.update(extra)
    return env


def python() -> str:
    return str(VENV_PY) if VENV_PY.is_file() else sys.executable


def run_case(mod: str, expr: str, env: dict | None = None) -> tuple[int, str]:
    code = RUNNER.format(tools=str(TOOLS), alife=str(ALIFE), mod=mod, expr=expr)
    proc = subprocess.run([python(), "-I", "-c", code], cwd=str(REPO), env=env or clean_env(),
                          capture_output=True, text=True, timeout=300)
    return proc.returncode, (proc.stdout + proc.stderr)


def expect_refused(mod: str, expr: str, env: dict | None = None, why: str = "REFUSED") -> str:
    rc, out = run_case(mod, expr, env)
    last = out.strip().splitlines()[-1] if out.strip() else ""
    assert rc != 0 and why in out and "NOT REFUSED" not in out, f"{mod}: {expr}: rc={rc}\n{out[-1500:]}"
    return last


def test_metro_map_present():
    assert lots_target.is_metro(), "tools/metro_region.json is the metro map's switch"


def test_every_tool_refuses_without_env():
    failed = []
    for mod, expr in CASES:
        try:
            last = expect_refused(mod, expr)
            print(f"ok  {mod:28} {expr:40} {last[:90]}")
        except AssertionError as exc:
            failed.append(str(exc))
    assert not failed, "\n\n".join(failed)


def test_game_folders_and_main_checkout_refused_as_targets():
    steam = Path(r"D:\SteamLibrary") if os.name == "nt" else Path("/opt/SteamLibrary")
    program = Path(r"C:\Program Files (x86)\Steam") if os.name == "nt" else Path("/opt/Steam")
    bad = [
        Path.home() / "Zomboid" / "Workshop" / "SpringfieldMO" / "Contents" / "mods" / "SpringfieldMO",
        Path.home() / "Zomboid" / "mods" / "x",
        steam / "steamapps" / "workshop" / "content" / "108600" / "1",
        program / "steamapps" / "common" / "ProjectZomboid" / "media" / "maps" / "x",
        OLD_PROJECT,
        OLD_PROJECT / "lots",
    ]
    if os.name == "nt":
        # Any account's Zomboid folder, including an 8.3 short name. Not a real profile.
        bad += [Path(r"C:\Users\Public\Zomboid\mods\x"), Path(r"C:\Users\PUBLIC~1\Zomboid\x")]
    if not lots_target.running_from_main():
        # From a worktree the whole main checkout is read only; from the main
        # checkout it is the workspace (tests/test_main_workspace.py).
        main = lots_target.MAIN_CHECKOUT
        bad += [main / "output" / "work" / "Springfield, Missouri", main]
    for path in bad:
        for var, expr in (("SPRINGFIELD_LOTS", "m.lots_dir()"), ("SPRINGFIELD_MOD", "m.mod_dir()")):
            expect_refused("lots_target", expr, clean_env(**{var: str(path)}))
        # an explicit --lots / --mod-root is refused the same way
        expect_refused("fix_room_only_squares", f"m.main(['--check', '--lots', {str(path)!r}])")
        expect_refused("spawn_map_icons", f"m.target({str(path)!r})")
        expect_refused("sync_mod", f"m.target(__import__('pathlib').Path({str(path)!r}), False)")
    print(f"ok  {len(bad)} game / main-checkout folders refused as lots, mod and --lots targets")


def _volume_guid(drive: str = "C:\\") -> str | None:
    """\\\\?\\Volume{...}\\ of a drive, or None (Windows only)."""
    if os.name != "nt":
        return None
    import ctypes
    buf = ctypes.create_unicode_buffer(64)
    ok = ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(drive, buf, 64)
    return buf.value if ok else None


def test_guard_path_spellings():
    """Other spellings of the same folders: long-path and device prefixes, local
    admin shares, a volume GUID path, a junction. Calls only guard (in process)."""
    if os.name != "nt":
        return
    host = os.environ.get("COMPUTERNAME", "localhost")
    game = r"C:\Users\Public\Zomboid\Workshop\SpringfieldMO\x"
    # From the main checkout only the old map's project in it is read only, so
    # every spelling of the main checkout points into that project there.
    sub = "" if not lots_target.running_from_main() else r"\tools\knoxmap\KnoxMap\output\SpringfieldMO"
    main_root = str(lots_target.MAIN_CHECKOUT)
    main = main_root + sub + r"\output\x"
    drive = main_root[0] if len(main_root) > 1 and main_root[1] == ":" else "C"
    rest = main_root[2:].lstrip("\\") if drive != "C" or (len(main_root) > 1 and main_root[1] == ":") else main_root

    def unc(h: str, share: str | None = None) -> str:
        return "\\\\%s\\%s$\\%s%s\\output\\x" % (h, share or drive, rest, sub)

    bad = [
        "\\\\?\\" + game, "\\\\?\\" + main, "\\\\.\\" + main,
        r"\\?\UNC\localhost\C$\Users\Public\Zomboid\mods\x",
        r"\\localhost\C$\Users\Public\Zomboid\mods\x",
        unc("127.0.0.1"),
        unc("127.0.0.2", drive.lower()),
        unc(host),
        r"\\[::1]\C$\Users\Public\Zomboid\x",
        "//localhost/c$/Users/Public/Zomboid/mods/x",
        "//?/" + main_root.replace("\\", "/") + sub.replace("\\", "/") + "/output/x",
        r"C:\Users\PUBLIC~1\Zomboid\x",
    ]
    guid = _volume_guid()
    if guid:
        bad.append(guid + (rest + sub + r"\output\x").lstrip("\\"))
        bad.append(guid + r"Users\Public\Zomboid\x")
    # The junction's folder is never handed to rmtree (which could walk into the
    # main checkout through it): only os.rmdir, which removes the link itself.
    tmp = tempfile.mkdtemp(dir=REPO / "output")
    link = Path(tmp) / "junction"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(lots_target.MAIN_CHECKOUT)],
                          capture_output=True, text=True).returncode == 0
    try:
        if made:
            bad.append(str(link) + sub + r"\output\x")
        for p in bad:
            try:
                lots_target.guard(p)
            except SystemExit as exc:
                assert "REFUSED" in str(exc), exc
            else:
                raise AssertionError(f"guard accepted {p}")
        ok = [str(Path(tmp) / "lots"), "\\\\?\\" + str(Path(tmp) / "lots"),
              str(REPO / "output" / "metro" / "x")]
        for p in ok:
            lots_target.guard(p)
    finally:
        if made:
            os.rmdir(link)   # removes the junction only, never the target's content
        os.rmdir(tmp)
    print(f"ok  {len(bad)} other spellings of the game folders / main checkout refused "
          f"(volume GUID {'yes' if guid else 'n/a'}, junction {'yes' if made else 'n/a'})")


def test_worktree_target_accepted_and_side_copies_skipped():
    with tempfile.TemporaryDirectory(dir=REPO / "output") as tmp:
        env = clean_env(SPRINGFIELD_LOTS=tmp)
        rc, out = run_case("lots_target", "(m.lots_dir(), m.side_mod_dir())", env)
        assert rc == 0 and "NOT REFUSED" in out and "None)" in out, out
        rc, out = run_case("write_town_spawns", "m.targets()", env)
        assert rc == 0 and "None)" in out, out          # no SPRINGFIELD_MOD: no server copy
        rc, out = run_case("add_underground", "(m.LOTS, m.LUA_DST, m.annotation_targets())", env)
        assert rc == 0 and "None" in out and "SpringfieldMetro" not in out, out   # lots copy only
        env = clean_env(SPRINGFIELD_LOTS=tmp, SPRINGFIELD_MOD=tmp)
        rc, out = run_case("lots_target", "m.side_mod_dir()", env)
        assert rc == 0 and "NOT REFUSED" in out, out
    print("ok  worktree folders accepted; side copies skipped without SPRINGFIELD_MOD")


def test_annotation_targets_never_the_project_copy():
    with tempfile.TemporaryDirectory(dir=REPO / "output") as tmp:
        lots = Path(tmp) / "lots"
        mod = Path(tmp) / "mod"
        (mod / "common" / "media" / "maps" / "Springfield, Missouri").mkdir(parents=True)
        lots.mkdir()
        (lots / "worldmap-annotations.lua").write_text("return function(m)\nend\n")
        env = clean_env(SPRINGFIELD_LOTS=str(lots), SPRINGFIELD_MOD=str(mod))
        rc, out = run_case("make_springfield_signs", f"[str(q) for q in m.annotation_targets(__import__('pathlib').Path({str(mod)!r}))]", env)
        assert rc == 0 and repr(str(lots / "worldmap-annotations.lua")) in out and "SpringfieldMetro" not in out, out
        rc, out = run_case("add_underground", "[str(q) for q in m.annotation_targets()]", env)
        assert rc == 0 and repr(str(lots / "worldmap-annotations.lua")) in out and "SpringfieldMetro" not in out, out
    print("ok  live labels go to SPRINGFIELD_LOTS only, never the KnoxMap project copy")


def test_osm_areas_requires_metro_cache():
    import osm_areas
    real = lots_target.knox_project
    with tempfile.TemporaryDirectory() as tmp:
        lots_target.knox_project = lambda: Path(tmp) / "SpringfieldMetro"
        try:
            try:
                osm_areas.metro_sources()
            except SystemExit as exc:
                assert "REFUSED" in str(exc), exc
            else:
                raise AssertionError("osm_areas used something other than the SpringfieldMetro cache")
            own = Path(tmp) / "SpringfieldMetro" / "SpringfieldMetro_turned_osm.json.gz"
            own.parent.mkdir()
            own.write_bytes(b"")
            assert osm_areas.metro_sources() == [own]
        finally:
            lots_target.knox_project = real
    print("ok  osm_areas refuses without SpringfieldMetro's cache")


def main() -> int:
    test_metro_map_present()
    test_every_tool_refuses_without_env()
    test_game_folders_and_main_checkout_refused_as_targets()
    test_guard_path_spellings()
    test_worktree_target_accepted_and_side_copies_skipped()
    test_annotation_targets_never_the_project_copy()
    test_osm_areas_requires_metro_cache()
    print("test_lots_target: all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
