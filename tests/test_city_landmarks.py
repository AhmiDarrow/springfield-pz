import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import city_landmarks as city


def empty_cell():
    c = city.Cell.__new__(city.Cell)
    c.x = c.y = 0
    c.names, c.ids, c.s = [], {}, {}
    c.added, c.reserved, c.count = set(), set(), Counter()
    c.h = {"hi": 0, "rooms": [], "buildings": []}
    return c


@pytest.mark.parametrize("spec", city.SHOPS.values())
def test_clear_double_doors_and_complete_roof(spec):
    c = empty_cell()
    city.building(c, 20, 20, spec)
    sign, room, w, h, _, _ = spec
    assert c.h["rooms"][0]["rects"] == [(20, 20, w, h)]
    assert c.h["rooms"][0]["name"] == room
    assert c.count[sign] == 2
    assert all(c.tiles(20 + i, 20 + j, 1) for i in range(w) for j in range(h))
    for i, door in enumerate(city.GLASS, w // 2):
        for j in (0, h):
            assert c.tiles(20 + i, 20 + j)[-2:] == list(door)
        for j in range(1, h):
            assert c.empty(20 + i, 20 + j)
    with pytest.raises(ValueError, match="occupied"):
        city.building(c, 20, 20, spec)


def test_group_keeps_door_approach_clear():
    c = empty_cell()
    c.add(20, 20, city.GLASS[0][-1])
    c.add(21, 21, city.MALL)
    c.add(22, 21, city.MALL)
    assert not c.group([(21, 21, "bread"), (22, 21, "till")])
    assert c.tiles(22, 21) == [city.MALL]


def test_retail_routes():
    safe = city.mall_interiors.preserves_paths
    corridor = {(x, 0) for x in range(7)}
    assert not safe(corridor, (3, 0))
    assert safe(corridor | {(x, 1) for x in range(7)}, (3, 0))


@pytest.mark.parametrize("z", (0, 2))
@pytest.mark.parametrize("theme", city.mall_merch.THEMES)
def test_merchandise_keeps_entrance_and_paths(theme, z):
    c = empty_cell()
    r = {"rects": [(0, 0, 20, 16)], "z": z}
    for x in range(20):
        for y in range(16):
            c.add(x, y, city.town.FLOOR, z)
            c.add(x, y, "roofs_04_54", z + 2)
            if y == 0:
                for level in (z, z + 1):
                    c.add(x, y, "walls_interior_house_04_21", level)
    c.add(0, 8, city.GLASS[0][-1], z)
    c.add(5, 5, city.town.SHELF, z)
    c.added.clear()
    city.mall_interiors.outfit(c, r, theme)
    assert c.count["sales_floor"] > 15
    assert c.count["wall_bays"] > 10
    assert c.count["upper_walls"] == c.count["wall_bays"]
    assert c.count["overhead"] > 5
    assert c.tiles(5, 5, z) == [city.town.FLOOR, city.town.SHELF]
    assert not any(x < 2 and 7 <= y <= 9 for x, y, _ in c.added)
    high = {city.sprite(k) for k in city.mall_merch.OVERHEAD | city.mall_merch.UPPER}
    for x, y, level in c.added:
        key = c.tiles(x, y, level)[-1]
        assert key.startswith(city.PREFIX)
        assert level == (z + 1 if key in high else z)
    assert all(c.empty(x, 8, z) for x in range(1, 20))


def test_ceiling_fixtures_have_no_collision_and_clear_player():
    import make_square_props as pack

    labels = city.mall_merch.LABELS
    assert len({v[0] for v in labels.values()}) == len(labels)
    for k in city.mall_merch.OVERHEAD:
        assert not pack.SPRITES[k][2]
        for part in pack.parts(k):
            assert 1.95 <= part["box"][2] < part["box"][5] <= 2.5


def test_showroom_reserves_centre_and_keeps_canoe_together():
    c = empty_cell()
    for x in range(22):
        for y in range(19):
            c.add(x, y, "location_shop_generic_01_4")
            c.add(x, y, "floors_exterior_street_01_16", 1)
            if not y:
                c.add(x, y, "walls_interior_house_03_49")
    c.add(11, 0, city.GLASS[0][-1])
    c.added.clear()
    ds = city.district_sites
    ds.decorate(c, ds.rect(0, 0, 22, 19), 0, "river", ds.GEAR["river"], "pro")
    assert c.count["canoes"] == 1
    assert all(c.count["canoe" + k] == 1 for k in ("Bow", "Seat", "Stern"))
    assert c.count["district_panels"] and c.count["district_overhead"]
    assert all(c.empty(11, y) for y in range(1, 19))
    assert c.tiles(11, 0)[-1] == city.GLASS[0][-1]


def test_fixtures_have_unique_ids_and_collision_free_lights():
    import make_square_props as square

    assert len({row[0] for row in square.SPRITES.values()}) == len(square.SPRITES)
    for k in city.district_art.PASSABLE:
        assert not square.SPRITES[k][2]
    for k in city.district_art.CEILING:
        assert min(piece["box"][2] for piece in square.parts(k)) >= 1.95
    for palettes in (
        city.district_sites.SHOPS,
        city.district_sites.VISIT,
        city.district_sites.INDUSTRY,
        city.district_sites.SERVICE,
    ):
        for key, goods in palettes.values():
            assert key in city.district_art.DEPTS
            assert set(goods.split()) <= set(city.LABELS)
