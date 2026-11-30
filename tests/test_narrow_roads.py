"""tools/narrow_roads.py: a town's roads lose a strip on each side, by the town's scale; nothing parts
road from road; driveways, yards, bridges and parking stalls stay; the strip becomes grass."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import narrow_roads as nr  # noqa: E402
import polish_house_lots as p  # noqa: E402

HALF = 0.5


def pieces(mask: np.ndarray) -> int:
    """Connected pieces, 8 ways."""
    seen = np.zeros(mask.shape, bool)
    n = 0
    for y, x in zip(*np.nonzero(mask)):
        if seen[y, x]:
            continue
        n += 1
        stack = [(int(y), int(x))]
        seen[y, x] = True
        while stack:
            cy, cx = stack.pop()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < mask.shape[0] and 0 <= nx < mask.shape[1] and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
    return n


def left(road: np.ndarray, scale: float) -> np.ndarray:
    return road & ~nr.rejoin(road, nr.cut_mask(road, np.full(road.shape, scale)))


def test_a_town_street_loses_a_square_each_side():
    road = np.zeros((60, 60), bool)
    road[20:26, :] = True                                   # 6 wide
    road[40:48, :] = True                                   # 8 wide
    road[:, 5:10] = True                                    # 5 wide: already as narrow as a town street gets
    after = left(road, HALF)
    assert after[:, 30].nonzero()[0].tolist() == [21, 22, 23, 24] + [41, 42, 43, 44, 45, 46]
    assert after[30, :].nonzero()[0].tolist() == [5, 6, 7, 8, 9]
    assert pieces(after) == 1


def test_off_the_towns_nothing_changes():
    road = np.zeros((40, 40), bool)
    road[10:18, :] = True
    assert (left(road, 1.0) == road).all()


def test_a_side_road_stays_joined():
    road = np.zeros((60, 60), bool)
    road[20:32, :] = True                                   # 12 wide: 2 off each side
    road[:20, 30:34] = True                                 # a 4-wide side road meets it
    road[32:, 10:13] = True                                 # and a 3-wide drive
    after = left(road, HALF)
    assert after[:, 50].nonzero()[0].tolist() == list(range(22, 30))
    assert pieces(after) == 1
    assert after[20:22, 30:34].all() and after[30:32, 10:13].all()      # their mouths cross the freed strip


def test_yards_and_diagonals():
    yard = np.zeros((80, 80), bool)
    yard[10:50, 10:50] = True                               # 40 across: not a road
    assert (left(yard, HALF) == yard).all()
    diag = np.zeros((80, 80), bool)
    for i in range(80):
        diag[i, max(0, i - 4):min(80, i + 5)] = True        # a band on the diagonal, 9 squares east-west
    after = left(diag, HALF)
    assert pieces(after) == 1
    assert 0 < after[40].sum() < diag[40].sum()


def cell(folder: Path, squares: dict, names: list[str]) -> None:
    h = {"version": 1, "names": names, "field_a": 0, "field_b": 0, "lo": 0, "hi": 0,
         "rooms": [], "buildings": [], "chunks": bytearray(1024)}
    p.save_bytes(folder / "5_6.lotheader", p.write_header(h))
    p.write_pack(folder / "world_5_6.lotpack", 1, 0, 0, squares)


def test_cell_is_rewritten(tmp_path, monkeypatch):
    names = ["blends_natural_01_37", "blends_street_01_64", "street_trafficlines_01_2", "blends_street_01_101",
             "street_curbs_01_41", "blends_natural_01_40", "blends_natural_02_0", "trash_01_9"]
    G, R, LINE_N, SLAB, KERB, EDGE, WATER, TRASH = range(8)
    NONE = nr.NONE
    sq = {(x, y, 0): [NONE, G] for x in range(256) for y in range(256)}
    for x in range(256):
        for y in range(100, 106):                           # a road 6 wide, east-west
            sq[(x, y, 0)] = [NONE, R]
        sq[(x, 100, 0)] = [NONE, R, EDGE, LINE_N] + ([TRASH] if x == 50 else [])   # its north edge: grass edge, edge line
        sq[(x, 99, 0)] = [NONE, SLAB, KERB]                 # the pavement along it, kerb to the road
    for x in range(200, 210):                               # a pond across it: the bridge keeps its width
        for y in range(90, 116):
            if not 100 <= y < 106:
                sq[(x, y, 0)] = [NONE, WATER]
    cell(tmp_path, sq, names)
    (tmp_path / "objects.lua").write_text(
        'objects = {\n  { name = "", type = "ParkingStall", x = 1400, y = 1639, z = 0, width = 6, height = 3 }\n}\n',
        encoding="utf-8")                                   # stalls on the road's south edge at x 120..125
    monkeypatch.setattr(nr, "scale_grid", lambda cx, cy: np.full((256 + 2 * nr.HALO,) * 2, HALF))
    assert nr.main([str(tmp_path), "--jobs", "1"]) == 1     # a count changes nothing
    assert nr.main([str(tmp_path), "--write", "--backup", str(tmp_path / "bk"), "--jobs", "1"]) == 0
    h = p.read_header(tmp_path / "5_6.lotheader")
    after = p.read_pack(tmp_path / "world_5_6.lotpack", 0, 0)
    after.pop("__version__")
    name = lambda k: [h["names"][i] for i in after[k][1:]]
    assert name((30, 100, 0)) == ["blends_natural_01_" + name((30, 100, 0))[0].rsplit("_", 1)[1]]   # grass now
    assert name((30, 100, 0))[0] in {f"blends_natural_01_{i}" for i in nr.GRASS[32]}                # the shade beside it
    assert name((30, 105, 0))[0].startswith("blends_natural_01_")
    assert name((30, 101, 0)) == ["blends_street_01_64", "street_trafficlines_01_2"]                # the edge line moved in
    assert name((30, 102, 0)) == ["blends_street_01_64"] and name((30, 104, 0)) == ["blends_street_01_64"]
    assert name((30, 99, 0)) == ["blends_street_01_101"]                                            # no kerb to grass
    assert name((50, 100, 0))[1:] == ["trash_01_9"]                                                 # what is not the street's stays
    assert name((204, 100, 0))[0] == "blends_street_01_64" and name((204, 105, 0))[0] == "blends_street_01_64"   # the bridge
    assert name((204, 99, 0)) == ["blends_natural_02_0"]
    assert name((122, 105, 0))[0] == "blends_street_01_64"                                          # under a parking stall
    assert len(after) == len(sq)
    assert (tmp_path / "bk" / "world_5_6.lotpack").is_file() and not (tmp_path / "bk" / "plans").exists()
    # one run per map: the cut is a share of the width as it is, so the tool leaves its mark and stops there
    assert (tmp_path / nr.MARKER).is_file()
    before = (tmp_path / "world_5_6.lotpack").read_bytes()
    assert nr.main([str(tmp_path), "--write", "--backup", str(tmp_path / "bk2"), "--jobs", "1"]) == 0
    assert (tmp_path / "world_5_6.lotpack").read_bytes() == before and not (tmp_path / "bk2").exists()
