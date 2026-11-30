"""tools/build_square.py: the 1993 Park Central Square laid out from OSM, without touching lots."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import build_square as b  # noqa: E402
import make_square_props as sp  # noqa: E402

L = b.layout()


def objs(xy):
    return L["objects"].get(xy, [])


def test_halprin_layout_from_osm():
    c = L["counts"]
    assert 3800 < c["tiles"] < 4200, c
    assert c["trees"] >= 60 and c["water"] >= 140 and c["benches"] >= 20, c
    floors = set(L["floor"].values())
    assert {b.PLAZA, b.PAVING, b.CONCRETE, b.GRASS, b.WATER, b.PAD} <= floors


def test_fountain_on_the_east_side_with_ledges_in_the_water():
    xs = [x for x, _ in L["water"]]
    assert min(xs) > 51740, min(xs)          # east half of the Square, not the centre
    ledges = {xy for xy, o in L["objects"].items() if any(t in b.LEDGE.values() for t in o)}
    assert ledges and ledges <= L["water"]
    assert any(b.LEDGE["high"] in objs(xy) for xy in ledges)
    rails = [xy for xy, o in L["objects"].items() if b.RAIL_N in o or b.RAIL_W in o or b.RAIL_NW in o]
    assert len(rails) > 30


def test_basin_is_a_water_source():
    # blends_natural_02_0 is vanilla's river and pond water: water, waterAmount 9999, taintedWater.
    assert b.WATER == "blends_natural_02_0"
    assert all(L["floor"][xy] == b.WATER for xy in L["water"])
    assert "location_community_park_01_48".startswith(b.REPLACEABLE)


def test_pavilion_northwest_with_roof_and_posts():
    pav = L["pavilion"]
    assert pav and max(x for x, _ in pav) < 51725 and max(y for _, y in pav) < 47530
    assert all(objs(xy)[-1] in (b.POST, b.ROOF) for xy in pav)
    assert sum(b.POST in objs(xy) for xy in pav) >= 3


def test_flags_sculpture_marker_are_springfield_sprites():
    placed = [t for o in L["objects"].values() for t in o]
    for key in ("flag_us", "flag_mo", "flag_bare", "sculpture", "marker"):
        assert placed.count(sp.name(key)) == 1, key
    assert all(t.startswith(("floors_", "blends_", "fencing_01_10", "vegetation_", "lighting_outdoor_01_24",
                             "furniture_seating_outdoor_01_", sp.SHEET)) for t in placed)


def test_revolver_spot_is_dry_and_free():
    # tools/SpringfieldSide.lua drops the 1865 revolver here.
    assert L["floor"][(51762, 47548)] in (b.PAVING, b.PLAZA)
    assert not objs((51762, 47548))
