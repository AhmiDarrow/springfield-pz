"""tools/town_stations.py: every square inside a station's walls is in a room, and the
header rects are those squares (full post run 2026-11-22: the row and column the north
and west walls stand on had no room and no roof, 13 shells)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import town_stations as ts  # noqa: E402


@pytest.mark.parametrize("hi", (0, 1, 2))     # 0: a cell of bare ground still gets the roof's level
@pytest.mark.parametrize("kind", sorted(ts.STAMP))
def test_station_rooms_cover_the_inside(kind, hi):
    fn, w, h, _fore = ts.STAMP[kind]
    ox, oy = 20, 30
    header = {"rooms": [], "buildings": [], "hi": hi}
    squares, names = {}, []
    fn(squares, names, {}, header, ox, oy)
    ids = header["buildings"][0]
    covered = {}
    for ri in ids:
        for rx, ry, rw, rh in header["rooms"][ri]["rects"]:
            for x in range(rx, rx + rw):
                for y in range(ry, ry + rh):
                    assert (x, y) not in covered, "rooms overlap"
                    covered[(x, y)] = ri
    inside = {(ox + dx, oy + dy) for dx in range(w) for dy in range(h)}
    assert set(covered) == inside
    for (x, y), ri in covered.items():
        assert squares[(x, y, 0)][0] == ri          # the square carries its room
        assert (x, y, 1) in squares                 # and has a ceiling and roof
    assert header["hi"] >= 1


def test_roof_missing_roofs_a_station_stamped_without_one(tmp_path):
    """The build of 2026-11-22: a station in a cell of bare ground had no level 1 and no roof."""
    import polish_house_lots as p
    fn, w, h, _fore = ts.STAMP["fire"]
    header = {"version": 1, "names": [], "field_a": 8, "field_b": 8, "lo": 0, "hi": 0,
              "rooms": [], "buildings": [], "chunks": bytearray(1024)}
    squares = {}
    fn(squares, header["names"], {}, header, 20, 30)
    roofed = dict(squares)
    bare = {k: v for k, v in squares.items() if k[2] == 0}          # as the old stamp left it
    header["hi"] = 0
    (tmp_path / "5_6.lotheader").write_bytes(p.write_header(header))
    p.write_pack(tmp_path / "world_5_6.lotpack", 1, 0, 0, bare)
    assert ts.roof_missing(tmp_path, write=False) == 1
    assert p.read_header(tmp_path / "5_6.lotheader")["hi"] == 0      # a count changes nothing
    assert ts.roof_missing(tmp_path, write=True) == 1
    got_h = p.read_header(tmp_path / "5_6.lotheader")
    got = p.read_pack(tmp_path / "world_5_6.lotpack", got_h["lo"], got_h["hi"])
    got.pop("__version__")
    assert got_h["hi"] == 1 and got == roofed                        # the same squares the fixed stamp lays
    assert ts.roof_missing(tmp_path, write=True) == 0



def test_gas_targets_use_distinct_roadside_cells_and_are_idempotent(tmp_path, monkeypatch):
    p = ts.p
    cells = [(5, 6), (6, 6), (7, 6)]
    for cx, cy in cells:
        header = {"version": 1, "names": [ts.GRASS, ts.TARMAC], "field_a": 8, "field_b": 8,
                  "lo": 0, "hi": 0, "rooms": [], "buildings": [], "chunks": bytearray(1024)}
        squares = {(x, y, 0): [p.NONE_ROOM, int(y in (18, 19))]
                   for x in range(256) for y in range(256)}
        (tmp_path / f"{cx}_{cy}.lotheader").write_bytes(p.write_header(header))
        p.write_pack(tmp_path / f"world_{cx}_{cy}.lotpack", 1, 0, 0, squares)

    monkeypatch.setitem(vars(p), "LIVE", tmp_path)
    monkeypatch.setattr(p, "sat_rects", lambda: {})
    rect = (5, 6, 7, 6)
    monkeypatch.setattr(ts, "CITY_FUEL_DISTRICTS", {"Test District": rect})
    monkeypatch.setattr(ts, "HIGHWAY_STOPS", ())
    monkeypatch.setattr(sys, "argv", ["town_stations.py"])
    assert ts.main() == 0
    assert ts.town_services(rect)[1:] == (3, set(cells))
    for cx, cy in cells:
        assert ts.PUMP_BODY in p.read_header(tmp_path / f"{cx}_{cy}.lotheader")["names"]
    assert ts.main() == 0
    assert ts.town_services(rect)[1:] == (3, set(cells))



def test_highway_truck_stop_preserves_road_and_builds_six_pumps(tmp_path, monkeypatch):
    p = ts.p
    x, y = 52, 96
    header = {"version": 1, "names": [ts.GRASS, ts.TARMAC], "field_a": 8, "field_b": 8,
              "lo": 0, "hi": 0, "rooms": [], "buildings": [], "chunks": bytearray(1024)}
    road_y = y - ts.TRUCK_APRON - 1
    road = {(xx, road_y, 0): [p.NONE_ROOM, 1] for xx in range(256)}
    squares = {(xx, yy, 0): [p.NONE_ROOM, 0] for xx in range(256) for yy in range(256)}
    squares.update(road)
    head = tmp_path / "5_6.lotheader"
    pack = tmp_path / "world_5_6.lotpack"
    head.write_bytes(p.write_header(header))
    p.write_pack(pack, 1, 0, 0, squares)
    monkeypatch.setitem(vars(p), "LIVE", tmp_path)
    pos = (5 * 256 + x, 6 * 256 + y)

    assert ts.place_truck_stop("Highway", *pos, True)[0]
    assert ts.place_truck_stop("Highway", *pos, False)[0]
    built = (head.read_bytes(), pack.read_bytes())
    assert ts.place_truck_stop("Highway", *pos, False)[0]
    assert (head.read_bytes(), pack.read_bytes()) == built
    header = p.read_header(head)
    result = p.read_pack(pack, header["lo"], header["hi"])
    body = header["names"].index(ts.PUMP_BODY)
    assert sum(body in tiles[1:] for tile, tiles in result.items() if tile != "__version__") == 6
    assert all(result[tile] == before for tile, before in road.items())
    assert result[(x, y - 10, 0)] == [p.NONE_ROOM, 1]  # paved parking
    assert result[(x + ts.TRUCK_SHOP_X + 1, y + 1, 1)][1:]  # shop roof
