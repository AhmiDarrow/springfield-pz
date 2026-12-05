"""fix_road_seams.py: a street's empty seam square gets the street floor, once; nothing else moves."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fix_road_seams as F  # noqa: E402
import polish_house_lots as p  # noqa: E402

ROAD, GRASS = "blends_street_01_96", "blends_natural_01_16"


def make(folder, cell, squares):
    names = [ROAD, GRASS]
    h = {"version": 1, "names": names, "field_a": 0, "field_b": 0, "lo": 0, "hi": 0,
         "rooms": [], "buildings": [], "chunks": bytearray(1024)}
    (folder / f"{cell}.lotheader").write_bytes(p.write_header(h))
    sq = {k: [F.OUTDOOR, names.index(t)] for k, t in squares.items()}
    p.write_pack(folder / f"world_{cell}.lotpack", 1, 0, 0, sq)


def test_fills_the_hole_and_only_it(tmp_path):
    # a street along y=10 from cell 0_0 into 1_0; 0_0's x=255 is empty (the hole),
    # y=20 has grass on both sides with an empty seam (left alone), y=30 is a dead end
    a = {(x, 10, 0): ROAD for x in range(240, 255)} | {(254, 20, 0): GRASS, (254, 30, 0): ROAD}
    b = {(x, 10, 0): ROAD for x in range(0, 20)} | {(1, 20, 0): GRASS}
    make(tmp_path, "0_0", a)
    make(tmp_path, "1_0", b)
    before_b = (tmp_path / "world_1_0.lotpack").read_bytes()
    F.main([str(tmp_path), "--write", "--backup", str(tmp_path / "bk"), "--jobs", "1"])
    h, sq = F.load(tmp_path, "0_0")
    assert h["names"][sq[(255, 10, 0)][1]] == ROAD
    assert (255, 20, 0) not in sq and (255, 30, 0) not in sq
    assert (tmp_path / "world_1_0.lotpack").read_bytes() == before_b
    assert (tmp_path / "bk" / "world_0_0.lotpack").is_file()
    again = tmp_path / "world_0_0.lotpack"
    data = again.read_bytes()
    F.main([str(tmp_path), "--write", "--backup", str(tmp_path / "bk2"), "--jobs", "1"])
    assert again.read_bytes() == data and not (tmp_path / "bk2").exists()


def test_two_square_gap_fills_both_sides(tmp_path):
    make(tmp_path, "0_0", {(x, 5, 0): ROAD for x in range(250, 255)})
    make(tmp_path, "1_0", {(x, 5, 0): ROAD for x in range(1, 6)})
    F.main([str(tmp_path), "--write", "--backup", str(tmp_path / "bk"), "--jobs", "1"])
    assert F.load(tmp_path, "0_0")[1][(255, 5, 0)][1] == 0
    assert F.load(tmp_path, "1_0")[1][(0, 5, 0)][1] == 0
