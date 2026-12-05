"""Tests for tools/sync_mod.py against a fake project and a fake mod root.

Run: python3 tests/test_sync_mod.py  (non-zero exit on failure)
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "tools"))
import sync_mod  # noqa: E402

MAP = "common/media/maps/Springfield, Missouri/"
CRLF = b"-- crlf line\r\nlocal x = 1\r\n"

# fake source -> expected destinations
EXPECT = {
    "tools/KnoxMapSpawnSelectFix.lua": ["common/media/lua/client/KnoxMap/KnoxMapSpawnSelectFix.lua",
                                        "42/media/lua/client/KnoxMap/KnoxMapSpawnSelectFix.lua"],
    "tools/SpringfieldLootMaps.lua": ["common/media/lua/client/KnoxMap/SpringfieldLootMaps.lua",
                                      "42/media/lua/client/KnoxMap/SpringfieldLootMaps.lua"],
    "tools/SpringfieldWorldNames.lua": ["common/media/lua/client/KnoxMap/SpringfieldWorldNames.lua"],
    "tools/SpringfieldRVCompat.lua": ["common/media/lua/client/KnoxMap/SpringfieldRVCompat.lua"],
    "tools/SpringfieldSquare.lua": ["common/media/lua/server/KnoxMap/SpringfieldSquare.lua"],
    "tools/SpringfieldCheese.lua": ["common/media/lua/server/KnoxMap/SpringfieldCheese.lua"],
    "tools/SpringfieldLandmarks.lua": ["common/media/lua/server/KnoxMap/SpringfieldLandmarks.lua"],
    "tools/SpringfieldCars.lua": ["common/media/lua/shared/KnoxMap/SpringfieldCars.lua"],
    "tools/translate/EN/Sandbox.json": ["common/media/lua/shared/Translate/EN/Sandbox.json",
                                        "42/media/lua/shared/Translate/EN/Sandbox.json"],
    "tools/scripts/SpringfieldMaps.txt": ["42/media/scripts/SpringfieldMaps.txt"],
    "tools/sandbox-options.txt": ["42/media/sandbox-options.txt"],
    "tools/savebuffer/SpringfieldSave.jar": ["42/media/java/SpringfieldSave.jar"],
    "tools/spawns/map/spawn_nixa.lua": [MAP + "spawn_nixa.lua"],
    "tools/spawns/map/spawnregions.lua": [MAP + "spawnregions.lua"],
    "tools/spawns/server/Springfield, Missouri_spawnregions.lua": ["server/Springfield, Missouri_spawnregions.lua"],
    "assets/legends/map_bundle/42/media/lua/server/SpringfieldLegends/DressLegends.lua":
        ["42/media/lua/server/SpringfieldLegends/DressLegends.lua"],
    "assets/legends/map_bundle/common/media/models_X/legend.fbx": ["common/media/models_X/legend.fbx"],
}
BAKS = ["assets/legends/map_bundle/42/media/lua/server/SpringfieldLegends/DressLegends.lua.bak",
        "assets/legends/map_bundle/42/media/lua/shared/SpringfieldLegends/BodyLocation.lua.bak"]


def run(*argv, root):
    # Only temporary folders are used, so a copying run passes --force: the
    # "ProjectZomboid64.exe is running" refusal must not fail the test while the
    # game is open (it guards the real mod, which this never touches).
    argv = list(argv)
    if "--check" not in argv and "--force" not in argv:
        argv.append("--force")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = sync_mod.main(argv, root=root)
    return code, out.getvalue()


def files(base: Path) -> dict[str, bytes]:
    return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()}


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        proj = tmp / "proj"
        for i, rel in enumerate(list(EXPECT) + BAKS):
            path = proj / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            data = CRLF + f"-- {i}\n".encode() if rel.endswith(".lua") else bytes([0, 255, 13, 10, i])
            path.write_bytes(data)
        # tools/SpringfieldSide.lua etc. are deliberately absent: warnings, not crashes.

        # missing mod root: exit 2, nothing created
        absent = tmp / "nomod"
        code, _ = run("--mod-root", str(absent), root=proj)
        assert code == 2 and not absent.exists(), code
        # mod root without mod.info: exit 2, nothing written
        bare = tmp / "bare"
        bare.mkdir()
        code, _ = run("--mod-root", str(bare), root=proj)
        assert code == 2 and not any(bare.iterdir()), code
        # Build 42 layout: mod.info in 42/ is a mod folder (--check reports drift, exit 1)
        b42 = tmp / "b42"
        (b42 / "42").mkdir(parents=True)
        (b42 / "42" / "mod.info").write_bytes(b"name=Springfield\r\n")
        code, _ = run("--mod-root", str(b42), "--check", root=proj)
        assert code == 1, code

        mod = tmp / "mod"
        mod.mkdir()
        (mod / "mod.info").write_bytes(b"name=Springfield\r\n")
        keep = {
            "mod.info": b"name=Springfield\r\n",
            MAP + "objects.lua": b"objects",
            MAP + "map.info": b"title=Springfield, Missouri",
            "common/media/lua/server/KnoxMap/Other.lua": b"not ours",
        }
        for rel, data in keep.items():
            (mod / rel).parent.mkdir(parents=True, exist_ok=True)
            (mod / rel).write_bytes(data)

        # --check on a fresh mod: drift, exit 1, nothing written
        code, out = run("--mod-root", str(mod), "--check", root=proj)
        assert code == 1, (code, out)
        assert files(mod) == keep, "check wrote files"
        assert "missing  " + MAP + "spawn_nixa.lua" in out, out
        assert "WARN source missing, skipped: tools/SpringfieldSide.lua" in out, out

        # sync copies everything to the right places, byte for byte
        code, out = run("--mod-root", str(mod), root=proj)
        assert code == 0, (code, out)
        want = dict(keep)
        for src, dsts in EXPECT.items():
            for dst in dsts:
                want[dst] = (proj / src).read_bytes()
        assert files(mod) == want, sorted(set(files(mod)) ^ set(want))
        assert b"\r\n" in (mod / MAP / "spawn_nixa.lua").read_bytes()
        assert not any(".bak" in p for p in files(mod)), "bak copied"
        assert not any(".synctmp" in p for p in files(mod)), "temp left"
        n = sum(len(d) for d in EXPECT.values())
        assert out.count("copied  ") == n, out

        # second sync copies nothing; --check is clean
        code, out = run("--mod-root", str(mod), root=proj)
        assert code == 0 and "copied  " not in out, out
        code, out = run("--mod-root", str(mod), "--check", root=proj)
        assert code == 0 and "in sync" in out, out

        # one source changed: exactly that file is copied
        (proj / "tools/SpringfieldSquare.lua").write_bytes(b"-- edited\r\n")
        code, out = run("--mod-root", str(mod), "--check", root=proj)
        assert code == 1 and "differs  common/media/lua/server/KnoxMap/SpringfieldSquare.lua" in out, out
        code, out = run("--mod-root", str(mod), root=proj)
        assert code == 0 and out.count("copied  ") == 1, out
        assert "copied  common/media/lua/server/KnoxMap/SpringfieldSquare.lua" in out, out
        assert (mod / "common/media/lua/server/KnoxMap/SpringfieldSquare.lua").read_bytes() == b"-- edited\r\n"

        # files not in the manifest are untouched
        for rel, data in keep.items():
            assert (mod / rel).read_bytes() == data, rel

        # a failed replace is reported, its temp removed, the rest continue, exit non-zero
        (proj / "tools/SpringfieldCars.lua").write_bytes(b"-- cars v2\n")
        (proj / "tools/SpringfieldCheese.lua").write_bytes(b"-- cheese v2\n")
        real = sync_mod.os.replace

        def locked(a, b):
            if str(b).endswith("SpringfieldCars.lua"):
                raise PermissionError("locked")
            return real(a, b)
        sync_mod.os.replace = locked
        try:
            code, out = run("--mod-root", str(mod), root=proj)
        finally:
            sync_mod.os.replace = real
        assert code == 1 and "FAILED  common/media/lua/shared/KnoxMap/SpringfieldCars.lua" in out, out
        assert (mod / "common/media/lua/server/KnoxMap/SpringfieldCheese.lua").read_bytes() == b"-- cheese v2\n"
        assert not any(".synctmp" in p for p in files(mod)), "temp left after failure"

    print("test_sync_mod: all passed")
    return 0


def test_sync_mod():
    """pytest entry point (the script itself is main())."""
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
