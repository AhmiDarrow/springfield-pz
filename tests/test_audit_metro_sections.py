"""tools/audit_metro_sections.py on small synthetic lot cells (written to a temp dir).

Needs the game's tile definitions (newtiledefinitions.tiles.txt) for wall properties;
skipped when they are not installed.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import polish_house_lots as p  # noqa: E402

pytestmark = pytest.mark.skipif(not p.TILES.exists(), reason="vanilla tile definitions not installed")

import audit_metro_sections as amc  # noqa: E402

NAMES = ["walls_exterior_house_01_0", "walls_exterior_house_01_1", "walls_exterior_house_01_2",
         "floors_interior_tilesandwood_01_0", "blends_street_01_0", "blends_natural_01_16"]
W, N, NW, FLOOR, ROAD, GRASS = range(6)


def write_cell(folder: Path, cx: int, cy: int, rooms, buildings, squares):
    header = {"version": 1, "names": NAMES, "field_a": 0, "field_b": 0, "lo": 0, "hi": 0,
              "rooms": rooms, "buildings": buildings, "chunks": bytearray(1024)}
    (folder / f"{cx}_{cy}.lotheader").write_bytes(p.write_header(header))
    p.write_pack(folder / f"world_{cx}_{cy}.lotpack", 1, 0, 0, squares)


def house(squares, room, x0, y0, w, h, sides="NSWE"):
    """Floor a w x h room at (x0, y0) and wall the given sides."""
    for x in range(x0, x0 + w):
        for y in range(y0, y0 + h):
            squares[(x, y, 0)] = [room, FLOOR]
    def add(x, y, t):
        v = squares.setdefault((x, y, 0), [amc.NONE, GRASS])
        v.append(t)
    if "N" in sides:
        for x in range(x0, x0 + w):
            add(x, y0, N)
    if "S" in sides:
        for x in range(x0, x0 + w):
            add(x, y0 + h, N)
    if "W" in sides:
        for y in range(y0, y0 + h):
            add(x0, y, W)
    if "E" in sides:
        for y in range(y0, y0 + h):
            add(x0 + w, y, W)


@pytest.fixture()
def lots(tmp_path):
    return tmp_path


def audit(folder, cx, cy):
    amc.init(str(folder), None)
    return amc.audit_cell((cx, cy, "full"))


def test_closed_house_is_clean(lots):
    sq = {}
    house(sq, 0, 10, 10, 10, 8)
    write_cell(lots, 5, 5, [{"name": "livingroom", "z": 0, "rects": [(10, 10, 10, 8)], "objects": []}], [[0]], sq)
    r = audit(lots, 5, 5)
    assert not r["defects"].get("shell")
    assert not r["defects"].get("verify")
    assert not r["defects"].get("no_floor")


def test_house_missing_a_side_is_a_shell(lots):
    sq = {}
    house(sq, 0, 10, 10, 10, 8, sides="NSW")          # the east side is gone
    write_cell(lots, 5, 5, [{"name": "livingroom", "z": 0, "rects": [(10, 10, 10, 8)], "objects": []}], [[0]], sq)
    shells = audit(lots, 5, 5)["defects"]["shell"]
    assert len(shells) == 1
    assert shells[0]["side"] == "E" and shells[0]["length"] == 8 and shells[0]["walled"] == 0


def test_overlap_dup_start_and_no_floor(lots):
    sq = {}
    house(sq, 0, 10, 10, 6, 6)
    rooms = [{"name": "bedroom", "z": 0, "rects": [(10, 10, 6, 6)], "objects": []},
             {"name": "shed", "z": 0, "rects": [(10, 10, 2, 2)], "objects": []},       # same start, overlaps
             {"name": "kitchen", "z": 0, "rects": [(100, 100, 4, 4)], "objects": []}]   # nothing under it
    write_cell(lots, 5, 5, rooms, [[0, 1], [2]], sq)
    d = audit(lots, 5, 5)["defects"]
    assert d["overlap"] and d["overlap"][0]["squares"] == 4
    assert d["dup_start"]
    assert [e["name"] for e in d["no_floor"]] == ["kitchen"]


def test_roomless_structure_merges_across_cells(lots):
    # A 30 x 20 walled floor with no room, split by the cell edge at x = 256.
    for cx, xs in ((5, range(236, 256)), (6, range(0, 10))):
        sq = {(x, y, 0): [amc.NONE, FLOOR] + ([N] if y == 50 else []) for x in xs for y in range(50, 70)}
        write_cell(lots, cx, 5, [], [], sq)
    amc.init(str(lots), None)
    rs = [amc.audit_cell((cx, 5, "full")) for cx in (5, 6)]
    big, largest = amc.merge_roomless(rs)
    assert largest == 600 and len(big) == 1 and big[0]["cells"] == 2


def test_floor_without_walls_is_not_a_building(lots):
    # Vanilla lays interior floor outdoors (stages, plazas): no wall, no roof, no defect.
    write_cell(lots, 5, 5, [], [], {(x, y, 0): [amc.NONE, FLOOR] for x in range(30) for y in range(30)})
    amc.init(str(lots), None)
    big, largest = amc.merge_roomless([amc.audit_cell((5, 5, "full"))])
    assert largest == 900 and not big


def test_road_seam(lots):
    # An east-west road in cell 5 meets its east edge on rows 40..52; cell 6 continues
    # only rows 40..42. A north-south road running along the edge (x 252..255, rows
    # 100..200) does not cross it and is not a break.
    sq = {(x, y, 0): [amc.NONE, ROAD] for x in range(200, 256) for y in range(40, 53)}
    sq.update({(x, y, 0): [amc.NONE, ROAD] for x in range(252, 256) for y in range(100, 200)})
    write_cell(lots, 5, 5, [], [], sq)
    write_cell(lots, 6, 5, [], [], {(x, y, 0): [amc.NONE, ROAD] for x in range(40) for y in range(40, 43)})
    amc.init(str(lots), None)
    inside = [amc.audit_cell((5, 5, "full"))]
    ring = [amc.audit_cell((6, 5, "edges"))]
    breaks, absent, _in_map = amc.road_seams((5, 5, 6, 6), inside, ring)
    assert len(breaks) == 1 and breaks[0]["span"] == [5 * 256 + 46, 5 * 256 + 52]
    assert not absent


def test_road_meeting_a_building_across_the_seam(lots):
    # The same road meets a building's west wall on cell 6's edge (a drive to a garage
    # door, or road paint a building took): no break. A wall on part of the run only is.
    sq = {(x, y, 0): [amc.NONE, ROAD] for x in range(200, 256) for y in range(40, 53)}
    write_cell(lots, 5, 5, [], [], sq)
    write_cell(lots, 6, 5, [], [], {(0, y, 0): [amc.NONE, GRASS, W] for y in range(40, 53)})
    write_cell(lots, 6, 6, [], [], {(0, y, 0): [amc.NONE, GRASS, W] for y in range(40, 46)})
    amc.init(str(lots), None)
    breaks, _absent, in_map = amc.road_seams(
        (5, 5, 6, 6), [amc.audit_cell((5, 5, "full"))], [amc.audit_cell((6, 5, "edges"))])
    assert not breaks and in_map and in_map[0]["at_building"]
    sq6 = {(x, y, 0): [amc.NONE, ROAD] for x in range(200, 256) for y in range(40, 53)}
    write_cell(lots, 5, 6, [], [], sq6)
    breaks, _absent, _in_map = amc.road_seams(
        (5, 6, 6, 7), [amc.audit_cell((5, 6, "full"))], [amc.audit_cell((6, 6, "edges"))])
    assert len(breaks) == 1


def test_grid_covers_region_once():
    box = (126, 134, 298, 279)
    secs = amc.grid(5, box)
    assert len(secs) == 25
    cells = set()
    for _, (x0, y0, x1, y1) in secs:
        part = {(x, y) for x in range(x0, x1) for y in range(y0, y1)}
        assert not part & cells
        cells |= part
    assert len(cells) == (298 - 126) * (279 - 134)


def test_building_on_road(lots):
    # House A stands on a street: road ground with its floor laid over it on 12 squares.
    # House B has a road blend drawn over its own floor (vanilla's concrete patches): not
    # road under it. House C is a gas station forecourt on road: exempt by room type.
    sq = {}
    house(sq, 0, 10, 10, 6, 6)
    for x in range(10, 16):
        for y in range(10, 12):
            sq[(x, y, 0)] = [0, ROAD, FLOOR] + sq[(x, y, 0)][2:]
    house(sq, 1, 40, 10, 6, 6)
    for x in range(40, 46):
        sq[(x, 10, 0)] = sq[(x, 10, 0)] + [ROAD]
    house(sq, 2, 70, 10, 6, 6)
    for x in range(70, 76):
        for y in range(10, 16):
            sq[(x, y, 0)] = [2, ROAD, FLOOR] + sq[(x, y, 0)][2:]
    rooms = [{"name": "livingroom", "z": 0, "rects": [(10, 10, 6, 6)], "objects": []},
             {"name": "kitchen", "z": 0, "rects": [(40, 10, 6, 6)], "objects": []},
             {"name": "gasstore", "z": 0, "rects": [(70, 10, 6, 6)], "objects": []}]
    write_cell(lots, 5, 5, rooms, [[0], [1], [2]], sq)
    r = audit(lots, 5, 5)
    by_b = {b["building"][2]: b for b in r["road_buildings"]}
    assert set(by_b) == {0}
    assert by_b[0]["squares_on_road"] == 12 and by_b[0]["wall_squares_on_road"] == 7     # north row 6, west 2, corner shared
    found = amc.road_defects([r], towns=False)
    assert len(found) == 1 and found[0]["found_by"] == ["lots"] and found[0]["cell"] == [5, 5]


def test_building_on_bitmap_road(lots, tmp_path):
    # KnoxMap lays the floor in place of the ground: only the bitmap still shows the road.
    import struct
    sq = {}
    house(sq, 0, 10, 10, 6, 6)
    write_cell(lots, 0, 0, [{"name": "livingroom", "z": 0, "rects": [(10, 10, 6, 6)], "objects": []}], [[0]], sq)
    w = h = 32
    stride = (w * 3 + 3) // 4 * 4
    rows = []
    for y in range(h):              # top-down; a carriageway on rows 12..14
        px = (150, 150, 150) if 12 <= y <= 14 else (117, 117, 47)
        rows.append(bytes([px[2], px[1], px[0]]) * w + b"\0" * (stride - w * 3))
    bmp = tmp_path / "ground.bmp"
    bmp.write_bytes(b"BM" + struct.pack("<IHHI", 54 + stride * h, 0, 0, 54)
                    + struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 24, 0, stride * h, 0, 0, 0, 0) + b"".join(rows))
    amc.init(str(lots), None, str(bmp), (0, 0))
    r = amc.audit_cell((0, 0, "full"))
    found = amc.road_defects([r], towns=False)
    assert len(found) == 1 and found[0]["bitmap_road_squares"] == 18 and found[0]["found_by"] == ["bitmap"]
    assert found[0]["squares_on_road"] == 0


def test_enclosed_holes():
    # A 10x10 level with a 4x4 opening in the middle (an atrium) and a notch open
    # to the outside on its east side: only the opening is a hole.
    U = {(x, y) for x in range(10) for y in range(10)}
    U -= {(x, y) for x in range(3, 7) for y in range(3, 7)}
    U -= {(9, 4), (9, 5), (8, 4), (8, 5)}
    holes = amc.enclosed_holes(U)
    assert holes == {(x, y) for x in range(3, 7) for y in range(3, 7)}
    assert amc.enclosed_holes(set()) == set()
