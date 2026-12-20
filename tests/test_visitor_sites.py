import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import city_landmarks as city
import make_square_props as props
import visitor_sites as sites


def test_visitors_have_unique_bindings():
    slots = [v[0] for v in props.SPRITES.values()]
    assert len(set(slots)) == len(slots)
    assert sites.SITES.keys() == sites.art.VENUES.keys()
    for key in sites.art.LABELS:
        assert props.name(key) == sites.sprite(key)
        assert props.parts(key)
        assert bool(props.SPRITES[key][2]) == (key not in sites.art.PASSABLE)


@pytest.mark.parametrize("kind", sites.SITES)
def test_visit(kind):
    x, y, w, h, *_ = sites.SITES[kind]
    c = city.Cell.__new__(city.Cell)
    c.x, c.y = x // 256 * 256, y // 256 * 256
    c.s, c.names, c.ids, c.added, c.count = {}, [], {}, set(), Counter()
    c.h = {"hi": 0, "rooms": [], "buildings": []}
    sites.build(c, kind)
    assert c.h["buildings"] == [[0]]
    assert c.h["rooms"][0]["rects"] == [(x % 256, y % 256, w, h)]
    assert sites.sprite(kind) in c.tiles(x + w // 2 - 1, y + 1)
    for j in [0, h]:
        for i in [w // 2, w // 2 + 1]:
            assert any(n.startswith("fixtures_doors_02") for n in c.tiles(x + i, y + j))
    for i in range(w):
        for j in range(h):
            assert c.s[(x % 256 + i, y % 256 + j, 0)][0] == 0
            assert "ceilings_01_0" in c.tiles(x + i, y + j, 1)
    with pytest.raises(ValueError):
        sites.build(c, kind)
