"""tools/whole_chunks.py: the chunks the game would clear are found by the game's own rule and
made whole from the ground as it was before packing; nothing that is there changes."""
from __future__ import annotations

import json
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import polish_house_lots as p  # noqa: E402
import whole_chunks as wc  # noqa: E402

NAMES = ["blends_natural_01_21", "floors_interior_tilesandwood_01_0", "roofs_02_3", "carpentry_02_56"]
NONE = 0xFFFFFFFF


def make(folder: Path) -> dict:
    sq = {}
    for x in range(8, 12):                    # a house in chunk 1, 1 with its roof one level up
        for y in range(8, 12):
            sq[(x, y, 0)] = [0, 1]
            sq[(x, y, 1)] = [NONE, 2]
    sq[(12, 8, 0)] = [NONE, 0]                # one kept square of lawn; the rest of the chunk was packed away
    for x in range(16, 24):                   # chunk 2, 1: stored whole, a roof over it
        for y in range(8, 16):
            sq[(x, y, 0)] = [NONE, 0]
    sq[(17, 9, 1)] = [NONE, 2]
    sq[(30, 30, 0)] = [NONE, 0]               # chunk 3, 3: ground only and part empty, the game's to grow
    sq[(40, 40, -1)] = [NONE, 3]              # chunk 5, 5: a cave square with nothing over it
    sq[(41, 40, 0)] = [NONE, 0]
    h = {"version": 1, "names": list(NAMES), "field_a": 0, "field_b": 0, "lo": -1, "hi": 1,
         "rooms": [{"name": "kitchen", "z": 0, "rects": [(8, 8, 4, 4)], "objects": []}],
         "buildings": [[0]], "chunks": bytearray(1024)}
    p.save_bytes(folder / "7_9.lotheader", p.write_header(h))
    p.write_pack(folder / "world_7_9.lotpack", 1, -1, 1, sq)
    return sq


def ground(folder: Path, squares: dict, names: list[str]) -> None:
    body = b"".join(struct.pack(f"<3B{len(t)}H", x, y, len(t), *t) for (x, y), t in squares.items())
    head = json.dumps({"names": names, "chunks": {}}).encode() + b"\n"
    (folder / "7_9.gnd").write_bytes(zlib.compress(head + body))


def read(folder: Path) -> tuple[dict, dict]:
    h = p.read_header(folder / "7_9.lotheader")
    sq = p.read_pack(folder / "world_7_9.lotpack", h["lo"], h["hi"])
    sq.pop("__version__")
    return h, sq


def test_needs_is_the_games_rule(tmp_path):
    need = wc.needs(make(tmp_path))
    assert set(need) == {(1, 1), (5, 5)}                  # not the whole one, not the ground-only one
    assert len(need[(1, 1)]) == 64 - 17
    assert (40, 40) not in need[(5, 5)] and len(need[(5, 5)]) == 64 - 2    # a square over a cave square is not empty


def test_write_makes_them_whole(tmp_path):
    lots, gnd = tmp_path / "lots", tmp_path / "gnd"
    lots.mkdir(), gnd.mkdir()
    before = make(lots)
    assert wc.main([str(lots), "--jobs", "1"]) == 1
    # the export: chunk 1, 1 as it was, lawn with a tree here and there; chunk 5, 5 is not in it
    old = {(x, y): ([0, 1] if (x + y) % 5 == 0 else [0]) for x in range(8, 16) for y in range(8, 16)}
    ground(gnd, old, ["blends_natural_01_16", "e_americanholly_1_0"])
    assert wc.main([str(lots), "--write", "--ground", str(gnd), "--jobs", "1"]) == 0
    h, after = read(lots)
    for k, v in before.items():
        assert after[k] == v                                # every square that was there, as it was
    assert h["names"][:len(NAMES)] == NAMES                 # old indexes keep their meaning
    assert [h["names"][i] for i in after[(13, 9, 0)][1:]] == ["blends_natural_01_16"]
    assert [h["names"][i] for i in after[(13, 12, 0)][1:]] == ["blends_natural_01_16", "e_americanholly_1_0"]
    assert h["names"][after[(44, 44, 0)][1]] in wc.GRASS    # no export for the cave's chunk: plain grass
    assert (40, 40, 0) not in after and (31, 31, 0) not in after
    assert wc.needs(after) == {}
    assert wc.main([str(lots), "--jobs", "1"]) == 0
    assert not list(lots.glob("*.new"))


def test_ground_above_a_cave_is_put_back_where_it_was(tmp_path):
    lots, gnd = tmp_path / "lots", tmp_path / "gnd"
    lots.mkdir(), gnd.mkdir()
    sq = {(x, y, 0): [NONE, 0] for x in range(40, 48) for y in range(40, 48)}   # chunk 5, 5, whole
    for x in (41, 42, 43):
        sq[(x, 41, -1)] = [NONE, 3]           # a cave under three squares of the yard
        del sq[(x, 41, 0)]                    # and the packing left their plain ground out
    h = {"version": 1, "names": list(NAMES), "field_a": 0, "field_b": 0, "lo": -1, "hi": 0,
         "rooms": [], "buildings": [], "chunks": bytearray(1024)}
    p.save_bytes(lots / "7_9.lotheader", p.write_header(h))
    p.write_pack(lots / "world_7_9.lotpack", 1, -1, 0, sq)
    assert wc.needs(sq) == {} and wc.open_above(sq) == [(41, 41), (42, 41), (43, 41)]
    assert wc.main([str(lots), "--jobs", "1"]) == 0         # without the export nobody can tell a hole from a shaft
    ground(gnd, {(41, 41): [0], (42, 41): [0, 1]}, ["blends_natural_01_16", "e_americanholly_1_0"])
    assert wc.main([str(lots), "--ground", str(gnd), "--jobs", "1"]) == 1
    assert wc.main([str(lots), "--write", "--ground", str(gnd), "--jobs", "1"]) == 0
    h, after = read(lots)
    assert [h["names"][i] for i in after[(41, 41, 0)][1:]] == ["blends_natural_01_16"]
    assert [h["names"][i] for i in after[(42, 41, 0)][1:]] == ["blends_natural_01_16", "e_americanholly_1_0"]
    assert (43, 41, 0) not in after                         # open before packing too: it stays open
    assert all(after[k] == v for k, v in sq.items())
    assert wc.main([str(lots), "--ground", str(gnd), "--jobs", "1"]) == 0
