"""tools/short_lights.py: a street light's head lying on the ground goes, and so does a whole light that
stands on a carriageway; a whole light on the verge or in a car park stays, and so does everything else."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import polish_house_lots as p  # noqa: E402
import short_lights as sl  # noqa: E402

NAMES = ["blends_natural_01_21", "blends_street_01_64", "lighting_outdoor_01_16", "lighting_outdoor_01_9",
         "trash_01_9", "lighting_outdoor_01_24"]
G, R, POLE, HEAD, TRASH, PORCH = range(6)
NONE = 0xFFFFFFFF


def make(folder: Path) -> dict:
    sq = {(x, y, 0): [NONE, G] for x in range(256) for y in range(256)}
    for x in range(256):
        for y in range(100, 106):                         # a road 6 wide
            sq[(x, y, 0)] = [NONE, R]
    for x in range(150, 190):
        for y in range(150, 190):                         # a car park 40 across
            sq[(x, y, 0)] = [NONE, R]
    sq[(20, 98, 0)] = [NONE, G, HEAD]                     # KnoxMap's lamp: the head alone, on the verge
    sq[(40, 98, 0)] = [NONE, G, TRASH, HEAD]              # another, with litter on its square
    sq[(60, 101, 0)] = [NONE, R, HEAD]                    # and one on the tarmac
    for x, y in ((80, 98), (100, 102), (170, 170)):       # whole lights: verge, carriageway, car park
        sq[(x, y, 0)] = [NONE, sq[(x, y, 0)][1], POLE]
        sq[(x, y, 1)] = [NONE, HEAD]
    sq[(120, 98, 0)] = [NONE, G, PORCH]                   # a wall lamp is not a street light's head
    h = {"version": 1, "names": list(NAMES), "field_a": 0, "field_b": 0, "lo": 0, "hi": 1,
         "rooms": [], "buildings": [], "chunks": bytearray(1024)}
    p.save_bytes(folder / "5_6.lotheader", p.write_header(h))
    p.write_pack(folder / "world_5_6.lotpack", 1, 0, 1, sq)
    return sq


def test_heads_off_the_ground_and_lights_off_the_road(tmp_path):
    before = make(tmp_path)
    assert sl.main([str(tmp_path), "--jobs", "1"]) == 1   # a count changes nothing
    assert sl.main([str(tmp_path), "--write", "--jobs", "1"]) == 2
    assert sl.main([str(tmp_path), "--write", "--backup", str(tmp_path / "bk"), "--jobs", "1"]) == 0
    after = p.read_pack(tmp_path / "world_5_6.lotpack", 0, 1)
    after.pop("__version__")
    assert after[(20, 98, 0)] == [NONE, G] and after[(40, 98, 0)] == [NONE, G, TRASH] and after[(60, 101, 0)] == [NONE, R]
    assert after[(80, 98, 0)] == [NONE, G, POLE] and after[(80, 98, 1)] == [NONE, HEAD]         # on the verge: stays
    assert after[(170, 170, 0)] == [NONE, R, POLE] and after[(170, 170, 1)] == [NONE, HEAD]     # in the car park: stays
    assert after[(100, 102, 0)] == [NONE, R] and len(after.get((100, 102, 1)) or ()) <= 1       # on the road: gone
    changed = {(20, 98, 0), (40, 98, 0), (60, 101, 0), (100, 102, 0), (100, 102, 1)}
    assert all(after[k] == v for k, v in before.items() if k not in changed)
    assert (tmp_path / "bk" / "world_5_6.lotpack").is_file()
    assert sl.main([str(tmp_path), "--jobs", "1"]) == 0
