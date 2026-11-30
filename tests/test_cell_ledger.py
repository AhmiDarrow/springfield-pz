"""cell_ledger: post steps add to open ground; anything else needs a declaration or stops the run."""
from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cell_ledger as L  # noqa: E402
import polish_house_lots as p  # noqa: E402

NAMES = ["", "blends_natural_01_16", "walls_exterior_house_01_0", "floors_interior_carpet_01_0",
         "location_farm_01_0", "street_props_01_0"]
GRASS, WALL, CARPET, PROP, SIGN = 1, 2, 3, 4, 5
NONE = 0xFFFFFFFF


def _write(folder: Path, squares: dict, rooms=None, chunks=b"\0" * 1024):
    h = {"version": 1, "names": NAMES, "field_a": 0, "field_b": 0, "lo": 0, "hi": 0,
         "rooms": rooms if rooms is not None else [{"name": "kitchen", "z": 0, "rects": [(5, 5, 1, 1)], "objects": []}],
         "buildings": [[0]], "chunks": bytearray(chunks)}
    p.save_bytes(folder / "0_0.lotheader", p.write_header(h))
    p.write_pack(folder / "world_0_0.lotpack", 1, 0, 0, squares)


def _base():
    # grass at (1,1); the build's house: a wall at (4,5), its kitchen floor at (5,5)
    return {(1, 1, 0): [NONE, GRASS], (4, 5, 0): [NONE, GRASS, WALL], (5, 5, 0): [0, CARPET]}


def _setup(tmp: Path):
    lots = tmp / "lots"
    lots.mkdir()
    _write(lots, _base())
    led = L.Ledger(lots, tmp / "state")
    assert led.start() == 2
    return lots, led


def _bump(lots):  # the test writes faster than the clock: make the change visible
    for n in ("0_0.lotheader", "world_0_0.lotpack"):
        st = os.stat(lots / n)
        os.utime(lots / n, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))


def test_open_ground_is_anyones_then_its_owners(tmp_path):
    lots, led = _setup(tmp_path)
    sq = _base()
    sq[(1, 1, 0)] = [NONE, GRASS, PROP]                 # rural_life: a prop on grass
    _write(lots, sq); _bump(lots)
    assert led.check("rural_life", {}) == []
    sq[(1, 1, 0)] = [NONE, GRASS, SIGN]                 # street_life over rural_life's square
    _write(lots, sq); _bump(lots)
    assert led.check("street_life", {}) != []
    assert led.check("street_life", {"street_life": {"over": ("rural_life",)}}) == []


def test_the_builds_house_needs_a_site_declaration(tmp_path):
    lots, led = _setup(tmp_path)
    sq = _base()
    sq[(4, 5, 0)] = [NONE, GRASS]                       # a wall taken out
    _write(lots, sq); _bump(lots)
    assert any("(4, 5, 0)" in m for m in led.check("lake_sites", {}))
    assert led.check("build_mall", {"build_mall": {"site": True}}) == []


def test_room_removed_and_density_changed(tmp_path):
    lots, led = _setup(tmp_path)
    _write(lots, {(1, 1, 0): [NONE, GRASS], (4, 5, 0): [NONE, GRASS, WALL]}, rooms=[]); _bump(lots)
    assert any("removed or changed room kitchen" in m for m in led.check("rural_life", {}))
    (tmp_path / "b").mkdir()
    lots2, led2 = _setup(tmp_path / "b")
    _write(lots2, _base(), chunks=b"\1" * 1024); _bump(lots2)
    assert any("zombie density" in m for m in led2.check("street_life", {}))
    assert led2.check("zombie_density", {"zombie_density": {"density": True}}) == []


def test_unchanged_step_passes_and_seal_is_read_only(tmp_path):
    lots, led = _setup(tmp_path)
    assert led.check("check_room_floors", {}) == []
    assert led.seal() == 2
    assert not os.stat(lots / "0_0.lotheader").st_mode & stat.S_IWRITE
    for n in os.listdir(lots):                           # let pytest clean up
        os.chmod(lots / n, stat.S_IWRITE | stat.S_IREAD)
