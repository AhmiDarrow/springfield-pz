"""tools/pack_ground.py: plain natural ground is left out, everything else stays byte for
byte, the biome map follows vanilla's grey levels, and the ledger lets the pack step
remove only plain squares (docs/MAP_SIZE_PLAN.md)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cell_ledger  # noqa: E402
import pack_ground as pg  # noqa: E402
import polish_house_lots as p  # noqa: E402

NAMES = ["blends_natural_01_16", "blends_grassoverlays_01_8", "e_americanholly_1_0",
         "blends_street_01_64", "walls_exterior_house_01_0", "floors_interior_tilesandwood_01_0",
         "blends_natural_02_0", "vegetation_farm_01_10"]
G, OV, TREE, ROAD, WALL, FLOOR, WATER, CROP = range(8)


def make_cell(folder: Path, stem="10_10"):
    sq = {}
    for x in range(256):
        for y in range(256):
            sq[(x, y, 0)] = [0xFFFFFFFF, G, OV]
    for y in range(256):
        sq[(100, y, 0)] = [0xFFFFFFFF, ROAD]                       # a road down x=100
    for x in range(20, 24):
        for y in range(20, 24):
            sq[(x, y, 0)] = [0, FLOOR]                               # a room 20..23
    sq[(20, 20, 0)].append(WALL)
    for x in range(0, 40):
        for y in range(200, 256):
            sq[(x, y, 0)] = [0xFFFFFFFF, WATER]                      # a pond
    for x in range(200, 256):
        for y in range(0, 64):
            sq[(x, y, 0)] = [0xFFFFFFFF, G, CROP]                    # a field
    for x in range(150, 190):
        for y in range(150, 190):
            if (x + y) % 3 == 0:
                sq[(x, y, 0)] = [0xFFFFFFFF, G, TREE]                # a wood, a third trees
    sq[(5, 5, 1)] = [0xFFFFFFFF, FLOOR]                              # upper levels stay
    h = {"version": 1, "names": NAMES, "field_a": 0, "field_b": 0, "lo": 0, "hi": 1,
         "rooms": [{"name": "kitchen", "z": 0, "rects": [(20, 20, 4, 4)], "objects": []}],
         "buildings": [[0]], "chunks": bytearray(1024)}
    p.save_bytes(folder / f"{stem}.lotheader", p.write_header(h))
    p.write_pack(folder / f"world_{stem}.lotpack", 1, 0, 1, sq)
    (folder / "maps").mkdir(exist_ok=True)
    return sq


def read(folder: Path, stem="10_10"):
    h = p.read_header(folder / f"{stem}.lotheader")
    sq = p.read_pack(folder / f"world_{stem}.lotpack", h["lo"], h["hi"])
    sq.pop("__version__")
    return sq


def test_pack_leaves_out_plain_ground_only(tmp_path):
    before = make_cell(tmp_path)
    r = pg.pack_cell({"lots": str(tmp_path), "stem": "10_10", "write": True, "mode": "squares"})
    after = read(tmp_path)
    assert r["dropped"] > 30000
    for k, v in after.items():
        assert before[k] == v                                        # kept squares unchanged
    for k in set(before) - set(after):
        assert k[2] == 0 and all(NAMES[i].startswith(cell_ledger.PLAIN) for i in before[k][1:])
        x, y, _ = k
        for n in ((x + 1, y, 0), (x - 1, y, 0), (x, y + 1, 0), (x, y - 1, 0)):   # never next to a building
            nb = before.get(n)
            assert not (nb and (nb[0] != 0xFFFFFFFF or any(NAMES[i].startswith(cell_ledger.STRUCTURE) for i in nb[1:]))), (k, n)
    assert (5, 5, 1) in after and (100, 7, 0) in after and (21, 21, 0) in after
    assert (101, 7, 0) not in after                                  # a road needs no ring
    assert (19, 20, 0) in after and (24, 21, 0) in after            # the house keeps its ring
    assert (60, 60, 0) not in after                                  # open grass goes
    assert pg.check_cell({"lots": str(tmp_path), "stem": "10_10", "mode": "squares"}) == []


def test_biome_map_levels(tmp_path):
    make_cell(tmp_path)
    pg.pack_cell({"lots": str(tmp_path), "stem": "10_10", "write": True, "mode": "squares"})
    im = Image.open(tmp_path / "maps" / "biomemap_10_10.png")
    assert im.mode == "P" and im.size == (256, 256)
    a = np.array(im)
    assert a[240, 4] == pg.WATER_PX                                  # pond
    assert a[20, 240] == pg.FARM_PX                                  # field
    assert a[170, 170] == 217                                        # a third trees: vanilla's densest (27.5%)
    assert a[60, 60] == 141                                          # open grass: farmland level
    assert im.getpalette()[3 * 141:3 * 141 + 3] == [141, 141, 141]


def test_chunks_mode_keeps_whole_chunks(tmp_path):
    make_cell(tmp_path)
    pg.pack_cell({"lots": str(tmp_path), "stem": "10_10", "write": True, "mode": "chunks"})
    after = read(tmp_path)
    assert (96, 7, 0) in after and (103, 7, 0) in after              # the road's chunk is whole
    assert (95, 7, 0) not in after
    assert (60, 60, 0) not in after


def test_rerun_skips_a_packed_cell(tmp_path):
    make_cell(tmp_path)
    r = pg.pack_cell({"lots": str(tmp_path), "stem": "10_10", "write": True, "mode": "squares"})
    again = pg.pack_cell({"lots": str(tmp_path), "stem": "10_10", "write": True, "mode": "squares", "sha": r["sha"]})
    assert again.get("skipped")


def test_ledger_lets_pack_remove_only_plain(tmp_path):
    lots, state = tmp_path / "lots", tmp_path / "state"
    lots.mkdir()
    make_cell(lots)
    led = cell_ledger.Ledger(lots, state)
    led.start()
    pg.pack_cell({"lots": str(lots), "stem": "10_10", "write": True, "mode": "squares"})
    assert led.check("pack_ground", {"pack_ground": {"pack": True}}, 1) == []
    # a road square removed by the pack step is refused
    h = p.read_header(lots / "10_10.lotheader")
    sq = p.read_pack(lots / "world_10_10.lotpack", 0, 1)
    v = sq.pop("__version__")
    del sq[(100, 7, 0)]
    p.write_pack(lots / "world_10_10.lotpack", v, 0, 1, sq)
    bad = led.check("pack_ground", {"pack_ground": {"pack": True}}, 1)
    assert bad and "(100, 7, 0)" in bad[0]
    assert json.loads((state / "files.json").read_text())                # record intact


def test_a_chunk_with_another_level_keeps_all_its_ground(tmp_path):
    """The game clears every other level of a chunk that has an empty ground square
    (WorldGenChunk.genRandomChunk: setMinMaxLevel(0, 0)): the roof went with the lawn."""
    import whole_chunks as wc
    make_cell(tmp_path)                                              # (5, 5, 1): a square over chunk 0, 0
    pg.pack_cell({"lots": str(tmp_path), "stem": "10_10", "write": True, "mode": "squares"})
    after = read(tmp_path)
    assert all((x, y, 0) in after for x in range(8) for y in range(8))
    assert (9, 9, 0) not in after                                    # the next chunk has no other level: packed
    assert wc.needs(after) == {}
    assert pg.check_cell({"lots": str(tmp_path), "stem": "10_10", "mode": "squares"}) == []
