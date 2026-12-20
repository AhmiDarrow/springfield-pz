import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import polish_house_lots as lots
import repair_metro as repair


def test_custom_cave_structure():
    for slot in (0, 1, 2, 20, 21):
        assert repair.metro.classify(f"cave_sgf_01_{slot}")[1]
    for slot, bits in [(3, 2), (4, 1), (5, 3), (16, 2), (17, 1), (18, 3)]:
        assert repair.metro.classify(f"cave_sgf_01_{slot}")[0] == bits


def test_no_furniture_in_choke_point():
    a, b, c = (1, 1), (2, 1), (3, 1)
    links = {a: {b}, b: {a, c}, c: {b}}
    assert repair.connected({a, b, c}, links)
    assert not repair.connected({a, c}, links)


def test_repair_and_sparse_round_trip(tmp_path):
    h = {
        "version": 1,
        "field_a": 0,
        "field_b": 0,
        "lo": -1,
        "hi": 0,
        "names": ["floors_interior_tilesandwood_01_1"],
        "rooms": [{"name": "hall", "z": 0, "rects": [(7, 7, 2, 1)], "objects": []}],
        "buildings": [[0]],
        "chunks": bytes(1024),
    }
    name = "0_0"
    (tmp_path / "0_0.lotheader").write_bytes(lots.write_header(h))
    data = {
        (7, 7, 0): [14, 0],
        (8, 7, 0): [0, 0],
        (14, 7, -1): [7, 0],
        (240, 240, 0): [lots.NONE_ROOM, 0],
    }
    lots.write_pack(tmp_path / "world_0_0.lotpack", 1, -1, 0, data)
    w = repair.World(tmp_path, tmp_path)
    repair.references(w, name)
    assert w.read(7, 7, 0)[0] == 0
    assert w.read(14, 7, -1)[0] == lots.NONE_ROOM
    c = w.cell(name)
    for xyz, (room, tiles) in w.changes[name].items():
        c.set(*xyz, room, tiles)
    c.set(8, 7, 1, lots.NONE_ROOM, ["ceilings_01_0"])
    out = tmp_path / "new"
    out.mkdir()
    c.save(out)
    result = lots.read_pack(out / "world_0_0.lotpack", -1, 1)
    assert result[(7, 7, 0)] == [0, 0]
    assert result[(240, 240, 0)] == [lots.NONE_ROOM, 0]
    assert result[(8, 7, 1)] == [lots.NONE_ROOM, 1]
    assert result[(14, 7, -1)] == [lots.NONE_ROOM, 0]
