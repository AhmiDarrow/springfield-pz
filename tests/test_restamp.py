"""Restamp helpers: wealth tiers, the region edit bookkeeping, and the OSM projection."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import osm_areas  # noqa: E402
import restamp_lots as r  # noqa: E402
import wealth  # noqa: E402

NONE = 0xFFFFFFFF


def test_wealth_runs_north_poor_to_south_rich():
    assert wealth.tier(51675, 47516) == 0           # Park Central Square
    assert wealth.tier(51675, 156 * 256 + 900) == 1  # north edge of the city
    assert wealth.tier(51675, 237 * 256) == 4        # south edge of the city
    assert wealth.tier(0, 0, "Battlefield") == 3


def test_projection_lands_the_square_among_its_signs():
    _, _, proj, (ox, oy), _ = osm_areas.maps()[0]
    x, y = proj.px(37.2089372, -93.2924099)
    assert 201 <= (x + ox) / 256 < 203 and 185 <= (y + oy) / 256 < 186.5


class FakeRegion(r.Region):
    """A 3x3 block in memory: the middle cell holds a shop and a house."""

    def __init__(self):
        self.cx, self.cy = 5, 5
        self.ox, self.oy = 4 * 256, 4 * 256
        self.cells = {}
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                h = {"names": ["blends_natural_01_37", "floors_a"], "lo": 0, "hi": 1,
                     "rooms": [], "buildings": []}
                self.cells[(5 + i, 5 + j)] = {"h": h, "sq": {}, "version": 1, "names": h["names"]}
        mid = self.cells[(5, 5)]
        mid["h"]["rooms"] = [
            {"name": "office", "z": 0, "rects": [(0, 0, 2, 2)], "objects": []},
            {"name": "bedroom", "z": 0, "rects": [(250, 10, 6, 2)], "objects": []},
            {"name": "kitchen", "z": 1, "rects": [(250, 10, 6, 2)], "objects": []},
        ]
        mid["h"]["buildings"] = [[0], [1, 2]]
        for x in range(2):
            for y in range(2):
                mid["sq"][(x, y, 0)] = [0, 1]
        for x in range(250, 256):
            for y in range(10, 12):
                mid["sq"][(x, y, 0)] = [1, 1]
                mid["sq"][(x, y, 1)] = [2, 1]


def test_floor_check_reads_zero_padded_names_as_the_same_sprite():
    import fix_room_floors as frf
    assert frf.plain("carpentry_02_056") == "carpentry_02_56"
    assert frf.plain("industry_01_000") == "industry_01_0"
    assert frf.plain("floors_interior_tilesandwood_01_18") == "floors_interior_tilesandwood_01_18"


def test_restamp_never_clears_or_overwrites_the_caves(monkeypatch):
    R = FakeRegion()
    mid = R.cells[(5, 5)]
    # A cave square (no room, our zero-padded rock) under the house's yard,
    # and the cave floor under where the new stamp's basement would go.
    mid["names"].append("industry_01_000")
    rock = len(mid["names"]) - 1
    mid["sq"][(240, 12, -1)] = [NONE, rock]
    mid["sq"][(241, 12, -1)] = [NONE, rock]
    mid["h"]["lo"] = -1
    parcel = {(256 + x, 256 + y) for x in range(236, 256) for y in range(4, 20)}
    body = {"rooms": [{"name": "livingroom", "z": 0, "rects": [[0, 0, 2, 2]], "objects": []},
                      {"name": "storage", "z": -1, "rects": [[0, 0, 2, 2]], "objects": []}],
            "squares": [[x, y, z, -1, ["floors_new"]] for x in range(2) for y in range(2) for z in (0, -1)]}
    monkeypatch.setattr(r, "body", lambda e: body)
    entry = {"id": "0_0_0", "kind": "house"}
    res = {"R": R, "sgf_cols": set(), "farms": [],
           "houses": [{"active": True, "members": [((5, 5), 1)], "clutter": [], "parcel": parcel,
                       "choice": (entry, 256 + 240, 256 + 12), "rule": "fit", "keep_under": set()}]}
    r.apply(res)
    sq = R.cells[(5, 5)]["sq"]
    names = R.cells[(5, 5)]["names"]
    assert names[sq[(240, 12, -1)][1]] == "industry_01_000"    # the cave stays
    assert names[sq[(241, 12, -1)][1]] == "industry_01_000"    # the basement did not land on it
    assert all(rm["z"] >= 0 for rm in R.cells[(5, 5)]["h"]["rooms"])
    assert names[sq[(240, 12, 0)][1]] == "floors_new"          # the house itself went in


def test_stamp_across_a_cell_edge_splits_rooms_and_renumbers():
    R = FakeRegion()
    E = r.Edits(R)
    gone = E.drop_building((5, 5), 1)
    assert len(gone) == 24
    for X, Y, z in gone:
        E.clear(X, Y, z)
    # A 4x2 room straddling the edge between cells (5,5) and (6,5).
    body = {"rooms": [{"name": "livingroom", "z": 0, "rects": [[0, 0, 4, 2]], "objects": [[3, 3, 0]]}],
            "squares": [[x, y, 0, -1, ["floors_new"]] for x in range(4) for y in range(2)]}
    X0, Y0 = 256 + 254, 256 + 10
    E.stamp({"id": "0_0_0"}, body, X0, Y0, lambda X, Y: True)
    stats = E.finish()
    mid, east = R.cells[(5, 5)]["h"], R.cells[(6, 5)]["h"]
    assert [rm["name"] for rm in mid["rooms"]] == ["office", "livingroom"]
    assert mid["buildings"] == [[0], [1]]
    assert mid["rooms"][1]["rects"] == [(254, 10, 2, 2)]
    assert east["rooms"][0]["rects"] == [(0, 10, 2, 2)]
    assert east["rooms"][0]["objects"] == [(3, 1, 10)]
    assert east["buildings"] == [[0]]
    assert R.cells[(5, 5)]["sq"][(0, 0, 0)][0] == 0          # the shop keeps its room
    assert R.cells[(5, 5)]["sq"][(254, 10, 0)][0] == 1       # the new room, renumbered
    assert R.cells[(6, 5)]["sq"][(1, 11, 0)][0] == 0
    assert (250, 10, 1) not in R.cells[(5, 5)]["sq"]          # the old upstairs is gone
    assert R.cells[(5, 5)]["sq"][(250, 10, 0)] == [NONE, 0]   # cleared to bare ground
    assert stats["rooms_removed"] == 2 and stats["rooms_added"] == 2
